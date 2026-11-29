import urllib.request, urllib.parse, json, time

places = ['Gopeshwar', 'Joshimath', 'Auli', 'Badrinath', 'Karnaprayag']
for q in places:
    params = urllib.parse.urlencode({
        'q': f'{q}, Uttarakhand, India',
        'format': 'json',
        'limit': 3,
        'addressdetails': 1,
        'countrycodes': 'in',
        'viewbox': '79.0759,31.0723,80.1020,29.9255',
        'bounded': 0
    })
    url = f'https://nominatim.openstreetmap.org/search?{params}'
    req = urllib.request.Request(url, headers={'User-Agent': 'SafeYatra-Test/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            print(f'=== {q} ({len(data)} results) ===')
            for r in data[:2]:
                addr = r.get('address', {})
                name = r.get('name') or addr.get('village') or addr.get('town') or q
                vt = addr.get('village') or addr.get('town') or addr.get('suburb') or addr.get('city') or ''
                dist = addr.get('county') or addr.get('state_district') or ''
                print(f"  name: {name} | type: {r.get('type')} | vt: {vt} | dist: {dist} | lat: {r.get('lat')}, lon: {r.get('lon')}")
    except Exception as e:
        print(f'Error for {q}: {e}')
    time.sleep(1.1)
