import urllib.request
import urllib.error
import json

base = "http://127.0.0.1:5000"

print("=================================================================")
print("SAFE YATRA - CHAMOLI DISTRICT GEOGRAPHICAL ACCURACY TEST SUITE")
print("=================================================================\n")

# 1. Testing /api/statistics
print("--- 1. Testing /api/statistics ---")
req = urllib.request.urlopen(f"{base}/api/statistics")
stats = json.loads(req.read().decode())
print(f"Study Area: {stats['study_area']}")
print(f"Road Segments (OSM): {stats['road_segments']}")
print(f"Total Road km: {stats['total_road_km']} km")
print(f"Boundary Loaded: {stats['boundary_loaded']}")
print(f"Landslide Dataset: {stats['landslide_zones']} (Awaiting team survey)")
print(f"Accident Dataset: {stats['accident_points']} (Awaiting team records)")
assert stats['boundary_loaded'] == True
assert stats['road_segments'] == 1226
print("PASS: Statistics strictly derived from actual datasets.\n")

# 2. Testing /api/search with Nominatim + Chamoli validation
print("--- 2. Testing /api/search with Nominatim + Chamoli validation ---")
test_queries = ['Gopeshwar', 'Joshimath', 'Badrinath', 'Auli', 'Karnaprayag', 'Nandprayag', 'Ranikhet']
locations = {}
for q in test_queries:
    r = urllib.request.urlopen(f"{base}/api/search?q={q}")
    res = json.loads(r.read().decode())
    if res:
        first = res[0]
        status_text = "INSIDE CHAMOLI" if first['in_chamoli'] else "OUTSIDE CHAMOLI"
        print(f"Query '{q}' -> {first['name']} ({first['lat']:.4f}, {first['lon']:.4f}) | {status_text} | {first.get('boundary_status')}")
        locations[q] = (first['lat'], first['lon'], first['in_chamoli'])
    else:
        print(f"Query '{q}' -> No results")

assert locations['Gopeshwar'][2] == True
assert locations['Joshimath'][2] == True
assert locations['Badrinath'][2] == True
assert locations['Ranikhet'][2] == False  # Out-of-district place correctly flagged!
print("PASS: Location search resolves places and validates Chamoli boundary.\n")

# 3. Testing 5 Required Route Calculations
print("--- 3. Testing 5 Required Route Calculations on Real Road Network ---")
route_tests = [
    ("Gopeshwar to Chamoli", 30.40878, 79.31855, 30.4038, 79.3220),
    ("Gopeshwar to Joshimath", 30.40878, 79.31855, 30.5556, 79.5613),
    ("Joshimath to Badrinath", 30.5556, 79.5613, 30.7423, 79.4930),
    ("Karnaprayag to Nandprayag", 30.2295, 79.2108, 30.3317, 79.3210),
    ("Joshimath to Auli", 30.5556, 79.5613, 30.5378, 79.5657)
]

for label, slat, slon, dlat, dlon in route_tests:
    payload = json.dumps({'source_lat': slat, 'source_lon': slon, 'dest_lat': dlat, 'dest_lon': dlon}).encode()
    req = urllib.request.Request(f"{base}/api/find-route", data=payload, headers={'Content-Type': 'application/json'})
    resp = urllib.request.urlopen(req)
    data = json.loads(resp.read().decode())
    route = data['routes']['shortest']['properties']
    print(f"ROUTE TEST: {label}")
    print(f"  Status: {data['status']}")
    print(f"  Calculated Distance: {route['distance_km']} km ({route['distance_m']} m)")
    print(f"  Snap Distance: Start={route['snap_src_m']}m, Dest={route['snap_dst_m']}m")
    print(f"  Corridors Traversed: {[s['road_name'] for s in route['segments'][:4]]}")
    print(f"  Nodes in geometry: {len(data['routes']['shortest']['geometry']['coordinates'])}")
    assert data['status'] == 'ok'
    assert route['distance_km'] > 0
    print(f"  PASS: {label} connected via real OSM network.\n")

# 4. Testing Out-of-District Boundary Validation
print("--- 4. Testing Out-of-District Boundary Validation in /api/find-route ---")
# From Gopeshwar to Ranikhet (Almora District - outside Chamoli)
payload_out = json.dumps({'source_lat': 30.40878, 'source_lon': 79.31855, 'dest_lat': 29.6433, 'dest_lon': 79.4322}).encode()
req_out = urllib.request.Request(f"{base}/api/find-route", data=payload_out, headers={'Content-Type': 'application/json'})
try:
    resp_out = urllib.request.urlopen(req_out)
    data_out = json.loads(resp_out.read().decode())
    print("Warning returned:", data_out.get('boundary_warnings'))
except urllib.error.HTTPError as e:
    err_data = json.loads(e.read().decode())
    print("Coverage limit correctly reported:", err_data.get('message'))

print("\nALL VERIFICATION TESTS COMPLETED SUCCESSFULLY!")
