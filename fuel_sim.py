import math
import importlib
import route_network_py
import vehicles_py
import pandas as pd
from datetime import datetime
import os

importlib.reload(route_network_py)
importlib.reload(vehicles_py)

# Physical constants
G = 9.80665              # gravity [m/s²]
RHO_AIR = 1.225          # air density [kg/m³]
RHO_FUEL = 0.84          # diesel fuel density [kg/L]
MAX_LEGAL_SPEED = 25.0   # 90 km/h in m/s


def power_required(truck, v, grade, wind):
    v = float(v)
    wind = float(wind)
    grade = float(grade)

    m = float(truck.empty_mass + truck.payload)
    v_rel = v + wind

    F_aero = 0.5 * RHO_AIR * float(truck.Cd) * float(truck.A) * v_rel ** 2
    F_rr = float(truck.Crr) * m * G
    F_grade = m * G * grade

    F_total = F_aero + F_rr + F_grade
    P_wheel_W = F_total * v

    eta = max(float(getattr(truck, "drivetrain_efficiency", 0.001)), 0.001)
    P_propulsion_kW = P_wheel_W / (1000.0 * eta)

    aux_kW = max(float(getattr(truck, "auxillary_power_draw", 0.0)), 0.0)
    P_engine_kW = max(P_propulsion_kW, 0.0) + aux_kW
    P_engine_kW = max(P_engine_kW, 0.0)

    return P_engine_kW, F_total


def solve_vmax(truck, grade, wind, v_guess):
    v_low = 0.0
    v_high = min(max(v_guess * 2.0, 1.0), MAX_LEGAL_SPEED)
    while True:
        P_at_high, _ = power_required(truck, v_high, grade, wind)
        if P_at_high < getattr(truck, "engine_max_power", float('inf')) and v_high < MAX_LEGAL_SPEED - 1e-6:
            v_high = min(v_high * 1.5, MAX_LEGAL_SPEED)
        else:
            break

    tol = 0.01
    while v_high - v_low > tol:
        v_mid = 0.5 * (v_low + v_high)
        P_mid, _ = power_required(truck, v_mid, grade, wind)
        if P_mid > getattr(truck, "engine_max_power", float('inf')):
            v_high = v_mid
        else:
            v_low = v_mid
    return min(v_low, MAX_LEGAL_SPEED)


def fuel_flow(truck, P_engine_kW):
    P_engine_kW = max(P_engine_kW, 0.0)
    mfuel_kg_s = (float(truck.BSFC) * P_engine_kW) / 3_600_000.0
    Vfuel_L_s = mfuel_kg_s / RHO_FUEL
    return Vfuel_L_s


def simulate_segment(truck, segment):
    grade = float(segment.get("grade", 0.0))
    wind = float(segment.get("wind", 0.0))
    v_target = min(float(segment.get("speed_limit", MAX_LEGAL_SPEED)), MAX_LEGAL_SPEED)

    P_req, F_total = power_required(truck, v_target, grade, wind)
    if P_req <= getattr(truck, "engine_max_power", float('inf')):
        v_actual = v_target
        speed_capped = (v_target > MAX_LEGAL_SPEED)
    else:
        v_actual = solve_vmax(truck, grade, wind, v_target)
        speed_capped = (v_actual < v_target) or (v_target > MAX_LEGAL_SPEED)

    if v_actual <= 1e-6:
        t_drive = float('inf')
        Vfuel_drive = float('inf')
        engine_power_kW = float('inf')
    else:
        t_drive = float(segment.get("distance", 0.0)) / v_actual
        P_req_actual, F_total_actual = power_required(truck, v_actual, grade, wind)
        engine_power_kW = P_req_actual

        # Regenerative effect for downhill
        if F_total_actual > 0:
            Vfuel_drive = fuel_flow(truck, P_req_actual) * t_drive
        else:
            regen_factor = 0.05
            Vfuel_drive = fuel_flow(truck, max(P_req_actual, truck.engine_max_power * regen_factor)) * t_drive

    t_idle = float(segment.get("number_of_stops", 0)) * float(segment.get("average_wait_time", 0.0))
    idle_fuel_L = (getattr(truck, "idle_fuel_consumption", 0.0) / 3600.0) * t_idle

    total_fuel = max(Vfuel_drive + idle_fuel_L, 0.0)

    return {
        "segment": segment.get("route_id"),
        "time_s": t_drive + t_idle,
        "fuel_L": total_fuel,
        "speed_m_s": v_actual,
        "speed_kmh": v_actual * 3.6,
        "speed_capped": speed_capped,
        "target_speed_kmh": min(v_target * 3.6, MAX_LEGAL_SPEED * 3.6),
        "drive_fuel_L": Vfuel_drive,
        "idle_fuel_L": idle_fuel_L,
        "engine_power_kW": engine_power_kW
    }


def simulate_route(truck, route_segments):
    total_time = 0.0
    total_fuel = 0.0
    results = []
    total_distance_km = sum(seg.get("distance", 0.0) for seg in route_segments) / 1000.0

    for seg in route_segments:
        res = simulate_segment(truck, seg)
        total_time += res["time_s"]
        total_fuel += res["fuel_L"]
        results.append(res)

    avg_speed_kmh = (total_distance_km / (total_time / 3600.0)) if total_time > 0 and total_time != float('inf') else 0.0

    return {
        "total_time_s": (total_time, total_time / 3600.0),
        "total_fuel_L": total_fuel,
        "avg_speed_kmh": avg_speed_kmh,
        "total_distance_km": total_distance_km,
        "segments": results
    }


def calculate_route_cost(route_segments, simulation_result):
    fuel_cost = 0.0
    for seg_attr, seg_res in zip(route_segments, simulation_result.get("segments", [])):
        seg_fuel = seg_res.get("fuel_L", 0.0)
        gas_price = float(seg_attr.get("gas_price", 0.0))
        fuel_cost += seg_fuel * gas_price

    route_payments = sum(float(segment.get("payment", 0)) for segment in route_segments)
    return fuel_cost + route_payments


def log_results_to_excel(top_routes, source, target, stops, truck_id):
    filepath = "sim_logs.xlsx"
    execution_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    rows = []
    for route in top_routes:
        rows.append({
            "Execution Time": execution_time,
            "Start": source,
            "Target": target,
            "Stops": ", ".join(stops),
            "Truck ID": truck_id,
            "Total Fuel": route['simulation_result']['total_fuel_L'],
            "Total Time (h)": route['simulation_result']['total_time_s'][1],
            "Distance (km)": route['simulation_result']['total_distance_km'],
            "Avg Speed (km/h)": route['simulation_result']['avg_speed_kmh'],
            "Num Segments": route['num_segments'],
            "Num Stops": route['num_stops'],
            "Weighted Score": route.get('weighted_score'),
            "Total Cost DH": route.get('total_cost_DH')
        })

    df_new = pd.DataFrame(rows)

    if os.path.exists(filepath):
        df_old = pd.read_excel(filepath)
        df_out = pd.concat([df_old, df_new], ignore_index=True)
    else:
        df_out = df_new

    df_out.to_excel(filepath, index=False)
    return filepath