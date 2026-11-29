# Safe Yatra deployment

## Local or VM deployment

1. Use Python 3.10 or newer and install the listed dependencies:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. Set a persistent Flask secret before starting the service:

   ```powershell
   $env:SECRET_KEY = "replace-with-a-long-random-secret"
   flask --app app run --host 0.0.0.0 --port 8000
   ```

   For production, run `app:app` with a WSGI server such as Waitress on Windows or Gunicorn on Linux behind HTTPS. Do not use Flask's development server in production. Persist `users.json` only if the existing local account feature is required; it is file-backed and not suitable for multi-instance deployments.

3. Keep `static/data/` intact. It contains the Chamoli boundary and OSM network, Member 2's 5,948-feature `road_landslide_exposure.geojson`, accident analytics, reprojected AHP/RF raster overlays, and `susceptibility_rasters.json`. The class overlays and probability overlay are served as static PNG images; no raster GIS library is required at runtime.

4. Open `/` and check `/api/statistics`, `/api/road-exposure`, and `/api/analytics`.

## Rebuilding the raster overlays

The committed Leaflet overlays were generated from the actual LFS rasters and masked to the web app's Chamoli boundary. To reproduce them, hydrate only the source TIFFs from a GIS repository checkout (the full repository's LFS download is much larger):

```powershell
git lfs install
git lfs pull --include="member1_gis/13_final_outout/Safeyatra_susceptibility_ahp-final_map.tif,member1_gis/00_Project/SafeYatra_Susceptibility_Classes.tif,member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_5_classes.tif,member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_probability.tif"
git lfs checkout
git lfs ls-files
```

Then, from the Member 3 checkout, install optional build dependencies and render:

```powershell
pip install -r requirements-raster-build.txt
python scripts/build_susceptibility_overlays.py --gis-root ..\Safeyatra-chamoli
```

The build checks that Member 1's class raster is pixel-identical to its final AHP map, validates RF probability in [0, 1], reprojects each output to EPSG:3857 with nearest-neighbor resampling, and preserves NoData and pixels outside the Chamoli boundary as alpha transparency. It records input hashes and grid metadata in `static/data/susceptibility_rasters.json`.

Nominatim search and OpenStreetMap tiles need outbound internet access. Search results are filtered against the supplied Chamoli boundary polygon. Follow the public Nominatim usage policy and use a suitable hosted geocoder for production traffic.

## Dataset notes

All supplied GeoTIFFs use EPSG:32644, a common 3,529 × 4,438 grid at approximately 28.64 m. The Member 1 final AHP map has class values 1–5 and NoData 0; it is pixel-identical to the separately supplied AHP class file. Member 2's five-class raster has values 1–5 and NoData 0. Its probability raster has valid values from 0 to 0.99055 and NoData −9999.

Road exposure is linked to the existing OSM road graph by `osm_id`. The displayed routing index converts Member 2's `mean_susc` class range (1–5) linearly to 0–100 for the existing routing cost scale; the popup preserves the original class and the exposure label. It represents susceptibility exposure, not a calibrated probability of a future landslide. Member 2's annual accident analysis covers 2001–2022 (979 compiled records); it is shown as aggregate analytics, not as fabricated point locations. Accident point/blackspot GeoJSON files in the source web app remain empty placeholders.

## Branch and pull request

This implementation is prepared on `codex/member3-safeyatra-complete`. Push the branch to a personal fork and open a pull request targeting `manviirautela/safeyatramem3:main`. The original team repository's default branch is not changed by this local work.
