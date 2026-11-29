# SafeYatra deployment guide

## Runtime requirements

- Python 3.10 or newer and the packages in `requirements.txt`.
- `static/data/` in the build artifact (including all three susceptibility PNGs, the manifest, boundary, OSM roads, road exposure, historic inventory, blackspot corridor GeoJSON and source inventory).
- No GIS desktop software, GDAL, Rasterio or source GeoTIFFs are needed at runtime. Those are only needed to rebuild overlays.
- An HTTPS-capable production WSGI host. OpenStreetMap tile access is an external browser dependency; Nominatim search is optional and can be rate-limited.

## Production start command

On a Linux Python web service, install Gunicorn with the application packages and run:

```bash
python -m pip install -r requirements.txt gunicorn
gunicorn --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:${PORT:-8000} app:app
```

One worker is the conservative default: the app builds a 76k-node road graph and spatial index at startup and keeps them in memory. Startup takes several seconds. Additional workers each duplicate that memory. Configure the host's health check to request `/healthz` after startup.

`Procfile` provides the generic WSGI start command. `render.yaml` is a free preview blueprint pinned to `codex/member3-safeyatra-complete`, with a generated secret, HTTPS cookies and `/healthz` check. It does not create a service until the repository owner signs in to Render, authorizes the repository and deploys the blueprint. The free tier is for preview use: it sleeps when idle, has 512 MB RAM and no persistent account storage. App data remains in committed static files, but registrations/saved places in `users.json` are ephemeral. For a durable public service, choose a paid instance with sufficient RAM and a database; do not treat this blueprint as production account hosting. Never merge to `main` just to create the preview; Render can deploy this development branch directly.

## Environment variables

- `SECRET_KEY`: persistent, randomly generated secret for Flask sessions. Set in the host secret store; do not use the per-process development fallback in production.
- `COOKIE_SECURE=true`: enable when the public app is served over HTTPS. HTTP-only and `SameSite=Lax` cookies are enabled by default.
- `PORT`: service port, commonly supplied by the hosting platform.
- `FLASK_DEBUG`: leave unset or `false` in production. The built-in server is not a production server.
- `APP_ENV=production`: makes startup fail if `SECRET_KEY` is absent and enables secure cookies by default.

Never commit `.env`, account records, access tokens or private keys. `users.json` is ignored by Git and created at runtime. The current file-backed login store is suitable only for a single-instance demonstration; replace it with a managed database and add account recovery/rate-limiting controls before public multi-instance use. Previous development history contained local account hashes; do not restore old account data, and arrange password resets for any real accounts that used those records.

## GIS source and optional overlay rebuild

The app's rendered PNG overlays and manifest are included in `static/data/` to keep production free of GIS build dependencies. When rebuilding, use a separate, hydrated Member 1/2 GIS checkout:

```bash
git lfs install
git lfs pull --include="member1_gis/13_final_outout/Safeyatra_susceptibility_ahp-final_map.tif,member1_gis/00_Project/SafeYatra_Susceptibility_Classes.tif,member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_5_classes.tif,member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_probability.tif"
git lfs checkout
git lfs ls-files
```

From the app checkout, run `python -m pip install -r requirements-raster-build.txt`, then `python scripts/build_susceptibility_overlays.py --gis-root ../Safeyatra-chamoli`. The builder validates the AHP source files, checks raster values, applies the project GADM boundary/NoData mask, and reprojects to Leaflet's EPSG:3857 display grid. Do not copy source TIFFs into the Member 3 application repository.

The verified Kasba Ghat blackspot corridor is committed in `static/data/accident_risk.geojson`. To regenerate it from the app's current OSM roads, install app dependencies and run `python scripts/build_blackspot_geojson.py`. It references the official PWD chainage 17.000–17.750 km along the Nandprayag–Ghat OSM route; the line is approximate, not a surveyed PWD centerline. Sanaga Bend/Rangtoli remains unplotted because the PWD GIS coordinate is the placeholder 30,79. No GIS desktop installation or write to the team repository is required.

## Verification after deployment

1. Request `/healthz`, `/`, `/api/statistics`, `/api/analytics`, `/api/road-exposure`, `/api/landslide`, and `/api/accidents`.
2. Confirm all three raster images load from `/static/data/` and the manifest is served.
3. Toggle each raster individually; check its corresponding legend and opacity control.
4. Search and route between locations inside Chamoli. Requests outside the GADM polygon are rejected. Some pairs can return an explicit no-path error if the road graph lacks a connection.
5. Check logs for startup data counts, external tile/geocoder failures and route latency.

## Operational limitations

- The Chamoli GADM 4.1 polygon is a project reference boundary, not a legal survey.
- OSM road data is a static undirected extract and does not provide live closure, speed, access restriction or traffic information. No travel time is calculated.
- Route susceptibility coverage can be incomplete; unknown edges remain distance-only for pathfinding and are explicitly reported. A lower-exposure label requires 100% coverage for both paths.
- Historical accident statistics are annual aggregates. Kasba Ghat is an approximate linear reference, not a surveyed point or PWD centerline; Sanaga Bend/Rangtoli is retained as an unlocated record because its official coordinate is a placeholder. The blackspot layer represents identified sections, not crash-level data.
- No combined road-risk score is published because the road exposure segments contain landslide exposure only and no geocoded crashes or road-linked accident counts are available. Landslide road exposure and its route index remain available independently.
- Nominatim and public OSM tiles are third-party services. Use a provider and follow its usage policy for public traffic.
- `/api/accidents` returns one approximate blackspot corridor and both documented records. `/api/find-route` warns when a route comes within 100 m of the mapped Kasba Ghat section; this tolerance accommodates alignment uncertainty and is not a risk score.

## Hosting selection

The project is prepared for a Python WSGI host but has not been deployed. Render documents a free web service with 512 MB RAM, but labels free instances as preview/testing and notes limitations; that small instance may be tight for the in-memory 76k-node graph. Railway's current public Free allowance is 0.5 GB RAM and 0.5 GB volume, while Hobby starts at $5/month with usage-based resources. Neither plan has been load-tested with this app; use a paid 1–2 GB class instance for a public demonstration if the measured memory requires it. Do not provision paid resources without the owner's approval. See current [Render free instance limits](https://render.com/docs/free), [Render compute plans](https://render.com/docs/compute-plans), and [Railway pricing](https://railway.com/pricing).
