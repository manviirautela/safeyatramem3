import json, math
import networkx as nx
from pathlib import Path

DATA_DIR = Path("static/data")
with open(DATA_DIR / "roads.geojson", encoding="utf-8") as f:
    data = json.load(f)

G = nx.Graph()
for feat in data.get("features", []):
    coords = feat.get("geometry", {}).get("coordinates", [])
    props = feat.get("properties", {})
    r_name = props.get("road_name") or "Connecting Road"
    r_type = props.get("road_type") or "road"
    r_risk = float(props.get("risk_score") or 0)
    for i in range(len(coords) - 1):
        lon1, lat1 = coords[i]
        lon2, lat2 = coords[i + 1]
        n1 = (round(lat1, 5), round(lon1, 5))
        n2 = (round(lat2, 5), round(lon2, 5))
        # Euclidean or haversine
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)
        a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1))*math.cos(math.radians(lat2))*math.sin(dlon/2)**2
        dist = 6371000 * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
        G.add_edge(n1, n2, distance=dist, risk=r_risk, road_name=r_name, road_type=r_type)

print(f"Graph nodes: {len(G.nodes)}, edges: {len(G.edges)}")

# Find nearest nodes to points
def nearest_node(lat, lon):
    best_n = None
    best_d = float('inf')
    for n in G.nodes:
        d = (n[0] - lat)**2 + (n[1] - lon)**2
        if d < best_d:
            best_d = d
            best_n = n
    return best_n

pairs = [
    ("Joshimath", 30.5556, 79.5613, "Auli", 30.5378, 79.5657),
    ("Joshimath", 30.5556, 79.5613, "Badrinath", 30.7423, 79.4930),
    ("Gopeshwar", 30.4088, 79.3185, "Joshimath", 30.5556, 79.5613),
    ("Karnaprayag", 30.2596, 79.2171, "Nandprayag", 30.3279, 79.3214)
]

for s_name, slat, slon, d_name, dlat, dlon in pairs:
    sn = nearest_node(slat, slon)
    dn = nearest_node(dlat, dlon)
    print(f"\n--- {s_name} -> {d_name} ---")
    if not nx.has_path(G, sn, dn):
        print("NO PATH")
        continue
    p1 = nx.dijkstra_path(G, sn, dn, weight="distance")
    d1 = sum(G[p1[i]][p1[i+1]]["distance"] for i in range(len(p1)-1))
    print(f"Shortest path: {len(p1)} nodes, {d1/1000:.2f} km")
    
    # Check if alternative path exists by penalizing or temporarily removing major edges of p1
    # or using nx.shortest_simple_paths
    alt_found = False
    try:
        # Penalize edges in p1
        G_alt = G.copy()
        for i in range(len(p1)-1):
            u, v = p1[i], p1[i+1]
            G_alt[u][v]["distance"] = G_alt[u][v]["distance"] * 2.5
        p2 = nx.dijkstra_path(G_alt, sn, dn, weight="distance")
        d2 = sum(G[p2[i]][p2[i+1]]["distance"] for i in range(len(p2)-1))
        # Check overlap
        edges_p1 = set((p1[i], p1[i+1]) for i in range(len(p1)-1)) | set((p1[i+1], p1[i]) for i in range(len(p1)-1))
        edges_p2 = set((p2[i], p2[i+1]) for i in range(len(p2)-1)) | set((p2[i+1], p2[i]) for i in range(len(p2)-1))
        overlap = len(edges_p1.intersection(edges_p2)) / max(len(edges_p1), 1)
        print(f"Candidate alternative path: {len(p2)} nodes, {d2/1000:.2f} km, overlap: {overlap*100:.1f}%")
        if overlap < 0.85:
            print("=> Genuinely distinct alternative path found!")
        else:
            print("=> Route is a single mountain corridor, no distinct alternative.")
    except Exception as e:
        print(f"Alt error: {e}")
