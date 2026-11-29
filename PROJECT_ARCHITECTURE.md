# SafeYatra architecture

## Request flow

The Flask application (`app.py`) serves the page and JSON endpoints. On startup it validates the GADM reference boundary, clips the OSM road graph, builds a NetworkX graph and spatial index, and matches Member 2 exposure pieces. Leaflet renders the boundary, roads, exposure lines, historical inventory and three static, georeferenced raster PNGs. Browser JavaScript calls the search, route, statistics, analytics and layer APIs.

## Runtime data path

`static/data/` contains the deployment-ready data. Source GeoTIFFs remain in the separate Member 1/2 repository; runtime reads rendered PNG overlays and the bounds manifest, so Rasterio/GDAL are not server dependencies. Road topology and susceptibility data load from the committed road GeoJSON, exposure GeoJSON and raster exports.

## Routing

Route endpoints are checked against the Chamoli GADM 4.1 reference polygon, snapped to a graph node, then routed on connected OSM edge geometry. The shortest path minimizes distance. A separate risk-weighted candidate minimizes `distance × (1 + 3λ × exposure_index/100)` over known exposure; unknown edges retain distance-only cost. Route exposure is a distance-weighted mean over known edges, and coverage reports the share of route distance with known values. A lower-exposure label requires lower measured exposure and complete coverage for both routes. It is not a safety guarantee.

## Security and operations

Flask sessions use HTTP-only and SameSite=Lax cookies; HTTPS deployments should set `COOKIE_SECURE=true`. Configure a persistent random `SECRET_KEY`, keep debug off, and use one worker unless memory behavior is measured. The bundled JSON user store is single-instance demonstration storage only. `/healthz` reports application/data readiness.

## Contributions

- **Member 1:** AHP susceptibility analysis, class rasters, Chamoli reference boundary and historical landslide inventory.
- **Member 2:** 5,948 road exposure pieces, Random Forest susceptibility classes/probabilities/metrics/feature importance, annual accident analysis and two documented but unlocated blackspot candidates.
- **Member 3:** Flask/Leaflet integration, routing/search UI, APIs, analytics, georeferenced web overlays, verification and deployment documentation.
