# Safe Yatra · Chamoli

Safe Yatra is a Flask and Leaflet web application for exploring mapped road landslide exposure and route alternatives in Chamoli district, Uttarakhand. It combines the committed OpenStreetMap road network and district boundary with Member 2 road exposure and accident analytics, and transparent susceptibility overlays generated from Member 1 and Member 2 GeoTIFFs.

## Features

- Search verified Chamoli settlements and district-filtered Nominatim results. Search results are checked against the supplied district polygon.
- Route between coordinates on the committed 78,601-node OpenStreetMap road graph. The app reports the shortest path and, when the graph supports a distinct candidate, an alternative path.
- Compare distance and mapped road susceptibility exposure. The alternative is called risk-avoiding only when its measured index is lower; otherwise it is labeled as an alternative. Missing road coverage is reported as unknown and excluded from the weighted exposure index.
- View the 5,948 real Member 2 road exposure features, with original exposure classes and values.
- Toggle three georeferenced raster overlays independently: Member 1 AHP classes, Member 2 Random Forest classes, and Member 2 Random Forest probability. Each layer has its own legend and opacity control. Pixels outside the district boundary and source NoData are transparent.
- Review aggregate annual accident statistics (2001–2022; 979 compiled records) and supplied Random Forest model metrics.
- Use the responsive map and route controls on desktop and mobile.

## Architecture

- `app.py` provides Flask pages and JSON APIs, exact district-polygon validation, the OSM graph loader, Dijkstra distance routing, risk-cost alternative routing, and account/session endpoints.
- `templates/index.html`, `static/css/style.css`, and `static/js/` implement the Leaflet interface, layers, route comparison, search, and analytics dashboard.
- `static/data/` contains the Chamoli boundary, road graph, road exposure GeoJSON, aggregate CSV/JSON analytics, raster PNG overlays, and the raster metadata manifest. These are committed runtime assets; production does not need GIS software or the source GeoTIFFs.
- `scripts/build_susceptibility_overlays.py` reproduces the transparent, EPSG:3857 web overlays from the actual source GeoTIFFs and the committed district boundary. Source LFS rasters are optional for normal app operation.

## Requirements

- Python 3.10 or newer
- Flask, NetworkX, Shapely, SciPy, and NumPy from `requirements.txt`
- A modern browser and outbound internet for OpenStreetMap tiles and live Nominatim search
- Optional only for regenerating overlays: Rasterio and Pillow from `requirements-raster-build.txt`

## Local installation

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:SECRET_KEY = (python -c "import secrets; print(secrets.token_urlsafe(48))")
python app.py
```

Open `http://127.0.0.1:5000/`. For production, use a WSGI server; do not use the Flask development server.

### Linux / macOS

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
python app.py
```

## Public deployment

Deploy the repository root as a Python web service using Python 3.10+ and this start command:

```bash
python -m pip install -r requirements.txt gunicorn
gunicorn --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:${PORT:-8000} app:app
```

Set `SECRET_KEY` to a persistent, randomly generated secret in the host's secret/environment settings. Set `COOKIE_SECURE=true` when HTTPS is enabled. Keep the full `static/data/` directory in the deployment artifact. The map requires outbound HTTPS access to its tile provider and Nominatim; use an appropriate hosted geocoder or provider for production-scale traffic and observe Nominatim's usage policy. The application builds the OSM graph at process start; one worker is the conservative default because each worker keeps a graph and spatial index in memory.

The current account feature stores user records in a local `users.json` file. That file is ignored by Git and is created only at runtime; this storage is suitable only for a single-instance demonstration. For public multi-instance use, replace it with a managed database, add operational account controls, and enable HTTPS. Do not restore historical account records from Git history.

See [DEPLOYMENT.md](DEPLOYMENT.md) for fuller deployment and overlay rebuild guidance.

## GIS and routing methodology

- All source rasters are in EPSG:32644 (UTM zone 44N), on a roughly 28.64 m grid. The committed overlay PNGs are reprojected to EPSG:3857 and use bounds from `static/data/susceptibility_rasters.json` for Leaflet alignment.
- AHP and RF class maps preserve the supplied ordinal classes 1–5. The RF probability layer shows the supplied continuous probability values (valid source range 0–0.99055). Alpha transparency combines source NoData with the district boundary polygon.
- Road features are joined to graph edges by source OSM way ID. Member 2 `mean_susc` classes 1–5 are linearly represented as a 0–100 exposure index for routing and warning display. A route index is a distance-weighted average over only matched road distance; the coverage percentage reports the matched fraction. No matched values produce an unknown index, not zero risk.
- The shortest route minimizes OSM edge distance. A candidate alternative uses susceptibility-weighted road costs when a sufficiently distinct path exists; it is described as risk-avoiding only if its measured index is lower than the shortest route's index. The algorithm does not claim that every origin/destination has a second route.
- Settlement directory coordinates are explicitly listed in `app.py`; external geocoder matches are retained only when their coordinates are covered by the committed boundary polygon. Route requests with either endpoint outside that polygon are rejected before road snapping.

## Data sources and limitations

- Member 1 AHP susceptibility GeoTIFFs and Member 2 Random Forest susceptibility GeoTIFFs and road/accident outputs are supplied project data. The source TIFFs were retrieved from the team GIS repository through Git LFS for raster validation and overlay generation. The team repository is not part of this application repository's deployment.
- Roads and map tiles are based on OpenStreetMap. Route connectivity and accuracy are limited by the committed road extract, its topology, and snapping to the nearest mapped road. The road data is not live traffic or closure data.
- Exposure classes and raster susceptibility are modelled/mapped susceptibility, not calibrated forecasts, real-time warnings, or guarantees of safety. The route index is not a probability of a landslide or a casualty.
- Accident data is aggregate by year. The supplied accident location/blackspot layers are empty placeholders; the dashboard does not invent or imply accident coordinates.
- Nominatim and tile services can be rate-limited or unavailable. The explicit settlement directory remains available without live geocoding.
- The one tested Mana–Badrinath route pair has no connected path in the committed OSM graph; the app returns a no-path response instead of inventing a route.

## Verification

Final verification on the Member 3 development branch included 11 successful real settlement-to-settlement route combinations, one expected no-path case, route geometry checks against the Chamoli polygon, unknown-exposure handling, layer asset/alpha checks, exposure class and graph-linkage counts, API smoke checks, and desktop/mobile browser inspection. See the completion report/PR for commit-specific results.

## Source control

Changes belong on `codex/member3-safeyatra-complete` in the Member 3 application repository. Do not push application changes to the GIS/ML team repository. `users.json`, environment files, bytecode and local caches are excluded from Git.
