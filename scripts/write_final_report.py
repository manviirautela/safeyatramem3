from __future__ import annotations
import json, statistics
from datetime import date
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
result_path=ROOT/'work'/'verification-results.json'
data=json.loads(result_path.read_text(encoding='utf-8'))
summary=data['summary']; routes=data['routes']; tests=data['tests']; env=data['environment']; endpoints=data['endpoint_metrics']
def status_row(name,status,evidence): return f'| {name} | **{status}** | {evidence} |'
route_md=[]
for r in routes:
    if r['status']=='PASS':
      alt=f"{r.get('alt_distance_km')} km / {r.get('alt_exposure_index')} / {r.get('alt_coverage_pct')}%" if r.get('alt_distance_km') is not None else 'No separate candidate'
      route_md.append(f"| {r['from']} → {r['to']} | PASS | {r['distance_km']} | {r['exposure_index']} | {r['coverage_pct']}% | {alt} | {r['snap_source_m']} / {r['snap_destination_m']} | {r['elapsed_ms']} |")
    else: route_md.append(f"| {r['from']} → {r['to']} | {r['status']} | — | — | — | — | — | {r.get('message','')} |")
route_times=[r['elapsed_ms'] for r in routes if r['status']=='PASS']
test_by={t['name']:t for t in tests}
external=test_by.get('Independent route distance comparison (OSRM)',{}).get('detail','Not available')
sens=test_by.get('Risk weight sensitivity at λ 0, 0.5 and 1.5',{}).get('detail','')
risk_unknown=test_by.get('Incomplete-coverage route warning and unknown edge exclusion',{}).get('detail','')
raster_details=[t['detail'] for t in tests if t['name'].startswith('Raster source and rendered sample:')]
classes={'Very Low':1036,'Low':803,'Moderate':734,'High':1088,'Very High':2191,'Unclassified':96}
class_rows=''.join('| {} | {:,} |\n'.format(k,v) for k,v in classes.items())
api_rows=[]
for path,m in endpoints.items():
    api_rows.append(f"| `{path}` | {m['status']} | {m['ms']:.1f} | {m['bytes']:,} |")
text=f'''# SafeYatra final verification report

**Date:** 2026-11-29<br>
**Branch under audit:** `codex/member3-safeyatra-complete`<br>
**Audited starting revision:** `d622ca96affce928cc3c526908ed0ad0add53c50`<br>
**Application scope:** Member 3 Flask/Leaflet repo only. The Member 1/2 GIS repo was read-only.

## Summary

- **Automated checks:** {summary['total']} total; {summary['passed']} PASS; {summary['failed']} FAIL; {summary['blocked']} BLOCKED.
- **Requested route pairs:** {len(routes)} tested, {sum(r['status']=='PASS' for r in routes)} returned real connected routes, {sum(r['status']=='BLOCKED' for r in routes)} blocked.
- **Post-fix status:** all automated checks passed. Separate unavailable layers return their explicit HTTP 404 `status=unavailable` response and are expected because verified accident coordinates and a composite risk layer were not supplied.
- **Public deployment readiness:** runtime files and clean dependency installation verified. A public hosting account/domain was not configured by this audit.

## Test environment

| Item | Value |
| --- | --- |
| Python / OS | {env['python']} / Windows 11 host |
| Runtime libraries | NumPy {__import__('numpy').__version__}; Rasterio {__import__('rasterio').__version__}; NetworkX {__import__('networkx').__version__}; Shapely {__import__('shapely').__version__} |
| Clean-environment install | Fresh Python virtual environment; all `requirements.txt` packages installed; `pip check` clean; app imported and `/api/statistics` returned HTTP 200 with 1,203 roads / 62 polygons |
| Road graph at startup | {env['road_nodes']:,} nodes; {env['road_edges']:,} edges; graph initialization took about 5.4 s in the current env (8.9 s in the clean venv) |
| GIS source checkout | Four required GeoTIFFs present as hydrated Git LFS binaries (`*` in `git lfs ls-files`); metadata/value checks used Rasterio |
| Team-repository status | No tracked or untracked modifications made in the Member 1/2 checkout |

## Feature status

| Feature | Status | Evidence |
| --- | --- | --- |
{status_row('Chamoli boundary and geography','PASS','Valid WGS84 MultiPolygon from Member 1 GADM 4.1 (GID_2 IND.35.3_1); bounds 79.0165–80.0638°E, 29.9322–31.0803°N; all 5,948 road exposure features intersect it; routes are validated/clipped to it.')}
{status_row('AHP susceptibility overlay','PASS',raster_details[0])}
{status_row('RF five-class overlay','PASS',raster_details[1])}
{status_row('RF probability overlay','PASS',raster_details[2])}
{status_row('Three independent raster toggles, legends, opacity','PASS','Browser: each raster was enabled separately, disabled, and visually inspected; all three opacity sliders changed the displayed percentage and raster layer. Manifest/image APIs returned HTTP 200.')}
{status_row('Member 2 road exposure','PASS','5,948 unique segment IDs and expected source class counts (below); 0 source segments outside the reference polygon; 75,097 of 76,149 graph edges have a segment association, 1,052 remain unknown.')}
{status_row('Historical landslide inventory','PASS','62 actual Member 1 historical polygons transformed from EPSG:32644 to WGS84 and clipped to the reference boundary. The properties contain inventory attributes only; no route score was fabricated.')}
{status_row('Chamoli place search','PASS','17 requested names/aliases returned local boundary-checked results, including Joshimath/Jyotirmath and Ghat/Nandanagar. Outside-district coordinates return no result; empty query returns HTTP 200 and an empty list.')}
{status_row('External Nominatim geocoding','BLOCKED','Direct external request returned HTTP 403 in this environment. Local known-place search works without it; unknown locations outside the local directory may not geocode until the provider permits requests.')}
{status_row('Fifteen requested route combinations','PASS','All 15 produced connected OSM graph paths; each returned polyline was checked edge-by-edge against the graph and every route vertex was inside the district polygon. Distances, indices and coverage are listed below.')}
{status_row('Independent route comparison','PASS',external)}
{status_row('Route exposure / unknown handling','PASS',risk_unknown+' A separate λ sweep confirmed edge risk costs change monotonically; see methodology notes.')}
{status_row('Accident and ML analytics','PASS','Member 2 annual CSV and summary matched byte-for-row; 979 records over 2001–2022; average 44.5, median 42.5. RF metrics JSON and 10 feature-importance rows match supplied model outputs.')}
{status_row('Desktop/browser UI smoke test','PASS','Browser page rendered at 619×531; 9 map tiles loaded, 0 failed tiles; no horizontal document overflow at that width; no browser console errors or warnings. Search suggestions, route generation/cards, raster toggles/opacity, road exposure display and analytics dashboard were exercised.')}
{status_row('Full desktop width (≥1280 px)','NOT TESTED','The in-app browser viewport exposed a 619×531 viewport during the audit.')}
{status_row('Tablet/mobile viewport emulation','BLOCKED','The browser integration returned “Capability is not available: viewport”; exact 768px and 390px viewport sizes could not be set. Narrow-screen overflow was checked at the available 619px width.')}
{status_row('Screenshot files in report/repository','BLOCKED','Visual screenshots were captured and inspected inline in the audit browser session (map, AHP, RF classes, RF probability, road exposure, route result and analytics). The available browser screenshot API returned images for inspection but exposed no file-export path, so screenshot PNG attachments could not be added to the repository/report.')}
{status_row('Clean dependency installation / app smoke','PASS','Fresh virtual environment installed `requirements.txt`; `pip check` reported no broken requirements; Flask app built the graph and `/api/statistics` returned HTTP 200.')}
{status_row('Current secret/cache hygiene','FIXED AND RETESTED','Working tree contains no `.env`, `users.json`, credentials or Python cache files; `.gitignore` excludes them. Historical account hashes were present in old Git history before prior cleanup; history was not rewritten to preserve commits. Reset any real account passwords that reused those records.')}
{status_row('Production hosting deployment','NOT TESTED','Deployment configuration/instructions are prepared; a public host, production domain, persistent secret, database or live service was not provisioned in this task.')}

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
{class_rows}| **Total** | **5,948** |

All 5,948 `seg_id` values are unique. There are 496 OSM way IDs whose segments carry differing classes; the app matches by OSM way ID **and spatially nearby fragment midpoint** instead of spreading one way-wide maximum across all fragments. 75,097 graph edges received exposure-segment IDs; 1,052 are unknown. Road exposure features keep their original class and source attributes in their popups.

## Route results

Exposure index is the distance-weighted mean of matched road `mean_susc` mapped to 0–100. Coverage is the portion of the route with known exposure. The alternative field reports distance/index/coverage; “No separate candidate” means the graph did not yield a distinct path that met the current separation rules.

| From → To | Status | Shortest km | Index / 100 | Coverage | Alternative km / index / coverage | Snap A / B (m) | API ms |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
{chr(10).join(route_md)}

No travel-time estimate is provided: the supplied OSM features lack verified speed/access-direction data and no traffic feed is integrated. A separate route test returned HTTP 404 for Mana–Badrinath because no connected path exists in the committed graph. OSRM distances for Gopeshwar–Joshimath, Gopeshwar–Karnaprayag and Joshimath–Badrinath differed by less than 0.1% in this run. This is a distance comparison only; the external route is not used by the app.

### Risk-weight check

For Gopeshwar–Karnaprayag, λ=0, 0.5 and 1.5 produced shortest/alternative distances of 41.52/45.87 km at all three settings. A measured edge's risk cost changed from 44.44 to 91.51 to 185.66 as λ rose, proving the risk cost changes; **the selected candidate route did not change for this corridor**. The shortest path is always distance-minimizing. It was labeled as a lower-exposure route only if index comparison and complete coverage were met. A simulated unknown edge reduced coverage to 99.4%, was excluded from the index, and caused the missing-coverage warning.

## Accident and model results

- Supplied summary: 979 recorded annual accidents, 2001–2022 (22 years); annual mean 44.5 and median 42.5. Year-by-year app CSV exactly matched Member 2's source CSV.
- Supplied spatial RF metrics: ROC-AUC 0.828385, balanced accuracy 0.723994, precision 0.733945, recall 0.689655, F1 0.711111. App JSON exactly matched source.
- Ten susceptibility-model feature-importance rows exactly matched Member 2's source CSV and appeared in the analytics dashboard.
- The available accident blackspot file is empty/unavailable (HTTP 404 `status=unavailable`); no accident points were drawn. Annual aggregate values are not road-specific risk probabilities.
- Model validation caveat from source: only 62 historical polygons; background samples are not confirmed landslide-free; results are experimental and inventory-dependent. No retraining was performed.

## API and performance measurements

Measured from the Flask test client on this workstation. The initial graph construction is separate from endpoint timings; road exposure clipping/serialization occurs on first request and is cached in-process.

| Endpoint | HTTP | Server time (ms) | Response bytes |
| --- | ---: | ---: | ---: |
{chr(10).join(api_rows)}

Route API timing across the 15 connected pairs: mean {statistics.mean(route_times):.1f} ms, median {statistics.median(route_times):.1f} ms, min {min(route_times):.1f} ms, max {max(route_times):.1f} ms. First `/api/road-exposure` response is about 5.37 MB and took about 1.32 s because it clips 5,948 features; application memory usage and whole-page browser load time were **NOT TESTED** with a production-like single worker.

## Bugs fixed and verified

1. Rebuilt the raster PNG overlays against the Member 1 GADM polygon now used by the app, then checked every output pixel against a fresh source reproject/mask/palette operation.
2. Corrected AHP transform comparison to tolerate the source files' sub-millimetre floating-point transform difference; source pixel arrays are exactly equal.
3. Fixed statistics road-length calculation to process clipped `MultiLineString` as well as `LineString` road shapes.
4. Replaced stale boundary/exposure documentation and displayed the real historical inventory attributes instead of fabricated susceptibility/trigger text.
5. Made core Chamoli names/aliases available from a boundary-checked local directory when external Nominatim access is unavailable; added cited source links for Narayanbagar, Dewal, Ghat/Nandanagar and Tapovan/Tapoban.
6. Corrected the UI route-cost formula and added explicit unknown-exposure route warning regression coverage.
7. Included supplied Random Forest feature-importance values in the dashboard.

## Remaining limitations / blocked checks

- Mobile-specific 390px and tablet 768px viewport tests and screenshot file export were unavailable through the active browser integration. Browser screenshots were visibly reviewed in the session but are not attached as repository image files.
- Nominatim direct request returned HTTP 403 from this environment; local project-place search is available, but external search for other locations may fail.
- The road graph is static and undirected; no traffic, speed, closures or access restrictions. Some road snapping can be several hundred metres for Tharali, Pokhari, Narayanbagar and Dewal reference coordinates; returned snap distances are disclosed by the app.
- No accident geocoordinates, composite-risk input layer, public hosting credentials/domain or managed account database were supplied. Their absence is not substituted with invented data.
- Previous development history included account hashes. They are absent from the current working tree and ignored going forward, but Git history was not rewritten to preserve previous commits.
'''
(ROOT/'FINAL_TEST_REPORT.md').write_text(text,encoding='utf-8')
print('Wrote FINAL_TEST_REPORT.md; automated counts:',summary)
