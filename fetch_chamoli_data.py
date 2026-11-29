import urllib.request
import urllib.parse
import json
import os
import math

DATA_DIR = os.path.join(os.path.dirname(__file__), "static", "data")
os.makedirs(DATA_DIR, exist_ok=True)

# 1. Fetch Official Chamoli District Boundary from Nominatim / OSM
print("1. Fetching Chamoli District Boundary from Nominatim (OSM Relation 374815)...")
nom_url = "https://nominatim.openstreetmap.org/search?q=Chamoli+District,+Uttarakhand&format=json&polygon_geojson=1"
req = urllib.request.Request(nom_url, headers={"User-Agent": "SafeYatra-GeoData/2.0"})
with urllib.request.urlopen(req, timeout=15) as resp:
    nom_data = json.loads(resp.read().decode())

if nom_data:
    item = nom_data[0]
    boundary_geom = item["geojson"]
    boundary_geojson = {
        "type": "FeatureCollection",
        "name": "chamoli_district_boundary",
        "crs": { "type": "name", "properties": { "name": "urn:ogc:def:crs:OGC:1.3:CRS84" } },
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "district": "Chamoli",
                    "state": "Uttarakhand",
                    "country": "India",
                    "osm_id": item.get("osm_id"),
                    "display_name": item.get("display_name"),
                    "source": "OpenStreetMap Relation 374815 (authoritative administrative boundary)",
                    "boundingbox": item.get("boundingbox")
                },
                "geometry": boundary_geom
            }
        ]
    }
    boundary_path = os.path.join(DATA_DIR, "chamoli_boundary.geojson")
    with open(boundary_path, "w", encoding="utf-8") as f:
        json.dump(boundary_geojson, f, indent=2)
    print(f"Saved Chamoli boundary to {boundary_path}")

# 2. Fetch Chamoli Road Network from OpenStreetMap Overpass API
print("2. Fetching genuine Chamoli road network from Overpass API...")
# Query primary, trunk, secondary, tertiary, unclassified routes in Chamoli
# Chamoli relation is 374815
# Overpass QL:
overpass_query = """
[out:json][timeout:90];
relation(374815);
map_to_area->.chamoli;
(
  way["highway"~"trunk|primary|secondary|tertiary|unclassified|residential|trunk_link|primary_link|secondary_link"](area.chamoli);
);
out body geom;
"""

overpass_url = "https://overpass-api.de/api/interpreter"
req_data = urllib.parse.urlencode({"data": overpass_query}).encode("utf-8")
req = urllib.request.Request(overpass_url, data=req_data, headers={"User-Agent": "SafeYatra-GeoData/2.0"})

try:
    with urllib.request.urlopen(req, timeout=90) as resp:
        osm_res = json.loads(resp.read().decode("utf-8"))
    
    elements = osm_res.get("elements", [])
    print(f"Downloaded {len(elements)} road elements from Overpass.")

    features = []
    for el in elements:
        if el.get("type") == "way" and "geometry" in el:
            coords = [[pt["lon"], pt["lat"]] for pt in el["geometry"]]
            if len(coords) < 2:
                continue
            
            tags = el.get("tags", {})
            road_name = tags.get("name:en") or tags.get("name") or tags.get("ref") or "Unnamed Road"
            highway_type = tags.get("highway", "road")
            ref = tags.get("ref", "")
            
            features.append({
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": coords
                },
                "properties": {
                    "osm_id": el["id"],
                    "road_name": road_name,
                    "road_type": highway_type,
                    "ref": ref,
                    "maxspeed": tags.get("maxspeed", ""),
                    "surface": tags.get("surface", ""),
                    "source": "OpenStreetMap",
                    "risk_score": None  # Real OSM roads do not have synthetic risk scores attached
                }
            })
    
    roads_geojson = {
        "type": "FeatureCollection",
        "name": "chamoli_roads_osm",
        "crs": { "type": "name", "properties": { "name": "urn:ogc:def:crs:OGC:1.3:CRS84" } },
        "features": features
    }

    roads_path = os.path.join(DATA_DIR, "roads.geojson")
    with open(roads_path, "w", encoding="utf-8") as f:
        json.dump(roads_geojson, f)
    print(f"Saved {len(features)} roads to {roads_path} (size: {os.path.getsize(roads_path) / 1024:.1f} KB)")

except Exception as e:
    print(f"Error fetching from Overpass: {e}")
