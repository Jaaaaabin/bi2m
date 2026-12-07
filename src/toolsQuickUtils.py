import functools
import time
import json
import numpy as np
from collections import Counter
import networkx as nx

def time_decorator(func):

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        result = func(*args, **kwargs)
        end_time = time.time()
        print(f"\033[1m\033[94m[Execution Time]\033[0m \033[92m{func.__name__}\033[0m completed in \033[93m{end_time - start_time:.2f} seconds\033[0m")
        return result

    return wrapper

def deep_merge_dictionaries(dict1, dict2):
    merged = dict1.copy()
    for key, value in dict2.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = deep_merge_dictionaries(merged[key], value)
        elif key in merged and isinstance(merged[key], int) and isinstance(value, int):
            merged[key] += value
        else:
            merged[key] = value
    return merged

def remove_duplicate_dicts(list_of_dicts):

    unique_dicts = []
    seen = set()
    for d in list_of_dicts:
        dict_str = json.dumps(d, sort_keys=True)
        if dict_str not in seen:
            seen.add(dict_str)
            unique_dicts.append(d)
    return unique_dicts

def find_most_common_value(values):

    value_counts = Counter(values)
    most_common_value, most_common_count = value_counts.most_common(1)[0]

    return most_common_value, most_common_count

# def line_points_are_same(p1, p2):

#     x1, y1 = p1.x, p1.y
#     x2, y2 = p2.x, p2.y

#     if abs(x1-x2) <=0.00001 and abs(y1-y2) <=0.00001:
#         return True
#     else:
#         return False
    
def distance_between_points(p1, p2):
    """
    Calculate the Euclidean distance between two points.
    """
    return ((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2) ** 0.5

def get_rectangle_corners(points):

    # read them into np.array
    points = np.array(points)
    
    # remove duplicated points first.
    points = np.unique(points, axis=0)

    min_x, min_y, min_z = points.min(axis=0)
    max_x, max_y, max_z = points.max(axis=0)
    mid_point = np.array([(min_x + max_x) / 2, (min_y + max_y) / 2, (min_z + max_z) / 2])
    
    min_z_points = points[points[:, 2] == min_z]
    max_z_points = points[points[:, 2] == max_z]
    relevant_points = np.vstack((min_z_points, max_z_points))
    
    distances = np.sqrt(((points - mid_point) ** 2).sum(axis=1))
    
    farthest_points_indices = np.argsort(-distances)[:4]  # Get indices of the 4 largest distances
    farthest_points = points[farthest_points_indices]
    farthest_distances = distances[farthest_points_indices]
    
    return farthest_points

def find_closed_loops(segments, tolerance=1e-4):
    G = nx.Graph()
    
    def add_point(point):
        # Round the coordinates to avoid floating point issues
        return tuple(round(coord, 8) for coord in point)
    
    for segment in segments:
        start, end = map(add_point, segment)
        
        # Add both directions of the segment
        G.add_edge(start, end)
        G.add_edge(end, start)
    
    # Find all simple cycles in the graph
    cycles = list(nx.simple_cycles(G))
    
    # Filter and clean up the cycles
    cleaned_cycles = []
    for cycle in cycles:
        # Remove duplicate points (can happen due to bidirectional edges)
        cleaned_cycle = []
        for point in cycle:
            if not cleaned_cycle or not np.allclose(point, cleaned_cycle[-1], atol=tolerance):
                cleaned_cycle.append(point)
        
        # Ensure the cycle is closed
        if not np.allclose(cleaned_cycle[0], cleaned_cycle[-1], atol=tolerance):
            cleaned_cycle.append(cleaned_cycle[0])
        
        # Only keep cycles with at least 3 unique points
        if len(cleaned_cycle) > 3:
            cleaned_cycles.append(cleaned_cycle)
    
    return cleaned_cycles