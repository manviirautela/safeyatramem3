# SafeYatra final verification report

**Date:** 2026-11-29<br>
**Branch under audit:** `codex/member3-safeyatra-complete`<br>
**Audited starting revision:** `d622ca96affce928cc3c526908ed0ad0add53c50`<br>
**Application scope:** Member 3 Flask/Leaflet repo only. The Member 1/2 GIS repo was read-only.

## Summary

- **Prior full audit:** 67 automated checks and 45 Chamoli route combinations passed at the earlier audited revision.
- **Latest blackspot follow-up:** 12/12 focused unit tests and 30/30 extended actual route combinations passed. The official Kasba Ghat chainage corridor, route warnings, statistics, and data limitation APIs were retested; see the dated follow-up below. This supersedes the earlier section that described both blackspots as unlocated and the combined-risk API as HTTP 404.
- **Current endpoint status:** `/api/accidents` returns HTTP 200 with one approximate mapped PWD corridor and both official inventory records; `/api/combined-risk` returns HTTP 200 with `status=unavailable` and the specific missing road-linked accident inputs.
- **Public deployment:** live on Render Free at [https://safeyatra-chamoli.onrender.com](https://safeyatra-chamoli.onrender.com). After the environment cleanup deployment, public login restored PostgreSQL account data; logout/login, place, route, and search writes succeeded. Render reported the service live and `/healthz` returned 200. Exact saved environment variable names were not re-read after the update.
- **Final browser follow-up (2026-11-29):** Playwright 1.65.2 with Chrome verified 1440×1000 desktop, 768×1024 tablet and 390×844 mobile. No horizontal overflow or JavaScript exceptions; all three raster switches, road exposure, analytics, methodology, a real route comparison and the Kasba Ghat warning were exercised. Actual feature screenshots and machine-readable browser results are under `screenshots/final/`.
- **Final branch status:** PR #2 merged into `main` as `c028f129dcdcf3b2e9d482d9d33320caa35169c5`; the previously opened PR reported mergeable with no conflicting paths. Render continues using the existing main-branch deployment and public URL.
- **Deployment status:** The existing Render Free service and Supabase Free project are in use. The service keeps the same URL and runs the PostgreSQL-backed application. Render accepted the legacy variable cleanup and successfully deployed; account functionality was checked after that deployment. The exact saved variable list remains unconfirmed because a browser safety guard interrupted the final dashboard revisit.

## Test environment

| Item | Value |
| --- | --- |
| Python / OS | 3.11.3 / Windows 11 host |
| Runtime libraries | NumPy 1.26.4; Rasterio 1.4.4; NetworkX 3.6.1; Shapely 2.2.0 |
| Clean-environment install | Fresh Python virtual environment; all `requirements.txt` packages installed; `pip check` clean; app imported and `/api/statistics` returned HTTP 200 with 1,203 roads / 62 polygons |
| Road graph at startup | 76,125 nodes; 76,149 edges; graph initialization took about 5.4 s in the current env (8.9 s in the clean venv) |
| GIS source checkout | Four required GeoTIFFs present as hydrated Git LFS binaries (`*` in `git lfs ls-files`); metadata/value checks used Rasterio |
| Team-repository status | No tracked or untracked modifications made in the Member 1/2 checkout |

## Feature status

| Feature | Status | Evidence |
| --- | --- | --- |
| Chamoli boundary and geography | **PASS** | Valid WGS84 MultiPolygon from Member 1 GADM 4.1 (GID_2 IND.35.3_1); bounds 79.0165–80.0638°E, 29.9322–31.0803°N; all 5,948 road exposure features intersect it; routes are validated/clipped to it. |
| AHP susceptibility overlay | **PASS** | EPSG:32644; 3529x4438; res=(28.643032672145083, 28.644164894096413); NoData=0.0; aligned displayed source value=4, RGBA=(227, 116, 0, 205); 7,804,745 transparent pixels; pixel-for-pixel source warp matches |
| RF five-class overlay | **PASS** | EPSG:32644; 3529x4438; res=(28.643032685267094, 28.644164877685995); NoData=0.0; aligned displayed source value=3, RGBA=(249, 171, 0, 205); 7,793,417 transparent pixels; pixel-for-pixel source warp matches |
| RF probability overlay | **PASS** | EPSG:32644; 3529x4438; res=(28.643032685267094, 28.644164877685995); NoData=-9999.0; aligned displayed source value=0.027250053361058235, RGBA=(33, 140, 71, 205); 7,793,417 transparent pixels; pixel-for-pixel source warp matches |
| Three independent raster toggles, legends, opacity | **PASS** | Browser: each raster was enabled separately, disabled, and visually inspected; all three opacity sliders changed the displayed percentage and raster layer. Manifest/image APIs returned HTTP 200. |
| Member 2 road exposure | **PASS** | 5,948 unique segment IDs and expected source class counts (below); 0 source segments outside the reference polygon; 75,097 of 76,149 graph edges have a segment association, 1,052 remain unknown. |
| Historical landslide inventory | **PASS** | 62 actual Member 1 historical polygons transformed from EPSG:32644 to WGS84 and clipped to the reference boundary. The properties contain inventory attributes only; no route score was fabricated. |
| Chamoli place search | **PASS** | 17 requested names/aliases returned local boundary-checked results, including Joshimath/Jyotirmath and Ghat/Nandanagar. Outside-district coordinates return no result; empty query returns HTTP 200 and an empty list. |
| External Nominatim geocoding | **FIXED AND RETESTED** | The identifiable app User-Agent request returned HTTP 200 during the latest check; earlier 403 is not reproducible and its exact cause cannot be recovered without the original response. |
| Fifteen requested route combinations | **PASS** | All 15 produced connected OSM graph paths; each returned polyline was checked edge-by-edge against the graph and every route vertex was inside the district polygon. Distances, indices and coverage are listed below. |
| Independent route comparison | **PASS** | Gopeshwar-Joshimath: app 60.72 km, OSRM 60.71 km, Δ 0.01%; Gopeshwar-Karnaprayag: app 41.52 km, OSRM 41.49 km, Δ 0.07%; Joshimath-Badrinath: app 43.45 km, OSRM 43.43 km, Δ 0.04% |
| Route exposure / unknown handling | **PASS** | A route with 99.4% mapped coverage reports its unmatched distance as unknown; the UI warns rather than scoring unknown edges as zero. A separate λ sweep confirmed edge risk costs change monotonically; see methodology notes. |
| Accident and ML analytics | **PASS** | Member 2 annual CSV and summary matched byte-for-row; 979 records over 2001–2022; average 44.5, median 42.5. RF metrics JSON and 10 feature-importance rows match supplied model outputs. |
| Desktop/browser UI smoke test | **PASS** | Existing browser smoke test at 619×531 exercised search, route results, raster toggles/opacity, road exposure and analytics. This follow-up saved the actual homepage at 1280×670. |
| Wide browser window | **PASS** | Real Chrome preview captured at 1280×670; exact 1920×1080 screenshot was not available. |
| Tablet/mobile viewport emulation | **PASS (final follow-up)** | Playwright ran at 768×1024 and 390×844; both had document/body scroll widths equal to viewport width. Desktop 1440×1000 also passed. |
| Screenshot files in report/repository | **PARTIAL** | The prior session visually inspected map/layers/routes/analytics inline. This follow-up saved a real 1280×670 homepage screenshot; per-layer, route and mobile screenshot files remain unavailable. |
| Clean dependency installation / app smoke | **PASS** | Fresh virtual environment installed `requirements.txt`; `pip check` reported no broken requirements; Flask app built the graph and `/api/statistics` returned HTTP 200. |
| Current secret/cache hygiene | **FIXED AND RETESTED** | Working tree contains no `.env`, `users.json`, credentials or Python cache files; `.gitignore` excludes them. Historical account hashes were present in old Git history before prior cleanup; history was not rewritten to preserve commits. Reset any real account passwords that reused those records. |
| Production hosting deployment | **NOT TESTED** | `Procfile`, Render free-preview blueprint, production secret guard and `/healthz` are prepared; no public host, domain, database or live service was provisioned. |

## GIS and raster verification

| Layer | Source CRS / dimensions | Resolution | NoData | Result |
| --- | --- | --- | --- | --- |
| Member 1 AHP classes | EPSG:32644; 3,529 × 4,438 | 28.6430 × 28.6442 m | 0 | Pixel-identical to Member 1 `SafeYatra_Susceptibility_Classes.tif`; observed classes limited to 1–5; output PNG exactly matches the independently reproduced nearest-neighbor web warp and class palette. |
| Member 2 RF classes | EPSG:32644; 3,529 × 4,438 | 28.6430 × 28.6442 m | 0 | Values limited to 1–5; output PNG pixel-for-pixel matches the projected source/palette. |
| Member 2 RF probability | EPSG:32644; 3,529 × 4,438 | 28.6430 × 28.6442 m | −9999 | Valid values range 0–0.9905493; output PNG pixel-for-pixel matches the projected source/palette. |

All PNGs are rendered in EPSG:3857 with alpha 0 for the district exterior and source NoData, alpha 205 for valid pixels. Leaflet bounds are taken from the reprojected transform in `static/data/susceptibility_rasters.json`; visual layer toggles were aligned with the OSM base map. **Boundary caveat:** the displayed polygon is Member 1's GADM 4.1 project reference boundary, not a legal boundary survey. It is similar to but not identical with the prior OSM relation boundary.

## Road exposure verification

| Source exposure class | Source / served count |
| --- | ---: |
| Very Low | 1,036 |
| Low | 803 |
| Moderate | 734 |
| High | 1,088 |
| Very High | 2,191 |
| Unclassified | 96 |
| **Total** | **5,948** |

All 5,948 `seg_id` values are unique. There are 496 OSM way IDs whose segments carry differing classes; the app matches by OSM way ID **and spatially nearby fragment midpoint** instead of spreading one way-wide maximum across all fragments. 75,097 graph edges received exposure-segment IDs; 1,052 are unknown. Road exposure features keep their original class and source attributes in their popups.

## Route results

Exposure index is the distance-weighted mean of matched road `mean_susc` mapped to 0–100. Coverage is the portion of the route with known exposure. The alternative field reports distance/index/coverage; “No separate candidate” means the graph did not yield a distinct path that met the current separation rules.

| From → To | Status | Shortest km | Index / 100 | Coverage | Alternative km / index / coverage | Snap A / B (m) | API ms |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| Gopeshwar → Joshimath | PASS | 60.72 | 52.6 | 100.0% | No separate candidate | 1 / 21 | 1267.0 |
| Gopeshwar → Karnaprayag | PASS | 41.52 | 65.2 | 100.0% | 45.87 km / 67.7 / 100.0% | 1 / 4 | 982.1 |
| Joshimath → Badrinath | PASS | 43.45 | 51.0 | 100.0% | No separate candidate | 21 / 32 | 1072.8 |
| Karnaprayag → Nandprayag | PASS | 20.07 | 63.0 | 100.0% | No separate candidate | 4 / 5 | 937.7 |
| Pipalkoti → Joshimath | PASS | 34.34 | 44.8 | 100.0% | No separate candidate | 14 / 21 | 999.0 |
| Gopeshwar → Pokhari | PASS | 44.43 | 69.9 | 100.0% | 47.66 km / 70.0 / 100.0% | 1 / 569 | 1142.4 |
| Karnaprayag → Gairsain | PASS | 50.16 | 58.6 | 100.0% | No separate candidate | 4 / 31 | 1437.3 |
| Tharali → Dewal | PASS | 50.77 | 64.2 | 100.0% | No separate candidate | 728 / 323 | 982.2 |
| Narayanbagar → Tharali | PASS | 52.48 | 65.6 | 100.0% | No separate candidate | 249 / 728 | 1188.1 |
| Joshimath → Tapovan | PASS | 14.77 | 45.9 | 100.0% | No separate candidate | 21 / 284 | 745.8 |
| Govindghat → Badrinath | PASS | 23.59 | 57.6 | 100.0% | No separate candidate | 6 / 32 | 926.8 |
| Chamoli → Pipalkoti | PASS | 15.53 | 57.6 | 100.0% | No separate candidate | 2 / 14 | 920.0 |
| Nandprayag → Nandanagar | PASS | 19.58 | 65.6 | 100.0% | No separate candidate | 5 / 132 | 1064.9 |
| Gopeshwar → Badrinath | PASS | 104.06 | 52.0 | 100.0% | No separate candidate | 1 / 32 | 1561.6 |
| Karnaprayag → Dewal | PASS | 81.7 | 63.6 | 100.0% | No separate candidate | 4 / 323 | 1570.8 |

No travel-time estimate is provided: the supplied OSM features lack verified speed/access-direction data and no traffic feed is integrated. A separate route test returned HTTP 404 for Mana–Badrinath because no connected path exists in the committed graph. OSRM distances for Gopeshwar–Joshimath, Gopeshwar–Karnaprayag and Joshimath–Badrinath differed by less than 0.1% in this run. This is a distance comparison only; the external route is not used by the app.

### Risk-weight check

For Gopeshwar–Karnaprayag, λ=0, 0.5 and 1.5 retained the 41.52 km distance-shortest route. The alternative changed from 45.87 km at λ=0 to 46.89 km at λ=0.5 and 1.5. A measured edge's risk cost changed from 44.44 to 91.51 to 185.66 as λ rose. A simulated unknown edge reduced coverage to 99.4%, was excluded from the index, and caused the missing-coverage warning.

## Accident and model results

- Supplied summary: 979 recorded annual accidents, 2001–2022 (22 years); annual mean 44.5 and median 42.5. Year-by-year app CSV exactly matched Member 2's source CSV.
- Supplied spatial RF metrics: ROC-AUC 0.828385, balanced accuracy 0.723994, precision 0.733945, recall 0.689655, F1 0.711111. App JSON exactly matched source.
- Ten susceptibility-model feature-importance rows exactly matched Member 2's source CSV and appeared in the analytics dashboard.
- Member 2 supplies two named/chainaged blackspot candidates. The API returns both without counts; one has an approximate line feature derived from official Kasba Ghat chainage and emits a 100 m route-proximity warning. Sanaga Bend/Rangtoli is not mapped because the official PWD GIS coordinate is a non-local placeholder. Annual aggregates are not road-specific risk probabilities.
- Model validation caveat from source: only 62 historical polygons; background samples are not confirmed landslide-free; results are experimental and inventory-dependent. No retraining was performed.

## API and performance measurements

Measured from the Flask test client on this workstation. The initial graph construction is separate from endpoint timings; road exposure clipping/serialization occurs on first request and is cached in-process.

| Endpoint | HTTP | Server time (ms) | Response bytes |
| --- | ---: | ---: | ---: |
| `/` | 200 | 12.2 | 30,739 |
| `/api/boundary` | 200 | 1.6 | 7,856 |
| `/api/roads` | 200 | 93.1 | 2,117,831 |
| `/api/road-exposure` | 200 | 1322.2 | 5,373,958 |
| `/api/statistics` | 200 | 491.1 | 580 |
| `/api/analytics` | 200 | 219.4 | 4,653 |
| `/api/landslide` | 200 | 19.7 | 279,431 |
| `/api/accidents` | 200 | 1.0 | 867 |
| `/api/combined-risk` | 200 | — | Current endpoint returns status=unavailable with an explanatory payload; the older 404 timing above is superseded by the later follow-up below. |
| `/static/data/susceptibility_rasters.json` | 200 | 128.8 | 3,985 |

Route API timing across the 15 connected pairs: mean 1119.9 ms, median 1064.9 ms, min 745.8 ms, max 1570.8 ms. First `/api/road-exposure` response is about 5.37 MB and took about 1.32 s because it clips 5,948 features; application memory usage and whole-page browser load time were **NOT TESTED** with a production-like single worker.

## Bugs fixed and verified

1. Rebuilt the raster PNG overlays against the Member 1 GADM polygon now used by the app, then checked every output pixel against a fresh source reproject/mask/palette operation.
2. Corrected AHP transform comparison to tolerate the source files' sub-millimetre floating-point transform difference; source pixel arrays are exactly equal.
3. Fixed statistics road-length calculation to process clipped `MultiLineString` as well as `LineString` road shapes.
4. Replaced stale boundary/exposure documentation and displayed the real historical inventory attributes instead of fabricated susceptibility/trigger text.
5. Made core Chamoli names/aliases available from a boundary-checked local directory when external Nominatim access is unavailable; added cited source links for Narayanbagar, Dewal, Ghat/Nandanagar and Tapovan/Tapoban.
6. Corrected the UI route-cost formula and added explicit unknown-exposure route warning regression coverage.
7. Included supplied Random Forest feature-importance values in the dashboard.

## Remaining limitations / blocked checks

- Exact viewport automation at 1920×1080, 1366×768, 1280×720, 768×1024, 390×844 and 360×800 remains blocked by the browser integration; a real 1280×670 homepage screenshot is included below. The earlier UI smoke test was conducted at the available 619×531 viewport.
- The earlier Nominatim HTTP 403 was not reproducible (latest request HTTP 200); its original response was not retained, so the cause remains unknown. Offline search is limited to the 18 committed project place entries; neither repository supplied a broader OSM settlement-point extract.
- The road graph is static and undirected; no traffic, speed, closures or access restrictions. Some road snapping can be several hundred metres for Tharali, Pokhari, Narayanbagar and Dewal reference coordinates; returned snap distances are disclosed by the app.
- No accident geocoordinates, composite-risk input layer, public hosting credentials/domain or managed account database were supplied. Their absence is not substituted with invented data.

## Follow-up audit and changes

This section supplements the earlier 67-check baseline above.

| Check | Status | Result |
|---|---|---|
| Baseline integration suite | **PASS** | Re-run after changes: 67 passed, 0 failed, 0 blocked. |
| Additional actual Chamoli route combinations | **PASS** | 30/30 connected routes; every vertex stayed inside the district and each consecutive geometry pair matched a real OSM graph edge. |
| Lower-exposure route discovery | **PASS** | 15/30 pairs returned alternatives; six were fully mapped, distinct routes with lower measured exposure. See the table below. They are called candidates, never safe routes. |
| Risk-weighting regression | **PASS** | Synthetic graph: distance cost selects a 10 km high-exposure path; λ=0.5 selects a 12 km lower-exposure bypass. Unknown exposure retains distance-only cost. |
| Blackspot API and layer | **PASS (latest follow-up)** | Both PWD inventory records are preserved; one approximate Kasba Ghat line is mapped and warns routes within the 100 m alignment tolerance. Sanaga Bend/Rangtoli remains unmapped because its only GIS coordinate is placeholder 30,79. Counts remain unknown. |
| Security and production configuration tests | **PASS** | Eight `unittest` checks passed, covering `/healthz`, null-coordinate blackspots, search/reverse-geocode input validation, out-of-district search, scrypt hashes, login cookie/session refresh, production secret enforcement and risk-aware routing. `pip check`, Python compilation and JavaScript syntax validation also passed. |
| Dependency check | **PASS** | Gunicorn included in requirements; installation succeeded and `pip check` reported no broken requirements. |
| Nominatim external request | **PASS (one check)** | HTTP 200 with the app-identifying User-Agent. The reported previous 403 is no longer reproducible; exact historical reason is unknown. |
| Full offline OSM place directory | **DATA UNAVAILABLE** | No settlement layer was present in either repo. The app retains 18 committed project place records and live provider search; additional names/coordinates were not bulk-invented. |
| Actual screenshots | **PASS (final follow-up)** | Captured desktop layer/exposure, analytics, methodology, route comparison, official blackspot and Kasba warning pages, plus tablet/mobile layer views. See `screenshots/final/`. |
| Exact responsive viewport matrix | **PARTIAL (final follow-up)** | Verified desktop 1440×1000, tablet 768×1024 and mobile 390×844. Other exact sizes (1920×1080, 1366×768, 1280×720 and 360×800) are not covered. |
| Public deployment | **NOT TESTED** | No hosting account/service was provisioned. Render blueprint is a preview configuration; free service sleeps and account JSON storage is ephemeral. |

### Risk route candidate changes

The risk-weighted candidate is now evaluated for any shortest route with measured exposure (previously only if the shortest index exceeded 40). If its optimum is the shortest route or shares too much distance, the algorithm penalizes shortest-route edges and finds the best remaining path with the same risk-weighted cost. Candidate separation permits up to 85% shared distance (previously 60%). A lower-exposure label still requires lower measured exposure and 100% coverage on both routes. In 30 more route pairs, 15 had valid alternatives and six met the lower-exposure candidate criteria:

| Route | Shortest km / index | Candidate km / index | Coverage |
|---|---:|---:|---:|
| Chamoli → Gopeshwar | 10.85 / 70.0 | 11.90 / 69.7 | 100% |
| Gopeshwar → Pokhari | 44.43 / 69.9 | 81.70 / 68.6 | 100% |
| Karnaprayag → Gairsain | 50.16 / 58.6 | 50.77 / 57.9 | 100% |
| Nandprayag → Nandanagar | 19.58 / 65.6 | 37.30 / 63.8 | 100% |
| Pokhari → Karnaprayag | 44.07 / 70.9 | 48.45 / 66.7 | 100% |
| Pokhari → Nandprayag | 29.11 / 69.4 | 59.50 / 69.0 | 100% |

The route audit independently checked graph-edge geometry, distances and exposure/coverage for shortest and alternative paths. The longer Pokhari/Gopeshwar detours show the distance tradeoff; no route is called safe.

### Actual preview screenshot

![Actual local SafeYatra browser screenshot, 1280 × 670](screenshots/homepage-desktop.jpg)

## Final Playwright browser evidence (2026-11-29)

The latest changes were exercised with real Chrome at exact Playwright viewport sizes. All three susceptibility controls were switched on and off and their opacity controls changed; the road exposure control, analytics dashboard, risk methodology, actual blackspot popup and real Pokhari→Karnaprayag route comparison were checked. The Nandprayag→Ghat route visibly reported the Kasba Ghat corridor warning. No browser JavaScript errors or horizontal overflow were observed. Machine-readable result: `screenshots/final/browser-qa.json`.

Screenshots: [desktop layers](screenshots/final/desktop-layers.png), [layers and road exposure](screenshots/final/desktop-layers-and-exposure.png), [analytics](screenshots/final/desktop-analytics.png), [risk methodology](screenshots/final/desktop-risk-methodology.png), [route comparison](screenshots/final/desktop-route-comparison.png), [blackspot layer](screenshots/final/desktop-accident-blackspots.png), [Kasba Ghat popup](screenshots/final/desktop-kasba-blackspot-popup.png), [Kasba Ghat warning](screenshots/final/desktop-kasba-route-warning.png), [tablet](screenshots/final/tablet-layers.png), and [mobile](screenshots/final/mobile-layers.png).

These checks run locally and do not establish public hosting or third-party service uptime. The free-host deployment still requires the owner to sign in, authorize the repository and create the service.

## Blackspot and combined-risk follow-up — 2026-11-29

The prior report's blackspot and composite-layer statuses were replaced after reviewing Member 1/2 sources and official Uttarakhand PWD records. The Member 2 blackspot inventory names Kasba Ghat and Sanaga Bend/Rangtoli but contains no usable coordinates or crash counts. The official [PWD blackspots report](https://cdnbbsr.s3waas.gov.in/s31e0a84051e6a4a7381473328f43c4884/uploads/2025/05/202505081831439741.pdf) specifies Kasba Ghat chainage 17.000–17.750 km on Nandprayag–Ghat Motor Road and Sanaga Bend chainage 4.150–4.200 km. The current [PWD GIS record](https://pwduk.in/im/features/index?ee_office_id=8) identifies the latter under Chamoli Harmani Rangtoli Lasi Motor Road, ID 1877, but reports 30.000000,79.000000, which is a placeholder rather than a site coordinate. Neither source supplies site-level crash counts.

| Verification | Result |
|---|---|
| `/api/accidents` | HTTP 200; one mappable official section plus both inventory records. The response marks the geometry approximate and records the second site's unusable coordinate; neither record has an accident count or score. |
| Kasba Ghat GeoJSON geometry | `LineString`, 750.00 m after projection to EPSG:32644; bounds 79.44151–79.44666°E, 30.26042–30.26300°N; fully inside the project Chamoli boundary. Geometry is generated from the official chainage along the app's Nandprayag→Ghat OSM route after its 255 m NH7 connector, not a surveyed PWD centerline. |
| Route warnings | A real Nandprayag→Ghat route receives the Kasba Ghat warning. Both shortest and alternative route geometries are compared in UTM 44N; the 100 m tolerance is disclosed as alignment tolerance, not a risk threshold. Other routes remain unaffected unless they approach the mapped corridor. |
| Statistics | API distinguishes `accident_points: 0` from `official_blackspot_sections_mapped: 1`; the line is not counted as a crash point. |
| `/api/combined-risk` | HTTP 200, `status=unavailable`, empty FeatureCollection and specific reason. The 5,948 road features represent landslide exposure only; annual accident aggregates have no road/location keys, and the Member 2 `accident_risk_features.csv` and `road_conditions.csv` contain headers but no rows. There is no scientifically supportable road-level accident join, weight set, or combined score. The landslide exposure layer and routing scores remain in place. |
| Browser preview | Local app loaded on port 5001. Accident and combined-risk descriptions replaced the generic unavailable text; the accident overlay toggled on, the blackspot legend appeared, the popup showed the official source and chainage with no fabricated count, and browser console reported 0 errors/warnings. |
| Software checks | 12/12 focused unit tests passed; `scripts/run_extended_route_audit.py` passed all 30 real Chamoli route pairs; Python compilation, JavaScript syntax check, `pip check`, and `git diff --check` passed. |
| Team repository | Read-only during this follow-up; `git status` remained clean. |

Runtime now requires `pyproj>=3.6` for metre-based route-to-corridor proximity checks. The app dependency install and `pip check` completed successfully. The reproducible corridor generator is `scripts/build_blackspot_geojson.py` and consumes committed road geometry; it does not edit the team GIS repository or retrain the model.

## Public deployment verification (2026-11-29)

- **Live URL:** [https://safeyatra-chamoli.onrender.com](https://safeyatra-chamoli.onrender.com), Render Free Python web service, tracking `main`. PR #1 was merged as `8691fbb`; the Render main-branch configuration is in `7e8cd83`. Render confirmed the latest `main` deployment Live on 2026-11-29.
- **Secure configuration:** Render shows `APP_ENV`, `COOKIE_SECURE` and `SECRET_KEY`; secret values remain masked. `SECRET_KEY` is generated from `render.yaml`. The service health check `/healthz` is live. No credential or generated secret is in the repository.
- **Public HTTP/API check:** `/`, `/healthz`, `/api/boundary`, `/api/roads`, `/api/road-exposure`, `/api/landslide`, `/api/accidents`, `/api/statistics` and `/api/analytics` returned HTTP 200. Three PNG susceptibility rasters returned HTTP 200. Payload counts: one boundary, 1,203 road features, 5,948 exposure segments, 62 historical inventory polygons, and one mapped Kasba Ghat corridor. The exposure classes included 96 unclassified segments; these are preserved as unknown, not scored as zero.
- **Live route check:** 10 Chamoli place pairs were requested from the public search/routing APIs and all returned successful routes. Each shortest route reported 100% exposure coverage. Only true graph alternatives were offered; some pairs had no alternate path, and some alternatives were not lower exposure. Pokhari → Karnaprayag reproduced the documented 44.07 km / 70.9 shortest index versus 48.45 km / 66.7 lower-exposure candidate index.
- **Interactive browser check:** public Playwright checks passed at desktop 1440×1000, tablet 768×1024 and mobile 390×844. All AHP, RF class and RF probability controls/opacity sliders were exercised. Road exposure and analytics rendered; the Kasba Ghat popup and route warning were verified. No page errors or horizontal overflow occurred. Screenshots and machine-readable results are attached under `outputs/deployed-screenshots/`; route outcomes are in `outputs/deployed-route-audit.json` in the task delivery folder.
- **Data honesty:** `/api/combined-risk` explains that road features have landslide exposure only, while accident data has annual aggregates and named blackspots but no road-linked counts or geocoded crashes. The combined score remains unavailable; the independent landslide exposure layer works. Sanaga Bend/Rangtoli remains documented and unmapped because its official GIS coordinate is a placeholder.
- **Hosting limitation:** Render Free sleeps after inactivity; its dashboard warns a cold request can be delayed by 50 seconds or more. The app is live after wake-up. File-backed demo accounts are ephemeral and are not suitable for durable public use. No paid service was selected.


## PostgreSQL integration update (2026-11-29)

PostgreSQL persistence has been implemented on branch `codex/supabase-postgresql` for account profiles, saved places, server-verified saved routes and search history. Alembic revisions provide schema, RLS policies and a least-privilege runtime role. Local SQLite migration/auth tests pass (19/19 total project tests), and Playwright passed desktop/tablet/mobile (1440×1000, 768×1024, 390×844) with the GIS layers, route comparison, analytics and Kasba Ghat warning exercised. Evidence: [`DATABASE_TEST_REPORT.md`](DATABASE_TEST_REPORT.md) and [`screenshots/final/`](screenshots/final/).

PostgreSQL and Render verification is documented in `DATABASE_TEST_REPORT.md`. The live Supabase schema and restricted app role passed inspection, account records persisted through login and a full application redeployment, and public GIS/ML/routing and browser regressions passed. This report is chronological; the 2026-11-29 database integration section supersedes earlier pending-hosting language above. A later environment-cleanup deployment remains pending its final Live/login check.

## Final deployment and route-switching verification — 2026-11-30

PR #4 merged to `main` as `00c680f2ebdf3493a8eca84d68ad9f8926cff482`. Render reported that revision Live at the existing Free service; the service owner confirmed updating the start command to one Gunicorn worker, two threads and a 90-second timeout. The public URL remains unchanged. A fresh public `/healthz` request returned HTTP 200.

### Public routes and browser checks

Playwright ran against the public HTTPS application. All six requested pairs returned HTTP 200:

| Pair | Shortest | Distinct candidate |
|---|---:|---:|
| Gopeshwar → Auli Hill Station | 72.28 km | No distinct candidate |
| Pokhari → Karnaprayag | 44.07 km | 48.45 km |
| Joshimath → Chamoli | 49.87 km | No distinct candidate |
| Karnaprayag → Gairsain | 50.16 km | 50.77 km |
| Chamoli → Gopeshwar | 10.85 km | 11.90 km |
| Nandprayag → Nandanagar | 19.58 km | 37.30 km |

On the public Pokhari → Karnaprayag route, the shortest and lower-exposure candidate were selectable by route card and map line. Distances, selected exposure indexes (70.9 and 66.7), 100% exposure coverage, warnings and saved-route selection followed the active route. Selecting the cached candidate generated zero additional route requests. Desktop 1440 px and mobile 390 px emulation had no page errors or horizontal overflow. These are emulated browser checks, not physical-device tests.

All tested public GIS/ML endpoints returned HTTP 200: boundary, roads (1,203 features), road exposure (5,948), historical landslide inventory (62 polygons), accident layer (one approximate Kasba Ghat corridor), combined-risk explanation, statistics, analytics, susceptibility manifest, AHP classes, RF classes/probability, app manifest, service worker and health. Combined risk remains unavailable as a score because road-linked accident counts and geocoded crash data are not supplied; the landslide exposure layer remains available.

Actual public screenshots and machine-readable results are in `screenshots/routing/public/` and `reports/public-deployment-verification-2026-11-30.json`.

### PostgreSQL probe and account boundary

A guest check returned HTTP 200. A login lookup using a deliberately nonexistent `.invalid` identity returned the standard HTTP 401 invalid-credentials response, not a database error. It created, changed or deleted no account. This confirms the login lookup could query its backing database but does not independently verify a real user's authentication, saved account data, or persistence after this deployment. The prior live account round-trip and persistence checks remain described in `DATABASE_TEST_REPORT.md`. No user credentials were available or used for this final read-only probe.

### Memory results and remaining production limitation

The 47.9% peak reduction (414.1 → 215.9 MiB) is from the same local Windows RSS profile before and after optimization; it is not Render telemetry. The earlier Render dashboard recorded four OOM events over the Free service's 512 MB limit before the optimized application deployment. Render Free's memory graph and shell were unavailable in the current verification session. The current app-log memory samples and whether any new OOM event occurred after the owner changed the start command could not be independently checked. This report does not claim production memory is below target or that OOM restarts are permanently resolved.
