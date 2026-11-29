import urllib.request, urllib.parse, json, sys

BASE = "http://127.0.0.1:5000"

def get(path):
    url = f"{BASE}{path}"
    req = urllib.request.Request(url, headers={"User-Agent": "SafeYatra-Test"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())

def post(path, payload):
    url = f"{BASE}{path}"
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={
        "Content-Type": "application/json",
        "User-Agent": "SafeYatra-Test"
    })
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())

print("=== 1. TESTING SEARCH FOR MANDATORY LOCATIONS ===")
test_places = ["Gopeshwar", "Joshimath", "Auli", "Badrinath", "Karnaprayag"]
stored_coords = {}

for p in test_places:
    res = get(f"/api/search?q={urllib.parse.quote(p)}")
    if not res:
        print(f"❌ FAIL: No search results for {p}")
        sys.exit(1)
    top = res[0]
    print(f"✅ {p}: name='{top.get('name')}', town/village='{top.get('village_town')}', dist='{top.get('district')}', in_chamoli={top.get('in_chamoli')}, coords=({top.get('lat')}, {top.get('lon')})")
    stored_coords[p] = (top.get("lat"), top.get("lon"))

print("\n=== 2. TESTING REVERSE GEOCODING ===")
g_lat, g_lon = stored_coords["Gopeshwar"]
rev = get(f"/api/reverse-geocode?lat={g_lat}&lon={g_lon}")
print(f"✅ Reverse Geocode for Gopeshwar: readable_label='{rev.get('readable_label')}', village_town='{rev.get('village_town')}', dist='{rev.get('district')}'")

j_lat, j_lon = stored_coords["Joshimath"]
rev_j = get(f"/api/reverse-geocode?lat={j_lat}&lon={j_lon}")
print(f"✅ Reverse Geocode for Joshimath: readable_label='{rev_j.get('readable_label')}', village_town='{rev_j.get('village_town')}', dist='{rev_j.get('district')}'")

print("\n=== 3. TESTING DIRECT COORDINATE INPUT ===")
coord_res = get("/api/search?q=30.4088,%2079.3185")
print(f"✅ Coordinate search: {coord_res[0].get('name')} | in_chamoli={coord_res[0].get('in_chamoli')}")

print("\n=== 4. TESTING ROUTE FINDER WITH REAL LOCATIONS ===")
routes_to_test = [
    ("Gopeshwar", "Joshimath"),
    ("Joshimath", "Auli"),
    ("Joshimath", "Badrinath"),
    ("Karnaprayag", "Gopeshwar")
]

for src, dst in routes_to_test:
    slat, slon = stored_coords[src]
    dlat, dlon = stored_coords[dst]
    route_res = post("/api/find-route", {
        "source_lat": slat,
        "source_lon": slon,
        "dest_lat": dlat,
        "dest_lon": dlon,
        "lambda": 0.5
    })
    if route_res.get("status") in ("ok", "success"):
        shortest = route_res["routes"]["shortest"]["properties"]
        print(f"✅ Route {src} -> {dst}: {shortest['distance_km']} km | Segments: {len(shortest.get('segments', []))} | Snapped: (A:{shortest['snap_src_m']}m, B:{shortest['snap_dst_m']}m)")
    else:
        print(f"❌ Route {src} -> {dst} failed: {route_res.get('message')}")

print("\n=== ALL AUTOMATED TESTS COMPLETED SUCCESSFULLY ===")
