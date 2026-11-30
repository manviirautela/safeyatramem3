# SafeYatra — Chamoli Road and Landslide Decision Support

[![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/) [![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15%2B-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/) [![Supabase](https://img.shields.io/badge/Supabase-Postgres-3FCF8E?logo=supabase&logoColor=white)](https://supabase.com/) [![Leaflet](https://img.shields.io/badge/Leaflet-1.9-199900?logo=leaflet&logoColor=white)](https://leafletjs.com/)

SafeYatra is a Flask and Leaflet application for viewing the OpenStreetMap road network, Member 2 road-level landslide exposure, Member 1/2 susceptibility rasters, historical landslide inventory polygons, annual accident statistics, and shortest-path alternatives within Chamoli district, Uttarakhand.

It is a project decision-support demonstration. It does not provide live road conditions, closures, traffic, emergency alerts, or a probability that a particular route will experience a landslide or accident.

## Features

- Chamoli-only coordinate validation against Member 1's GADM 4.1 reference boundary.
- Local place search for the project's Chamoli settlement directory, including Joshimath/Jyotirmath, Narayanbagar, Dewal, Ghat/Nandanagar, and Tapovan/Tapoban aliases. Matching points are boundary checked. Other place searches can use the external OSM Nominatim service when it is reachable.
- Distance-shortest road routing and a graph-derived alternative where one exists. Both paths remain visible; selected paths are highlighted, map lines and route cards switch selection, route metrics/warnings follow the selection, and saved routes use the active path. Changing either endpoint or the exposure preference invalidates and recalculates once both endpoints are valid.
- Member 2's 5,948 road exposure features with the original exposure class, segment attributes, popup data, and separate layer toggle.
- Three independent susceptibility overlays: Member 1 AHP class map, Member 2 Random Forest five-class map, and Member 2 RF probability map. Each has its own legend, visibility toggle, and opacity slider.
- Member 1's 62 historical landslide inventory polygons, displayed with supplied survey attributes. These inventory records are not assigned fabricated route risk scores.
- Annual accident summaries (979 records across 2001–2022), exposure distribution, Member 2 spatial cross-validation metrics, and actual susceptibility-model feature importance.
- Uttarakhand PWD-identified Chamoli blackspot sections. Kasba Ghat's official 17.000–17.750 km chainage is shown as an explicitly approximate corridor along the app's OSM route; Sanaga Bend/Rangtoli remains unplotted because the official PWD GIS coordinate is only the placeholder 30,79. Routes near the mappable section receive a source-backed warning.
- Responsive map controls, directions, layer, analytics and risk-guide panels, plus the existing account interface.
- Persistent account data through SQLAlchemy and PostgreSQL: scrypt password hashes, saved places, server-verified route snapshots and search history. GIS and ML datasets remain static assets, separate from user data.
- Installable Progressive Web App with standalone display, SafeYatra app icons, Apple touch icon, update prompt and versioned service worker.
- Optional browser geolocation, requested only after a user tap and checked against the actual Chamoli district polygon before being used as a route start. A device fix is held in page memory only; it is not sent to search history or saved unless the user explicitly saves a favorite.
- Device-only favorites and route comparison summaries in browser local storage, with clear/remove controls. These are separate from account-synced data and remain on the device/browser profile.
- Limited offline support: app shell and previously retrieved public GIS/analytics responses may be available. Search and new routes require a network. OpenStreetMap tile URLs and authenticated user data are never cached by the service worker.

## Account data architecture

The Flask service connects over TLS to the Supabase Session Pooler using the least-privilege `safeyatra_app` role. PostgreSQL stores only account profiles and user-generated records; GIS and ML assets remain committed static files. Alembic administrator credentials are used for a one-off migration operation and removed from the Render runtime after provisioning. The public service uses only the restricted role.

```mermaid
flowchart LR
  Browser[Leaflet and account UI] -->|HTTPS JSON, session and CSRF| Flask[Flask on Render]
  Flask -->|TLS, DATABASE_URL| AppRole[safeyatra_app]
  AppRole --> PG[(Supabase PostgreSQL)]
  PG --> Users[Users]
  Users --> Places[Saved places]
  Users --> Routes[Saved routes]
  Users --> Searches[Search history]
  Flask --> GIS[Static Chamoli GIS and ML data]
```

## PWA architecture

```mermaid
flowchart LR
  Browser[SafeYatra browser app] <--> Worker[Versioned service worker]
  Worker --> Shell[App shell and local Leaflet assets]
  Worker -->|bounded same-origin public GET cache| GIS[Previously fetched small GIS and analytics data]
  Worker -. never caches .-> OSM[OpenStreetMap tile provider]
  Worker -. never caches .-> Private[Account, search, route POST and location validation]
  Browser <--> Device[(Device local storage: favorites and route summaries)]
  Browser -->|HTTPS when requested| Flask[Flask APIs on Render]
```

The service worker is served from `/sw.js` for origin-wide scope. It caches the install shell and small public same-origin datasets only; authenticated data, search, routes, location-validation requests and cross-origin map tiles remain network-only. Device-local favorites and route summaries are separate from PostgreSQL account records.

```mermaid
erDiagram
  USERS ||--o{ SAVED_PLACES : owns
  USERS ||--o{ SAVED_ROUTES : owns
  USERS ||--o{ SEARCH_HISTORY : records
  USERS {
    uuid id PK
    varchar email UK
    varchar password_hash
  }
  SAVED_PLACES {
    uuid id PK
    uuid user_id FK
    varchar name
    float latitude
    float longitude
  }
  SAVED_ROUTES {
    uuid id PK
    uuid user_id FK
    varchar route_type
    float distance_km
    jsonb route_geometry
  }
  SEARCH_HISTORY {
    uuid id PK
    uuid user_id FK
    varchar query
    jsonb selected_location
  }
```

See [`DATABASE_DOCUMENTATION.md`](DATABASE_DOCUMENTATION.md) for complete column, constraint, RLS, connection and migration details. See [`DEPLOYMENT.md`](DEPLOYMENT.md) for the one-off privileged migration procedure and the restricted runtime configuration.

## Architecture

- `app.py`: Flask pages and JSON APIs; loads and clips OSM roads to the district polygon; constructs a NetworkX graph and spatial index; searches and validates locations; calculates routes, exposure coverage and analytics; handles account/session endpoints.
- `database.py`: SQLAlchemy schema and connection/session helpers; pooled SSL PostgreSQL connections, bounded for the Render single-worker service, with controlled failure responses.
- `migrations/`: Alembic schema history; PostgreSQL Row Level Security policies and a restricted server-only `safeyatra_app` role.
- `templates/`: application and informational HTML.
- `static/js/`: Leaflet map, routing UI, analytics dashboard and PWA install/device storage behavior; `static/sw.js` is the versioned offline/update worker and `static/manifest.webmanifest` is the install manifest.
- `static/vendor/leaflet/`: locally served Leaflet 1.9.4 bundle and its BSD license, so the map code initializes when offline.
- `static/css/`: map, panel, dashboard and responsive styles.
- `static/data/`: runtime GeoJSON, CSV/JSON metrics, transparent raster PNGs and their georeferencing manifest. The production app does not need Rasterio, GDAL, or the source GeoTIFFs.
- `scripts/build_susceptibility_overlays.py`: reproducible build-time reprojection and masking of the four supplied GeoTIFFs.
- `scripts/run_final_verification.py`: integration audit of the source rasters, GIS assets, APIs, 15 routes, route-risk calculations, source CSV/metrics and (when reachable) OSRM distance comparison.
- `scripts/run_extended_route_audit.py`: audits 30 additional route pairs against actual OSM graph edges and the Chamoli boundary, including route exposure and alternatives.
- `scripts/build_blackspot_geojson.py`: recreates the approximate Kasba Ghat chainage corridor from the documented PWD interval and the local Nandprayag–Ghat OSM route.
- `tests/`: GIS/routing regressions and database-backed auth, account isolation, CSRF, route persistence and connection failure tests (`python -m unittest discover -s tests`).

## Data and GIS sources

| Data | Project source | Runtime representation |
| --- | --- | --- |
| District boundary | Member 1 `gadm41_IND_2.json`, `GID_2=IND.35.3_1` | `static/data/chamoli_boundary.geojson` (WGS84 longitude/latitude) |
| Road network | Committed OSM road extract | `static/data/roads.geojson`; clipped to the same district boundary when the app starts |
| Road susceptibility exposure | Member 2, 5,948 features | `static/data/road_landslide_exposure.geojson` |
| AHP susceptibility | Member 1 final AHP GeoTIFF and class raster | `static/data/ahp_susceptibility_classes.png` |
| RF susceptibility classes/probability | Member 2 output GeoTIFFs | `static/data/rf_susceptibility_classes.png`, `rf_susceptibility_probability.png` |
| Historical inventory | Member 1 `chamoli_historical_landslides.gpkg`, 62 polygons | `static/data/landslide_risk.geojson` (transformed from EPSG:32644 and clipped to the district) |
| Accident and model analytics | Member 2 CSV/JSON output files | Committed CSV/JSON assets in `static/data/` |

The four source TIFFs were obtained in a separate checkout of the Member 1/2 GIS repository using Git LFS. The Member 3 app repository contains the generated, deployment-ready PNG overlays, not those source TIFFs. `static/data/susceptibility_rasters.json` records each source raster's SHA-256, CRS, bounds, resolution, dimensions, NoData, web-grid transform and Leaflet bounds.

## Installation

Requirements: Python 3.10+; the package versions are resolved from `requirements.txt`. A browser needs network access for OpenStreetMap tiles. Local Chamoli settlement search and the main application do not require Nominatim.

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:DATABASE_URL = "sqlite:///safeyatra-dev.sqlite"
python -m alembic upgrade head
$env:SECRET_KEY = (python -c "import secrets; print(secrets.token_urlsafe(48))")
python app.py
```

### Linux or macOS

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
export DATABASE_URL="sqlite:///safeyatra-dev.sqlite"
python -m alembic upgrade head
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
python app.py
```

Open `http://127.0.0.1:5000/`. The built-in server is for local demonstrations only.

## Install and offline use

On Android/Chromium browsers, use the in-app **Install** button when the browser offers installation, or the browser menu's **Install app** action. On iPhone/iPad, open the HTTPS site in Safari, tap **Share**, then **Add to Home Screen**. Browser support varies; the site explains the manual path when a native install prompt is unavailable. Geolocation is opt-in: tap **Use my location as start**, grant the browser permission, and the service checks the point against the Chamoli polygon. The coordinates are sent only in that user-triggered boundary-validation request and, if the user calculates a route, the route request; they are not added to search history or account storage. The fix stays in page memory and a point outside the study area is rejected. A destination is written to browser storage only if the user explicitly saves it as a device favorite.

The worker uses a versioned shell cache and a bounded cache of public, same-origin GIS/analytics GET responses. It excludes `/api/auth/*`, search, route POSTs, geolocation validation, and all cross-origin resources such as OSM tiles. Previously retrieved public data and the application shell may be available offline; route calculation/search still require internet. Users can clear device favorites and route summaries from the Saved panel; browser storage can also be cleared using browser settings. Leaflet is bundled locally with its BSD license; base map tiles remain online-only.

## PWA and browser tests

Install development test tools from `requirements-dev.txt`, start the Flask app on port 5012, then run `python scripts/test_pwa_browser.py` for install metadata, worker registration/cache exclusions, offline fallback, device-local storage, mocked geolocation boundary behavior, and desktop/tablet/mobile viewports. The browser harness uses an explicitly mocked location; it does not read a physical device's position. Python API/data tests run with `python -m pytest tests -q`. Existing live-server audit scripts in the repository root must be run separately against a started app and are not safe for generic pytest collection. Detailed evidence and limitations are in [`PWA_TEST_REPORT.md`](PWA_TEST_REPORT.md).

## Rebuild raster overlays (optional)

The generated images and manifest are committed for runtime use. To reproduce them, hydrate the four exact LFS assets in a separate GIS repository checkout (do not commit source TIFFs to this app repository):

```bash
git lfs install
git lfs pull --include="member1_gis/13_final_outout/Safeyatra_susceptibility_ahp-final_map.tif,member1_gis/00_Project/SafeYatra_Susceptibility_Classes.tif,member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_5_classes.tif,member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_probability.tif"
git lfs checkout
git lfs ls-files
```

Then from this repository:

```bash
python -m pip install -r requirements-raster-build.txt
python scripts/build_susceptibility_overlays.py --gis-root ../Safeyatra-chamoli
```

The builder verifies that Member 1's final AHP map and class raster are pixel-identical, checks RF class/probability values, reprojects to EPSG:3857 using nearest-neighbor resampling, and sets source NoData and pixels outside the Chamoli reference polygon transparent.

## Routing and exposure methodology

- The application clips each OSM road geometry to the Member 1 GADM reference polygon and builds an undirected graph from the resulting line segments. The supplied road extract has no one-way/access-direction attributes, so the application cannot enforce such restrictions.
- The Member 2 road segments are associated with graph edges using both source OSM way ID and a spatially nearby segment midpoint. This avoids assigning a whole OSM way's maximum class to every fragment when class values vary along that way. Some graph edges do not match an exposure record and remain unknown.
- Member 2 `mean_susc` (class scale 1–5) is mapped linearly to a 0–100 index with `(mean_susc - 1) × 25`. A route's reported index is distance-weighted over matched edge distance. Coverage is the share of route distance with a matched value; unknown values are not treated as zero.
- Route 1 minimizes distance. The distinct candidate route uses edge cost `distance × [1 + 3λ × (mapped exposure index / 100)]`, where λ ranges from 0 to 1.5. A route is called a **Lower Exposure Candidate** only when it is genuinely distinct, has complete exposure coverage on both paths, and has a lower measured index. Otherwise it is labeled an alternative, or no second route is shown when the road graph has no suitable path.
- No travel time is estimated because the supplied network has no verified speeds or live traffic values. Snapping to the closest graph node can move the route endpoints; the UI reports snap distance.

### Routing memory and request handling

The route graph retains only the attributes needed for routing, and its coordinates are shared with a compact NumPy-backed `cKDTree`. The application no longer keeps a second clipped roads GeoJSON object or a cached Python object graph of the 5,948 exposure features. The road map endpoint builds its response on demand; the exposure endpoint serves the already clipped static GeoJSON directly. Risk edge weights are pure per-request functions, so a request never rewrites shared graph edges or copies the 76k-node NetworkX graph. Bidirectional Dijkstra is used for shortest and candidate searches. One route search at a time is admitted per worker; an overlapping request receives a retryable 503 response, and the browser retries a bounded number of times. Geocoding caches are capped at 128 entries each.

Local Windows working-set profile (MiB; not Render telemetry), measured with the same sampler on baseline commit `d8ff942` and the optimized code over 12 sequential route requests followed by two synchronized requests:

| Measurement | Baseline | Optimized | Change |
| --- | ---: | ---: | ---: |
| Startup RSS | 227.0 | 183.9 | −43.1 (−19.0%) |
| Peak RSS during profile | 414.1 | 215.9 | −198.2 (−47.9%) |
| Final RSS after profile | 338.9 | 193.0 | −145.9 |

The old baseline admitted both synchronized route searches (HTTP 200/200); the optimized worker returned 200/503, keeping one graph search active. These are local Windows measurements, not Render production metrics. Details: [`reports/route-memory-profile.json`](reports/route-memory-profile.json), [`reports/route-memory-baseline.json`](reports/route-memory-baseline.json), and [`ROUTING_MEMORY_REPORT.md`](ROUTING_MEMORY_REPORT.md).

### Route examples for demonstrations

The six rows below were re-run against the current road graph. The test verified both route geometries follow graph edges and that shortest and candidate routes each have 100% measured landslide-exposure coverage. The index is a mapped landslide-exposure index, not accident risk or a safety probability. Use **candidate** wording in a presentation.

| Chamoli route pair | Shortest km / index | Lower-exposure candidate km / index | Extra distance | Index reduction |
|---|---:|---:|---:|---:|
| Chamoli → Gopeshwar | 10.85 / 70.0 | 11.90 / 69.7 | 9.7% | 0.3 |
| Gopeshwar → Pokhari | 44.43 / 69.9 | 81.70 / 68.6 | 83.9% | 1.3 |
| Karnaprayag → Gairsain | 50.16 / 58.6 | 50.77 / 57.9 | 1.2% | 0.7 |
| Nandprayag → Nandanagar | 19.58 / 65.6 | 37.30 / 63.8 | 90.5% | 1.8 |
| Pokhari → Karnaprayag | 44.07 / 70.9 | 48.45 / 66.7 | 9.9% | 4.2 |
| Pokhari → Nandprayag | 29.11 / 69.4 | 59.50 / 69.0 | 104.4% | 0.4 |

For a clear comparison, **Pokhari → Karnaprayag** shows the largest index reduction (4.2 points) with about a 10% distance increase. **Karnaprayag → Gairsain** shows a small 0.7-point reduction with about a 1.2% increase. Both alternatives are mapped exposure candidates, not safer-route guarantees. The other rows make the long-detour tradeoff visible.

## Accident and Random Forest methodology

Accident statistics are annual aggregates supplied by Member 2, not road-level accident probabilities. The [official Uttarakhand PWD identified blackspots report](https://cdnbbsr.s3waas.gov.in/s31e0a84051e6a4a7381473328f43c4884/uploads/2025/05/202505081831439741.pdf) identifies two Chamoli blackspot sections from 2013–2016 accident data. Kasba Ghat has official chainage 17.000–17.750 km; its displayed line is generated by linear referencing along the app's Nandprayag–Ghat OSM route, not a surveyed PWD centerline. The [PWD live GIS record](https://pwduk.in/im/features/index?ee_office_id=8) for Sanaga Bend/Rangtoli gives chainage 4.150–4.200 km but reports 30.000000,79.000000, a non-local placeholder; it is retained in the inventory and not plotted. Neither record includes site-level crash counts. Routes within 100 m of the mapped corridor receive a proximity warning; the 100 m threshold accommodates alignment differences and is not a risk measure. No combined road-risk score is calculated: the 5,948 road rows contain landslide exposure only, annual accident aggregates have no geometry/road keys, and `accident_risk_features.csv` and `road_conditions.csv` have headers but no observations. The accident-count-by-road join is therefore unavailable. The app preserves its Member 2 landslide exposure layer and route methodology without mixing incompatible measures. The RF metrics and feature importance are read from supplied model outputs; no model training is run. The reported spatial validation is five-fold `StratifiedGroupKFold` with connected 5 km spatial grouping and polygon grouping. It uses a small historical inventory (62 polygons), and its background samples are not confirmed landslide-free; results are experimental and inventory-dependent.

## Testing

The database migration PR was merged to `main` as `c028f129dcdcf3b2e9d482d9d33320caa35169c5`. Live Supabase schema/RLS checks and public account operations passed. Following the environment cleanup deployment, login restored existing PostgreSQL records; logout/login, saving a place, calculating/saving a route, and writing search history all succeeded. Render confirmed the deployment Live and health checks returned HTTP 200. The post-cleanup name list was not re-opened, so the exact saved environment keys were not independently re-verified. The current results and limitations are in [`DATABASE_TEST_REPORT.md`](DATABASE_TEST_REPORT.md).

With a separate, hydrated GIS checkout available beside this repository:

```bash
python scripts/run_final_verification.py --gis-root ../Safeyatra-chamoli
python scripts/run_extended_route_audit.py
python -m pytest tests -q
python scripts/test_route_switching.py
python scripts/profile_route_memory.py
```

The first script audits source GeoTIFF metadata and hashes, displayed-raster pixel agreement, boundary clipping, all 5,948 segment IDs and class counts, the historical inventory, Flask APIs and 15 specified Chamoli routes. It checks that route polylines consist of real connected graph edges and independently recalculates distance-weighted route exposure and coverage. The extended audit checks 30 more pairs, including route alternatives. The unit tests cover production configuration, readiness, search validation, sessions, PostgreSQL-backed account flows (using an isolated SQLite test database locally) and risk-weighted routing. The first script needs a separate GIS checkout; the other two use committed app data. OSRM comparison runs only when the service is available. See `FINAL_TEST_REPORT.md` and `DATABASE_TEST_REPORT.md` for results.

The database/API suite is safe for local use and creates only a disposable SQLite test database:

```bash
python -m unittest discover -s tests -v
python -m alembic upgrade head
```

The SafeYatra routing/memory optimization passes **27 local unit/API tests** (including all six requested routes, immutable graph weights, concurrent-request gating and GIS API dataset counts) and Playwright route-switching tests at desktop/tablet/mobile viewports. The public deployment was also rechecked on 2026-11-30: all six requested routes returned HTTP 200, and Pokhari → Karnaprayag switched between its shortest and lower-exposure candidate by card and map line without another route request. The selected distance, exposure index, 100% coverage and warnings followed the active route; the saved route selection changed with it. Desktop and mobile browser emulation had no page errors or horizontal overflow. See [`reports/public-deployment-verification-2026-11-30.json`](reports/public-deployment-verification-2026-11-30.json) and the actual public screenshots in [`screenshots/routing/public/`](screenshots/routing/public/). These are emulated browser checks, not physical-device tests.

## HTTP API

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/healthz` | GET | Readiness check for the boundary and road graph. |
| `/api/boundary`, `/api/roads`, `/api/road-exposure` | GET | Chamoli boundary, OSM road network and Member 2 exposure segments. |
| `/api/landslide`, `/api/accidents`, `/api/combined-risk` | GET | Historical inventory; approximate official Kasba Ghat corridor plus both PWD blackspot records and their mapping limits; combined-risk availability explanation (empty until road-linked accident data exists). |
| `/api/statistics`, `/api/analytics` | GET | Annual accident aggregates and supplied RF metrics/feature importance. |
| `/api/search?q=...`, `/api/reverse-geocode?lat=...&lon=...` | GET | Boundary-checked local/external search and reverse lookup. External Nominatim results are filtered to the Chamoli polygon. |
| `/api/find-route` | POST | JSON: `source_lat`, `source_lon`, `dest_lat`, `dest_lon`, optional `lambda` from 0 to 1.5. Returns graph-based distance and candidate route geometry, exposure coverage, warnings and snap distances. Endpoints outside Chamoli return HTTP 400. |

Account endpoints are `/api/auth/signup`, `/api/auth/login`, `/api/auth/logout`, `/api/auth/me`, `/api/auth/save-place`, `/api/auth/save-route`, `/api/auth/log-search`, `/api/auth/saved-places/<id>`, `/api/auth/saved-routes/<id>` and `/api/auth/search-history`. Mutating requests require the session's `X-CSRF-Token`. Account/user records are PostgreSQL data; GIS/ML files remain in `static/data/`.

## Deployment

See [DEPLOYMENT.md](DEPLOYMENT.md) for production serving, configuration, operational checks and limitations.

The public Render deployment is live at [https://safeyatra-chamoli.onrender.com](https://safeyatra-chamoli.onrender.com) on the free Python web-service plan. The merged application revision is `00c680f`; the owner confirmed the Render start command is now one Gunicorn worker, two threads and a 90-second timeout. Public health, route, GIS/ML, accident, analytics, manifest and service-worker endpoints returned HTTP 200 after that deployment. The local profile measured a **47.9% lower peak RSS** (414.1 → 215.9 MiB); this is a local Windows measurement, not Render telemetry. Render Free's numeric memory graph and shell are unavailable, so post-deployment RSS, new OOM status and the absence of future restarts are not independently confirmed. Prior to the optimized deployment, Render reported four OOM events over its 512 MB limit. The instrumentation logs process RSS and cgroup values when available, but access to current Render application logs was unavailable for this verification. See [`ROUTING_MEMORY_REPORT.md`](ROUTING_MEMORY_REPORT.md) for the measured baseline and limitations. Free instances sleep after inactivity and may take 50 seconds or more to wake.

## Browser screenshots

Public Playwright screenshots (2026-11-30): [PWA route view](screenshots/pwa/desktop-route-and-local-saves.png), [device-saved data](screenshots/pwa/desktop-device-saved.png), [offline app shell](screenshots/pwa/desktop-offline-shell.png), [mobile layers](screenshots/pwa/mobile-layers.png), [tablet layers](screenshots/pwa/tablet-layers.png). The full public browser results are in [`screenshots/pwa/pwa-browser-report.json`](screenshots/pwa/pwa-browser-report.json). Existing desktop map/layer/analytics/route/blackspot captures are in [`screenshots/final/`](screenshots/final/); latest live viewport results are [`screenshots/final/browser-qa.json`](screenshots/final/browser-qa.json).

Latest deployed route-switching captures: [shortest route active](screenshots/routing/public/public-pokhari-shortest.png), [lower-exposure candidate active](screenshots/routing/public/public-pokhari-alternative.png), and [mobile candidate selection](screenshots/routing/public/public-mobile-alternative.png). Full live route results: [`screenshots/routing/public/public-deployment-test-report.json`](screenshots/routing/public/public-deployment-test-report.json).

Additional project materials: [architecture](PROJECT_ARCHITECTURE.md), [data sources](DATA_SOURCES.md), [known limitations](KNOWN_LIMITATIONS.md), [user guide](USER_GUIDE.md), and [final verification report](FINAL_TEST_REPORT.md).

## Limitations and safe interpretation

- GADM 4.1 is the project's administrative reference polygon, not a legal boundary survey. It differs slightly from the former OSM boundary extract.
- OSM coverage/topology and the nearest-node snap limit route availability and accuracy. The source graph is static, undirected and has no closure, access restriction, speed or live traffic updates.
- Susceptibility and exposure describe supplied mapped/modelled data, not current conditions or assured outcomes.
- Public Nominatim access can be unavailable or rate-limited; locally listed places remain searchable. OpenStreetMap tile availability also depends on the network and its usage policy.
- Offline mode does not provide OSM tiles, new searches or new route calculations. Small public datasets may be cached after retrieval; browser storage can be evicted. Android installation prompts vary by browser, and iPhone/iPad users must use Safari's **Share → Add to Home Screen**. This release was not physically installed or tested on iOS/Android hardware.
- Supabase Free projects have a 500 MB database limit and may pause after a week without activity; the Free plan does not include automatic backups. Treat accounts as demo data and export/back up PostgreSQL before migrations or important use. See [`DATABASE_DOCUMENTATION.md`](DATABASE_DOCUMENTATION.md) and Supabase's [current pricing](https://supabase.com/pricing). No account records are restored from Git history.

## Source control

Application changes belong on `codex/member3-safeyatra-complete` in the Member 3 repository. The separate Member 1/2 GIS repository is a read-only source for this work; do not push application changes there. `.env`, `users.json`, Python bytecode and local caches are excluded from Git.
