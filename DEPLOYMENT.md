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

3. Keep `static/data/` intact. It contains the Chamoli boundary and OSM network, Member 2's 5,948-feature `road_landslide_exposure.geojson`, accident trend CSV, and map preview/validation outputs. The web server must be able to serve the roughly 10 MB road assets.

4. Open `/` and check `/api/statistics`, `/api/road-exposure`, and `/api/analytics`.

## GIS source limitations

The supplied Member 1 repository includes `SafeYatra_Susceptibility_Map.png` and a QGIS project referencing AHP GeoTIFF files that are absent from the repository. Member 2's RF output similarly supplies a PNG preview but no georeferenced raster. The app displays those source images in Analytics and identifies them as previews; it does not position them as Leaflet raster overlays. To publish accurate interactive AHP/RF layers, add the original GeoTIFFs (with CRS and transform intact), convert them to web tiles or a COG, and configure a tile endpoint. Do not georeference from the screenshots alone.

Nominatim search and OpenStreetMap tiles need outbound internet access. Search results are filtered against the supplied Chamoli boundary polygon. Follow the public Nominatim usage policy and use a suitable hosted geocoder for production traffic.

## Dataset notes

Road exposure is linked to the existing OSM road graph by `osm_id`. The displayed routing index converts Member 2's `mean_susc` class range (1–5) linearly to 0–100 for the existing routing cost scale; the popup preserves the original class and the exposure label. It represents susceptibility exposure, not a calibrated probability of a future landslide. Member 2's annual accident analysis covers 2001–2022 (979 compiled records); it is shown as aggregate analytics, not as fabricated point locations. Accident point/blackspot GeoJSON files in the source web app remain empty placeholders.

## Branch and pull request

This implementation is prepared on `codex/member3-safeyatra-complete`. Push the branch to a personal fork and open a pull request targeting `manviirautela/safeyatramem3:main`. The original team repository's default branch is not changed by this local work.
