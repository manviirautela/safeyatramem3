"""Build the mappable official blackspot section from the app's OSM route geometry.

PWD chainage endpoints for Kasba Ghat are 17.000–17.750 km. The geometry is
interpolated along the current Nandprayag→Ghat OSM route and is approximate.
"""
import json
from pathlib import Path
import sys

from pyproj import Transformer
from shapely import transform
from shapely.geometry import LineString, mapping
from shapely.ops import substring

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app

DATA = Path(__file__).resolve().parents[1] / "static" / "data"
client = app.app.test_client()
response = client.post("/api/find-route", json={
    "source_lat": 30.3279, "source_lon": 79.3214,
    "dest_lat": 30.25848, "dest_lon": 79.44812, "lambda": 0,
})
if response.status_code != 200:
    raise RuntimeError(f"Could not resolve the Nandprayag–Ghat OSM route: {response.get_json()}")
route_feature = response.get_json()["routes"]["shortest"]
coords = route_feature["geometry"]["coordinates"]
segments = route_feature["properties"].get("segments", [])
# The OSM route first reaches the PWD motor-road alignment over the NH7 connector.
# Start PWD chainage after that connector rather than from the town search point.
road_origin_offset_m = 0
for segment in segments:
    if segment.get("road_name") != "NH7":
        break
    road_origin_offset_m += int(segment.get("distance_m", 0))
if road_origin_offset_m <= 0:
    raise RuntimeError("Could not establish the Nandprayag OSM motor-road start from route segments")
line = LineString(coords)
forward = Transformer.from_crs("EPSG:4326", "EPSG:32644", always_xy=True).transform
backward = Transformer.from_crs("EPSG:32644", "EPSG:4326", always_xy=True).transform
metric_line = transform(line, forward, interleaved=False)
chainage_start_m = road_origin_offset_m + 17_000
chainage_end_m = road_origin_offset_m + 17_750
if metric_line.length < chainage_end_m:
    raise RuntimeError(f"OSM route is only {metric_line.length:.1f} m; cannot map official PWD chainage")
section = transform(substring(metric_line, chainage_start_m, chainage_end_m), backward, interleaved=False)
feature = {
    "type": "Feature", "id": "PWD-CHAMOLI-KASBA-GHAT-2017",
    "geometry": mapping(section),
    "properties": {
        "id": "PWD-CHAMOLI-KASBA-GHAT-2017", "name": "Kasba Ghat blackspot section",
        "road_name": "Nandprayag–Ghat Motor Road", "chainage_km": "17.000–17.750",
        "section_length_m": 750, "record_type": "Officially identified blackspot road section",
        "hazard_description": "Sharp bends and steep gradient",
        "source_years": "2013–2016 accident data; PWD site inspection 2017-02-18",
        "geometry_status": "approximate_chainage_on_OSM_route",
        "geometry_method": f"PWD chainage interval projected along app Nandprayag-to-Ghat OSM route after its {road_origin_offset_m} m NH7 connector; not a surveyed PWD centerline",
        "accident_count": None, "risk_score": None,
        "source_url": "https://cdnbbsr.s3waas.gov.in/s31e0a84051e6a4a7381473328f43c4884/uploads/2025/05/202505081831439741.pdf",
        "source_detail": "Identified Black Spots (PWD Uttarakhand), Kasba Ghat row gives ODR chainage 17.000–17.750 km and notes completed mitigation.",
        "coordinate_order": "[longitude, latitude]",
    },
}
out = {"type": "FeatureCollection", "name": "Chamoli official identified blackspot corridors",
       "district": "Chamoli", "state": "Uttarakhand", "features": [feature]}
(DATA / "accident_risk.geojson").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"Wrote accident_risk.geojson with a {section.length:.6f}-degree approximate corridor")
