import urllib.request, urllib.parse, json, unicodedata

def clean_str(s):
    if not s:
        return ""
    # normalize unicode accents like Joshīmath -> Joshimath
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode('utf-8')
    return s.strip()

places = ["Gopeshwar", "Joshimath", "Auli", "Badrinath", "Karnaprayag", "Nandprayag"]
for q in places:
    params = urllib.parse.urlencode({
        "q": f"{q}, Uttarakhand, India",
        "format": "json",
        "limit": 1,
        "addressdetails": 1,
        "countrycodes": "in",
        "viewbox": "79.0759,31.0723,80.1020,29.9255",
        "bounded": 0
    })
    url = f"https://nominatim.openstreetmap.org/search?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "SafeYatra-Test/1.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode())
        if data:
            r = data[0]
            addr = r.get("address", {})
            name = clean_str(r.get("name") or q)
            vt = clean_str(addr.get("village") or addr.get("town") or addr.get("suburb") or addr.get("hamlet") or "")
            tehsil = clean_str(addr.get("county") or "")
            district = clean_str(addr.get("state_district") or addr.get("district") or "Chamoli")
            state = clean_str(addr.get("state") or "Uttarakhand")
            
            # Smart deduplication:
            # build tokens:
            tokens = []
            for item in [name, vt, tehsil, district, state]:
                item_clean = item.strip()
                if not item_clean:
                    continue
                # check if this item is essentially redundant with already added tokens
                # e.g., if item is "Joshimath" and token has "Joshimath", or "Joshimath Tehsil" when token is "Joshimath"
                already = False
                for t in tokens:
                    if item_clean.lower() == t.lower():
                        already = True
                        break
                    if item_clean.lower() in t.lower() and len(item_clean) >= 4:
                        already = True
                        break
                if not already:
                    tokens.append(item_clean)
            
            clean_display = ", ".join(tokens)
            print(f"Query: {q} => Clean Label: '{clean_display}' (Tokens: {tokens})")
