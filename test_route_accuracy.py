import urllib.request, urllib.parse, json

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

print("=== 1. TEST SEARCH DEDUPLICATION AND CLEAN LABELS ===")
places = ["Joshimath", "Auli", "Badrinath", "Gopeshwar", "Karnaprayag", "Nandprayag"]
coords = {}

for p in places:
    res = get(f"/api/search?q={urllib.parse.quote(p)}")
    if not res:
        print(f"❌ FAIL: {p}")
        continue
    top = res[0]
    coords[p] = (top["lat"], top["lon"])
    print(f"📍 {p}:")
    print(f"   Name: '{top['name']}'")
    print(f"   Clean Label: '{top.get('clean_label')}'")
    print(f"   Coords: ({top['lat']:.5f}, {top['lon']:.5f}) | In Chamoli: {top['in_chamoli']}")

print("\n=== 2. TEST 4 MANDATORY ROUTING PAIRS ===")
routes_to_test = [
    ("Joshimath", "Auli"),
    ("Joshimath", "Badrinath"),
    ("Gopeshwar", "Joshimath"),
    ("Karnaprayag", "Nandprayag")
]

results = []

for src, dst in routes_to_test:
    slat, slon = coords[src]
    dlat, dlon = coords[dst]
    
    route_res = post("/api/find-route", {
        "source_lat": slat,
        "source_lon": slon,
        "dest_lat": dlat,
        "dest_lon": dlon,
        "lambda": 0.5
    })
    
    if route_res.get("status") == "ok":
        r = route_res["routes"]
        p1 = r["shortest"]["properties"]
        p2 = r.get("alternative")
        corridor_note = r.get("corridor_note")
        
        info = {
            "pair": f"{src} -> {dst}",
            "route1_name": p1["route_name"],
            "route1_dist": f"{p1['distance_km']} km",
            "route1_segments": len(p1.get("segments", [])),
            "route1_connectivity": p1["road_connectivity"],
            "route1_snap": f"A:{p1['snap_src_m']}m, B:{p1['snap_dst_m']}m",
            "route1_risk": p1["risk_status"],
            "has_alternative": p2 is not None
        }
        
        print(f"\n✅ ROUTE: {src} -> {dst}")
        print(f"   Route 1: {p1['route_name']} ({p1['distance_km']} km)")
        print(f"   Connectivity: {p1['road_connectivity']}")
        print(f"   Snapping: A snapped within {p1['snap_src_m']}m, B within {p1['snap_dst_m']}m")
        print(f"   Risk Score: {p1['risk_score']} ({p1['risk_status']})")
        print(f"   Segments ({len(p1['segments'])}): {', '.join([s['road_name'] + ' (' + str(round(s['distance_m']/1000, 2)) + ' km)' for s in p1['segments']])}")
        
        if p2:
            p2_props = p2["properties"]
            info["route2_name"] = p2_props["route_name"]
            info["route2_dist"] = f"{p2_props['distance_km']} km"
            print(f"   Route 2 (Alternative): {p2_props['route_name']} ({p2_props['distance_km']} km)")
            print(f"   Explanation: {p2_props['selection_explanation']}")
        else:
            print(f"   Single Corridor: No overlapping duplicate geometry created.")
            print(f"   Corridor Note: {corridor_note}")
            info["route2_name"] = "N/A (Single Corridor)"
            info["route2_dist"] = "N/A"
            
        results.append(info)
    else:
        print(f"❌ ROUTE FAILED: {src} -> {dst}: {route_res}")

print("\n=== SUMMARY COMPLETED ===")
