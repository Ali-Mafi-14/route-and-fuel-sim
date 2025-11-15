class vehicles:
    vehicle_count = 0
    vehicle_list = []
    
    def __init__(self, vehicle_type, model):
        self.vehicle_type = vehicle_type
        self.model = model
        vehicles.vehicle_count += 1
        vehicles.vehicle_list.append(self)

import pandas as pd

class trucks(vehicles):
    truck_count = 0
    truck_dict = {}
    fuel_density = 0.832  # kg/L for diesel (constant)

    def __init__(self,
                 model: str,
                 truck_id: int,
                 empty_mass: float,             # kg
                 payload: float,                # kg
                 Cd: float,                     # 0 => 1
                 A: float,                      # drag coefficient * frontal area (m²)
                 BSFC: float,                   # brake specific fuel consumption (g/kWh)
                 drivetrain_efficiency: float,  # 0 => 1
                 Crr: float,                    # rolling resistance coefficient
                 engine_max_power: float,       # kW
                 idle_fuel_consumption: float,  # L/s
                 auxillary_power_draw: float,    # Kwh
                 current_location: str):

        super().__init__("Truck", model)
        self.truck_id = truck_id
        self.empty_mass = empty_mass
        self.payload = payload
        self.Cd = Cd
        self.A = A
        self.BSFC = BSFC
        self.drivetrain_efficiency = drivetrain_efficiency
        self.Crr = Crr
        self.engine_max_power = engine_max_power
        self.idle_fuel_consumption = idle_fuel_consumption
        self.auxillary_power_draw = auxillary_power_draw
        self.current_location = current_location
        

        trucks.truck_count += 1
        trucks.truck_dict[self.truck_id] = self

    @property
    def total_mass(self) -> float:
        return self.empty_mass + self.payload

    def __repr__(self):
        return (f"Truck({self.model}, {self.truck_id}, Mass={self.total_mass} kg, "
                f"A={self.A} m², BSFC={self.BSFC} g/kWh)")

    def __str__(self):
        return (f"{self.model} | id: {self.truck_id} | payload: {self.payload} kg")
        
def truck_importation():
    trucks_df = pd.read_excel("trucks.xlsx")
    seen_id = set()
    for _, row in trucks_df.iterrows():
        if row["truck_id"] not in seen_id:
            truck = trucks(row["model"],
                       row["truck_id"],
                      row["empty_mass"],
                      row["payload"],
                      row["Cd"],
                      row["A"],
                      row["BSFC"],
                      row["drivetrain_efficiency"],
                      row["Crr"],
                      row["engine_max_power"],
                      row["idle_fuel_consumption"],
                      row["auxillary_power_draw"],
                      row["current_location"])
            seen_id.add(row["truck_id"])
            
result00 = truck_importation()