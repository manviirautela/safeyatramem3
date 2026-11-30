# SafeYatra architecture

## Request flow

The Flask application (`app.py`) serves the page and JSON endpoints. On startup it validates the GADM reference boundary, clips OSM roads while constructing a compact NetworkX graph, builds a NumPy-backed `cKDTree`, and matches Member 2 exposure pieces. It does not retain a second clipped road GeoJSON object or an exposure GeoJSON object cache. The road API builds clipped output on demand, and the already clipped exposure file is served directly. Leaflet renders the boundary, roads, exposure lines, historical inventory and three static, georeferenced raster PNGs. Browser JavaScript calls the search, route, statistics, analytics and layer APIs.

## Runtime data path

`static/data/` contains the deployment-ready data. Source GeoTIFFs remain in the separate Member 1/2 repository; runtime reads rendered PNG overlays and the bounds manifest, so Rasterio/GDAL are not server dependencies. Road topology and susceptibility data load from the committed road GeoJSON, exposure GeoJSON and raster exports.

## Routing

Route endpoints are checked against the Chamoli GADM 4.1 reference polygon, snapped to a graph node, then routed on connected OSM edge geometry. Bidirectional Dijkstra finds the shortest path and candidate path(s). Risk weights are callable functions of each edge and request lambda; the shared graph is immutable during requests, and no full graph copies are made. Unknown edges retain distance-only cost. One graph search runs at a time per worker, with a retryable 503 response when another route request is active. Route exposure is a distance-weighted mean over known edges, and coverage reports the share of route distance with known values. A lower-exposure label requires lower measured exposure and complete coverage for both routes. It is not a safety guarantee.

The browser draws all calculated paths as separate Leaflet layers. The shortest path is blue and an actual lower-exposure candidate is green; unselected paths use reduced opacity. Route cards and map lines select a path, update its route-specific warnings and segment list, and keep the active path as the target for saving. Endpoint and lambda changes invalidate displayed results, abort the previous fetch, and ignore stale responses. A debounced request runs once both endpoints are set. The UI automatically frames the selected geometry and distinguishes network errors, timeouts, backend overload, invalid endpoints, and disconnected routes.

## Security and operations

Flask sessions use HTTP-only and SameSite=Lax cookies; HTTPS deployments should set `COOKIE_SECURE=true`. Configure a persistent random `SECRET_KEY`, keep debug off, and use one Gunicorn worker with two threads. The geocoding caches have a fixed 128-entry bound each. `/healthz` reports application/data readiness. Local Windows memory measurements are documented in `ROUTING_MEMORY_REPORT.md`; Render memory and logs require deployment-side access and have not yet been rechecked for these changes.

## Contributions

- **Member 1:** AHP susceptibility analysis, class rasters, Chamoli reference boundary and historical landslide inventory.
- **Member 2:** 5,948 road exposure pieces, Random Forest susceptibility classes/probabilities/metrics/feature importance, annual accident analysis and two documented but unlocated blackspot candidates.
- **Member 3:** Flask/Leaflet integration, routing/search UI, APIs, analytics, georeferenced web overlays, verification and deployment documentation.
