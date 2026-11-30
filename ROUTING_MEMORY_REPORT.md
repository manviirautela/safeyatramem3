# SafeYatra routing and memory verification

**Scope:** local implementation and tests only. No Render production logs or production memory metrics were inspected for this change.

## Changes

- Removed the retained district-clipped roads FeatureCollection and the cached Python object graph for the 5,948 exposure features. `/api/roads` clips the source on demand; `/api/road-exposure` streams the already-clipped static file. Exposure counts/class totals are retained as small scalars only.
- Removed the temporary per-node `node_map` and compacted the graph spatial index to a NumPy array shared with SciPy `cKDTree`.
- Reduced graph edge attributes to data needed for route generation and exposure calculations. Per-request distance/risk weights are callable functions, so graph edges are not mutated and NetworkX graphs are not copied for alternative routes.
- Changed route search to bidirectional Dijkstra. A per-worker semaphore admits one route calculation at a time; competing requests return retryable HTTP 503 with `Retry-After: 2`.
- Bounded search and reverse-geocoding caches to 128 entries apiece.
- Reworked browser route state so both calculated paths remain visible, shortest is blue, a verified lower-exposure candidate is green, unselected lines are dimmed, route cards/map lines select a path, warnings and segment details track the selected path, and saved-route data uses the active path.
- Endpoint and risk-weight changes clear old route results, abort older requests, and schedule one debounced recalculation when both endpoints are valid. A sequence guard discards stale responses. Browser errors use in-page status and retry controls.
- Reduced Gunicorn from four threads to two while retaining one worker.

## Local memory profile

The same Windows process RSS sampler ran against baseline commit `d8ff942` and the optimized working tree. Each run issued the six requested route combinations twice, then launched two synchronized Gopeshwar → Auli requests. Baseline admitted both concurrent searches; the optimized app admitted one and returned a retryable overload response for the other.

| Working set | Baseline | Optimized | Reduction |
| --- | ---: | ---: | ---: |
| Startup RSS | 227.0 MiB | 183.9 MiB | 43.1 MiB (19.0%) |
| Peak during startup, 12 routes and synchronized pair | 414.1 MiB | 215.9 MiB | 198.2 MiB (47.9%) |
| Final RSS | 338.9 MiB | 193.0 MiB | 145.9 MiB |

The graph still represents 76,125 nodes and 76,149 edges; the 5,948 road exposure features remain available. The measurements are from local Windows Python and are not estimates of Render's Linux process. The baseline allowed both parallel route requests (HTTP 200/200); the optimized gate returned HTTP 200/503. Reproduce with `python scripts/profile_route_memory.py`. Raw results are [`reports/route-memory-baseline.json`](reports/route-memory-baseline.json) and [`reports/route-memory-profile.json`](reports/route-memory-profile.json).

## Route and browser results

Local Playwright/Flask test results (desktop 1440 px, tablet 768 px, mobile 390 px; emulation, not physical devices). The six requested route pairs were exercised, including endpoint replacement, source/destination swap, route card and map-line selection, rapid superseding requests, and saving the selected route. A single corridor is reported where the real road graph yields no distinct candidate; routes are never fabricated.

| Pair | Shortest | Distinct candidate |
| --- | ---: | ---: |
| Gopeshwar → Auli Hill Station | 72.28 km | No distinct candidate returned by the graph |
| Pokhari → Karnaprayag | 44.07 km | 48.45 km, lower measured exposure candidate |
| Joshimath → Chamoli | 49.87 km | No distinct candidate returned by the graph |
| Karnaprayag → Gairsain | 50.16 km | 50.77 km |
| Chamoli → Gopeshwar | 10.85 km | 11.90 km |
| Nandprayag → Nandanagar | 19.58 km | 37.30 km |

The six shortest route geometries were checked edge-by-edge against the actual OSM graph. The browser test changed all six endpoint pairs repeatedly, selected the alternative by its card, selected shortest by clicking its map polyline, verified the saved route type followed selection, exercised a rapid request superseded by new endpoints, swapped A/B, and confirmed no horizontal overflow or JavaScript errors at all three viewport sizes. No additional route API call was needed when switching between cached choices. Playwright responsive GIS regression also verified all susceptibility layer controls, analytics, the accident blackspot layer, and Kasba Ghat route warning. The PWA regression passed manifest/service worker/install simulation, offline boundary/app shell, offline route explanation, local favorites, and mocked in/out-of-boundary geolocation. Screenshots show the actual Pokhari → Karnaprayag paths:

- [Shortest active screenshot](screenshots/routing/desktop-shortest-active.png)
- [Lower-exposure candidate active screenshot](screenshots/routing/desktop-alternative-active.png)
- [Browser report with route results](screenshots/routing/route-switching-browser-report.json)

Local tests: **27 passed, 6 subtests passed** via `python -m pytest tests -q`; extended OSM route audit **30/30 passed**; GIS/ML verification **67/67 passed**; PWA browser report **18 checks passed**; responsive map regression passed at all three widths; `node --check static/js/route.js` and Python compilation passed. The pytest database/auth cases use isolated SQLite; no production user account or database write was made. The independent OSRM comparison succeeded in this final run.

Machine-readable reports: [`reports/gis-final-verification.json`](reports/gis-final-verification.json), [`reports/extended-route-results.json`](reports/extended-route-results.json), and [`screenshots/pwa/pwa-browser-report.json`](screenshots/pwa/pwa-browser-report.json).

## Post-deployment verification — 2026-11-30

PR #4 was merged as `00c680f2ebdf3493a8eca84d68ad9f8926cff482` and Render reported that revision Live. The service owner then confirmed changing the Render start command to one Gunicorn worker, two threads and a 90-second timeout; `/healthz` returned HTTP 200. Public route/browser/API checks were subsequently run against the existing HTTPS URL.

| Public check | Result |
|---|---|
| Six requested actual Chamoli pairs | **6/6 passed**; each route POST returned HTTP 200. Gopeshwar → Auli: 72.28 km, no distinct candidate; Pokhari → Karnaprayag: 44.07 km and 48.45 km; Joshimath → Chamoli: 49.87 km, no distinct candidate; Karnaprayag → Gairsain: 50.16 km and 50.77 km; Chamoli → Gopeshwar: 10.85 km and 11.90 km; Nandprayag → Nandanagar: 19.58 km and 37.30 km. |
| Interactive route switching | **Passed** on the public site. Pokhari → Karnaprayag switched by card and map polyline. Shortest/candidate exposure indexes were 70.9/66.7, coverage 100%/100%; displayed distance, warnings and saved-route selection tracked the active geometry. Switching the cached path caused 0 additional API requests. |
| Responsive browser check | **Passed** in desktop and 390 px mobile emulation; no JavaScript errors or horizontal overflow. This was browser emulation, not a physical-device test. |
| Public GIS/ML endpoints | **Passed**: `/api/boundary`, `/api/roads` (1,203 features), `/api/road-exposure` (5,948), `/api/landslide` (62), `/api/accidents` (one mapped Kasba Ghat corridor), analytics/statistics, AHP/RF raster manifest and PNG overlays returned HTTP 200. `/healthz`, app manifest and `/sw.js` also returned HTTP 200. |
| PostgreSQL probe | A guest request returned HTTP 200; an invalid login lookup for a deliberately nonexistent `.invalid` identity returned expected HTTP 401, rather than a database error. No account was created or modified. This confirms the login lookup reached its backing database, but does not independently verify a real user's login, saved records, or persistence through this deployment. |
| Production memory/OOM | **Not verified numerically after deployment.** Render Free does not expose its memory graph or shell in the available session. Current Render application logs were not independently retrievable here, so the added RSS/cgroup samples and whether any new OOM event occurred could not be checked. The earlier four OOM events were before this deployment and crossed the 512 MB Free limit. |

Actual public screenshots and the machine-readable browser report are in [`screenshots/routing/public/`](screenshots/routing/public/). Public endpoint and safe database probe results are in [`reports/public-deployment-verification-2026-11-30.json`](reports/public-deployment-verification-2026-11-30.json). Local Windows memory figures above remain distinct from Render measurements; the 47.9% local peak reduction does not prove Render OOM restarts are permanently resolved.

## Render baseline observed before deployment

On 2026-11-30 the authenticated Render Free dashboard showed four OOM restarts that day. The latest event was at 14:02 local time, reporting memory usage over the 512 MB instance limit; the service recovered at 14:03. The application log for that instance showed the previous start command had four Gunicorn threads, then loaded a 76,125-node / 76,149-edge graph in 27.58 seconds. A district road-exposure API response was 5,373,958 bytes. Together these are evidence of a large retained routing working set and meaningful request concurrency, but the dashboard does not expose the actual peak value. Render marks application memory metrics as unavailable on Free and disables Shell on that plan.

The optimized branch adds a route-request log sample that records process RSS and Linux cgroup current/peak memory where the host exposes those files. It does not record coordinates, account data, cookies, or environment values. These are sampled measurements, not a replacement for Render's continuous graph. The sampler is deployed, but its values have not been retrieved from current Render logs. No production memory reduction is claimed until post-deployment readings and a restart-free observation period are verified.
