import urllib.request
import urllib.parse
import json

query = """
[out:json][timeout:30];
relation(374815);
map_to_area->.chamoli;
(
  node["place"~"town|village|suburb|locality"](area.chamoli);
);
out body;
"""
req_data = urllib.parse.urlencode({'data': query}).encode('utf-8')
req = urllib.request.Request('https://overpass-api.de/api/interpreter', data=req_data, headers={'User-Agent': 'SafeYatra-Audit/1.0'})
try:
    with urllib.request.urlopen(req, timeout=30) as resp:
        osm_res = json.loads(resp.read().decode('utf-8'))
        nodes = osm_res.get('elements', [])
        print('Total settlements in Chamoli from OSM:', len(nodes))
        sample = [n for n in nodes if any(k in (n.get('tags', {}).get('name') or '').lower() for k in ['gopeshwar', 'chamoli', 'joshimath', 'badrinath', 'auli', 'karnaprayag', 'nandprayag', 'pipalkoti'])]
        for s in sample:
            t = s.get('tags', {})
            print(t.get('name'), '|', s['lat'], s['lon'], '|', t.get('place'))
except Exception as e:
    print('Error:', e)
