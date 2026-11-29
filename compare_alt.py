import urllib.request, json

req = urllib.request.Request('http://127.0.0.1:5000/api/find-route', 
    data=json.dumps({'source_lat': 30.55558, 'source_lon': 79.56126, 'dest_lat': 30.53779, 'dest_lon': 79.56572}).encode('utf-8'),
    headers={'Content-Type': 'application/json'})
with urllib.request.urlopen(req) as resp:
    data = json.loads(resp.read().decode())

shortest = data['routes']['shortest']
coords1 = shortest['geometry']['coordinates']
alt = data['routes']['alternative']
coords2 = alt['geometry']['coordinates']

# Compare the two coordinate sets
s1 = [tuple(c) for c in coords1]
s2 = [tuple(c) for c in coords2]

common = set(s1).intersection(set(s2))
print(f"Route 1: {len(s1)} coords")
print(f"Route 2: {len(s2)} coords")
print(f"Common coords: {len(common)} ({len(common)/len(s1)*100:.1f}%)")

# Where do they diverge and re-converge?
divergence_ranges = []
in_divergence = False
start_idx = None
for i in range(min(len(s1), len(s2))):
    if s1[i] != s2[i]:
        if not in_divergence:
            in_divergence = True
            start_idx = i
    else:
        if in_divergence:
            in_divergence = False
            divergence_ranges.append((start_idx, i))
if in_divergence:
    divergence_ranges.append((start_idx, min(len(s1), len(s2))))

print("Divergence ranges:", divergence_ranges)
