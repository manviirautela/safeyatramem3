# Data sources and provenance

| Dataset | Provenance | Treatment / limits |
|---|---|---|
| Chamoli boundary | Member 1 GADM 4.1 `GID_2=IND.35.3_1` | WGS84 reference polygon; not a legal survey. |
| Road network | Project OSM extract in `static/data/roads.geojson` | Clipped to the reference polygon; static and undirected. OpenStreetMap attribution is shown in the map. |
| Road susceptibility exposure | Member 2 `road_landslide_exposure_final.geojson` | 5,948 segment records, including 96 unclassified; unmatched graph edges remain unknown. |
| AHP susceptibility | Member 1 final raster/class GeoTIFFs | Reprojected/masked to transparent EPSG:3857 web PNG; source hashes and metadata are in the raster manifest. |
| RF susceptibility | Member 2 class and probability GeoTIFFs | Reprojected/masked to transparent web PNG; model was not retrained. |
| Historical landslides | Member 1 GPKG inventory | 62 polygons, reprojected/clipped; attributes are not route risk scores. |
| Accident annual totals | Member 2 processed CSVs and analysis | 979 records aggregated over 2001–2022; Member 2 notes original official records need independent checking. |
| Blackspot candidates | Member 2 raw/processed `chamoli_blackspots.csv` | Two named/chainaged locations, no coordinates, chainage datum, record year or individual crash count. `blackspot_inventory.json` preserves them without plotting fabricated points. |
| Settlement search | Existing project directory plus on-demand Nominatim | Local results remain available offline and are boundary checked. OSM attribution applies; Nominatim may be unavailable/rate-limited. |

Source GIS repository: [Safeyatra-chamoli](https://github.com/vishakhabishtt/Safeyatra-chamoli). The application repository is the Member 3 integration. Do not write generated changes back to the team GIS repository.
