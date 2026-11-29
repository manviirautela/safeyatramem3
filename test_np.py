import urllib.request, urllib.parse, json

params = urllib.parse.urlencode({
    "q": "Nandprayag, Uttarakhand, India",
    "format": "json",
    "limit": 5,
    "addressdetails": 1,
    "countrycodes": "in"
})
url = f"https://nominatim.openstreetmap.org/search?{params}"
req = urllib.request.Request(url, headers={"User-Agent": "SafeYatra-Test/1.0"})
with urllib.request.urlopen(req) as resp:
    data = json.loads(resp.read().decode())
    for r in data:
        print("Name:", r.get("name"), "| type:", r.get("type"), "| class:", r.get("class"))
