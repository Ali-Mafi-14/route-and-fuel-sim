import networkx as nx
import math
import matplotlib.pyplot as plt
import pandas as pd
from itertools import islice
import fuel_sim

class Route:
    network_map = nx.MultiGraph()  # Changed to MultiGraph
    route_dict = {}

    def __init__(self,
                 route_id: int,
                 source: str, 
                 target: str,
                 grade: float,             # slope in percent (e.g. 2 for 2%)
                 distance: float,          # m
                 wind: float,              # m/s (+ headwind, - tailwind)
                 speed_limit: float,       # m/s
                 number_of_stops: int,     # int
                 average_wait_time: float, # s
                 traffic_factor: float,    # 0.2 = +20% traffic penalty
                 payment: int,              # DH
                 gas_price: int):           # DH

        self.route_id = route_id
        self.source = source
        self.target = target
        self.grade = grade                              # convert % to decimal slope
        self.distance = distance * 1000                 # convert km → m
        self.wind = (wind * 1000) / 3600                # convert km/h → m/s
        self.speed_limit = (speed_limit * 1000) / 3600  # km/h → m/s
        self.number_of_stops = number_of_stops          # int
        self.average_wait_time = average_wait_time      # s
        self.traffic_factor = 1 + traffic_factor        # float
        self.payment = payment                          # DH
        self.gas_price = gas_price                      # DH

        # store inside the shared graph - now with route_id as key for multiple edges
        Route.network_map.add_edge(
            self.source,
            self.target,
            key=self.route_id,  # Add key for multiple edges between same nodes
            route_id=self.route_id,
            grade=self.grade,
            distance=self.distance,
            wind=self.wind,
            speed_limit=self.speed_limit,
            number_of_stops=self.number_of_stops,
            average_wait_time=self.average_wait_time,
            traffic_factor=self.traffic_factor,
            payment=self.payment,
            gas_price=self.gas_price
        )

        Route.route_dict[self.route_id] = self
        
    def __repr__(self):
        return f"Route({self.source}, {self.target}, {self.distance}, {self.payment})"


def route_importation():
    route_df = pd.read_excel("routes.xlsx")
    seen_id = set()
    for _, row in route_df.iterrows():
        if row["route_id"] not in seen_id:
            route = Route(row["route_id"],
                       row["source"],
                      row["target"],
                      row["grade"],
                      row["distance"],
                      row["wind"],
                      row["speed_limit"],
                      row["number_of_stops"],
                      row["average_wait_time"],
                      row["traffic_factor"], 
                          row["payment"],
                         row["gas_price"])
            seen_id.add(row["route_id"])


def find_all_paths(graph, source, target, max_paths=50, max_depth=10):
    # Find all possible paths between source and target nodes.
    # Returns a list of paths (each path is a list of edges with their attributes).
    
    all_paths = []
    
    def dfs(current, target, visited, current_path, depth):
        if depth > max_depth:
            return
        if current == target:
            all_paths.append(current_path.copy())
            return
        
        visited.add(current)
        
        for neighbor in graph.neighbors(current):
            if neighbor not in visited:
                # Get all edges between current and neighbor
                edges_data = []
                for edge_key in graph[current][neighbor]:
                    edge_data = graph[current][neighbor][edge_key].copy()
                    edge_data['from_node'] = current
                    edge_data['to_node'] = neighbor
                    edges_data.append(edge_data)
                
                for edge_data in edges_data:
                    current_path.append(edge_data)
                    dfs(neighbor, target, visited, current_path, depth + 1)
                    current_path.pop()
        
        visited.remove(current)
    
    dfs(source, target, set(), [], 0)
    return all_paths[:max_paths]  # Limit number of paths for performance


def filter_reasonable_paths(paths, max_distance_factor=2.0, max_stops_factor=3):

    # Filter out unreasonable paths based on distance and number of stops.

    if not paths:
        return []
    
    # Find the shortest path by distance
    min_distance = min(sum(edge['distance'] for edge in path) for path in paths)
    min_stops = min(sum(edge['number_of_stops'] for edge in path) for path in paths)
    
    reasonable_paths = []
    
    for path in paths:
        total_distance = sum(edge['distance'] for edge in path)
        total_stops = sum(edge['number_of_stops'] for edge in path)
        
        # Keep paths that aren't too long and don't have too many stops
        if (total_distance <= min_distance * max_distance_factor and 
            total_stops <= min_stops * max_stops_factor):
            reasonable_paths.append(path)
    
    return reasonable_paths


def get_top_routes_multi_stop(stops, truck, cost_weight, time_weight, max_paths=50, max_depth=10):
    # Find top routes for a multi-stop journey.
    # stops: list of nodes to visit in order [stop1, stop2, stop3, ...]

    if len(stops) < 2:
        return []
    
    graph = Route.network_map
    all_complete_paths = []
    
    # Find paths for each segment between consecutive stops
    segment_paths = []
    for i in range(len(stops) - 1):
        source = stops[i]
        target = stops[i + 1]
        
        # Find all paths between this segment
        segment_all_paths = find_all_paths(graph, source, target, max_paths, max_depth)
        segment_reasonable = filter_reasonable_paths(segment_all_paths)
        
        if not segment_reasonable:
            return []
        
        segment_paths.append(segment_reasonable)
    
    # Combine segments to form complete routes (limit combinations for performance)
    max_combinations = 20  # Limit to avoid combinatorial explosion
    combinations_found = 0
    
    def build_complete_paths(current_path, segment_index):
        nonlocal combinations_found
        if combinations_found >= max_combinations:
            return
            
        if segment_index >= len(segment_paths):
            # We've built a complete path through all segments
            complete_path = []
            for segment in current_path:
                complete_path.extend(segment)
            all_complete_paths.append(complete_path)
            combinations_found += 1
            return
        
        # Try different paths for the current segment
        for path_option in segment_paths[segment_index][:3]:  # Limit options per segment
            current_path.append(path_option)
            build_complete_paths(current_path, segment_index + 1)
            current_path.pop()
    
    build_complete_paths([], 0)
    
    if not all_complete_paths:
        return []
    
    route_results = []
    
    for i, complete_path in enumerate(all_complete_paths):
        # Simulate the complete route
        result = fuel_sim.simulate_route(truck, complete_path)
        
        # Calculate total cost - FIXED SECTION
        total_fuel_cost = 0
        for seg_result, edge_data in zip(result["segments"], complete_path):
            total_fuel_cost += seg_result["fuel_L"] * edge_data["gas_price"]

        total_payments = sum(edge["payment"] for edge in complete_path)
        total_cost = total_fuel_cost + total_payments
        
        total_time_hours = result["total_time_s"][1]
        
        # Calculate weighted score
        score = (cost_weight * total_cost) + (time_weight * total_time_hours)
        
        route_results.append({
            'path_id': i,
            'path_edges': complete_path,
            'simulation_result': result,
            'total_cost_DH': total_cost,
            'total_time_hours': total_time_hours,
            'fuel_cost_DH': total_fuel_cost,
            'route_payments_DH': total_payments,
            'weighted_score': score,
            'num_segments': len(complete_path),
            'num_stops': len(stops)
        })
    
    # Sort by weighted score
    route_results.sort(key=lambda x: x['weighted_score'])
    return route_results[:3]

# backward compatibility
def get_top_routes(source, target, truck, cost_weight, time_weight, max_paths=50, max_depth=10):

    return get_top_routes_multi_stop([source, target], truck, cost_weight, 
                                   time_weight, max_paths, max_depth)

result0 = route_importation()