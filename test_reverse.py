import urllib.request, urllib.parse, json

url = "https://nominatim.openstreetmap.org/reverse?lat=30.4088&lon=79.3185&format=json&addressdetails=1"
req = urllib.request.Request(url, headers={'User-Agent': 'SafeYatra-Test/1.0'})
with urllib.request.urlopen(req, timeout=10) as resp:
    data = json.loads(resp.read().decode())
    print("Reverse result:")
    print("Name:", data.get("name"))
    print("Display:", data.get("display_name"))
    print("Address:", data.get("address"))
