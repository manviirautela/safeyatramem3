import urllib.request, json, math

routes_to_test = [
    ("Joshimath", 30.55558, 79.56126, "Auli", 30.53779, 79.56572),
    ("Joshimath", 30.55558, 79.56126, "Badrinath", 30.74233, 79.49303),
    ("Gopeshwar", 30.40878, 79.31855, "Joshimath", 30.55558, 79.56126),
    ("Karnaprayag", 30.22954, 79.21081, "Nandprayag", 30.33166, 79.32103)
]

for s_name, slat, slon, d_name, dlat, dlon in routes_to_test:
    req = urllib.request.Request('http://127.0.0.1:5000/api/find-route', 
        data=json.dumps({'source_lat': slat, 'source_lon': slon, 'dest_lat': dlat, 'dest_lon': dlon}).encode('utf-8'),
        headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req) as resp:
        data = json.loads(resp.read().decode())
    
    sh = data['routes']['shortest']
    geom = sh['geometry']
    coords = geom['coordinates']
    props = sh['properties']
    
    print(f"\n==================== {s_name} -> {d_name} ====================")
    print(f"Source Coords: ({slat:.5f}, {slon:.5f})")
    print(f"Dest Coords:   ({dlat:.5f}, {dlon:.5f})")
    print(f"Geom Type:     {geom['type']}")
    print(f"Coords Count:  {len(coords)}")
    print(f"Distance:      {props['distance_km']} km ({props['distance_m']} m)")
    print(f"Segments ({len(props['segments'])}):")
    for s in props['segments']:
        print(f"   - {s['road_name']}: {s['distance_m']} m")
    print(f"Connectivity:  {props.get('road_connectivity')}")
    print(f"Snapping:      A: {props.get('snap_src_m')}m, B: {props.get('snap_dst_m')}m")
    
    # Check for duplicate consecutive coordinates
    consec_dups = 0
    for i in range(len(coords) - 1):
        if coords[i] == coords[i+1]:
            consec_dups += 1
    print(f"Consecutive duplicate coords: {consec_dups}")
    
    # Check coordinate order: in Chamoli, Lon is ~79.1 to 80.1, Lat is ~30.0 to 31.0
    first_pt = coords[0]
    lon_valid = 78.5 <= first_pt[0] <= 80.5
    lat_valid = 29.5 <= first_pt[1] <= 31.5
    print(f"Coord order check: [lon={first_pt[0]}, lat={first_pt[1]}] -> Lon in range: {lon_valid}, Lat in range: {lat_valid}")
    
    alt = data['routes'].get('alternative')
    if alt:
        print(f"Alternative:   {alt['properties']['route_name']} ({alt['properties']['distance_km']} km)")
    else:
        print(f"Alternative:   None (Single Corridor: {data['routes'].get('corridor_note')})")
