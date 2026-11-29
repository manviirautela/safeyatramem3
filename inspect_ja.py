import urllib.request, json, math

req = urllib.request.Request('http://127.0.0.1:5000/api/find-route', 
    data=json.dumps({'source_lat': 30.55558, 'source_lon': 79.56126, 'dest_lat': 30.53779, 'dest_lon': 79.56572}).encode('utf-8'),
    headers={'Content-Type': 'application/json'})
with urllib.request.urlopen(req) as resp:
    data = json.loads(resp.read().decode())

shortest = data['routes']['shortest']
coords = shortest['geometry']['coordinates'] # [lon, lat]
print(f"Coordinates count: {len(coords)}")

# Check distance between successive points
small_steps = 0
large_jumps = 0
reversals = 0
for i in range(len(coords) - 1):
    c1 = coords[i]
    c2 = coords[i+1]
    d = math.hypot(c2[0] - c1[0], c2[1] - c1[1]) * 111000 # approx meters
    if d > 200:
        large_jumps += 1
        print(f"Large jump at {i}: {d:.1f}m between {c1} and {c2}")
    if i < len(coords) - 2:
        c3 = coords[i+2]
        # Check angle / reversal: vector c1->c2 and c2->c3
        v1 = (c2[0]-c1[0], c2[1]-c1[1])
        v2 = (c3[0]-c2[0], c3[1]-c2[1])
        dot = v1[0]*v2[0] + v1[1]*v2[1]
        m1 = math.hypot(*v1)
        m2 = math.hypot(*v2)
        if m1 > 0 and m2 > 0 and dot / (m1*m2) < -0.9: # Acute hairpin or 180 backtrack
            reversals += 1
            if reversals < 5:
                print(f"Reversal at step {i}: {c1} -> {c2} -> {c3}")

print(f"Large jumps: {large_jumps}, Reversals: {reversals}")

alt = data['routes'].get('alternative')
if alt:
    print(f"Alternative exists with {len(alt['geometry']['coordinates'])} coordinates")
