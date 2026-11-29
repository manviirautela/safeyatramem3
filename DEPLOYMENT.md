# SafeYatra deployment guide

## Runtime requirements

- Python 3.10 or newer and the packages in `requirements.txt`.
- `static/data/` in the build artifact (including all three susceptibility PNGs, the manifest, boundary, OSM roads, road exposure and historic inventory).
- No GIS desktop software, GDAL, Rasterio or source GeoTIFFs are needed at runtime. Those are only needed to rebuild overlays.
- An HTTPS-capable production WSGI host. OpenStreetMap tile access is an external browser dependency; Nominatim search is optional and can be rate-limited.

## Production start command

On a Linux Python web service, install Gunicorn with the application packages and run:

```bash
python -m pip install -r requirements.txt gunicorn
gunicorn --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:${PORT:-8000} app:app
```

One worker is the conservative default: the app builds a 76k-node road graph and spatial index at startup and keeps them in memory. Startup takes several seconds. Additional workers each duplicate that memory. Configure the host's health check to request `/` or `/api/statistics` after startup.

## Environment variables

- `SECRET_KEY`: persistent, randomly generated secret for Flask sessions. Set in the host secret store; do not use the per-process development fallback in production.
- `COOKIE_SECURE=true`: enable when the public app is served over HTTPS. HTTP-only and `SameSite=Lax` cookies are enabled by default.
- `PORT`: service port, commonly supplied by the hosting platform.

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

## Verification after deployment

1. Request `/`, `/api/statistics`, `/api/analytics`, `/api/road-exposure`, and `/api/landslide`.
2. Confirm all three raster images load from `/static/data/` and the manifest is served.
3. Toggle each raster individually; check its corresponding legend and opacity control.
4. Search and route between locations inside Chamoli. Requests outside the GADM polygon are rejected. Some pairs can return an explicit no-path error if the road graph lacks a connection.
5. Check logs for startup data counts, external tile/geocoder failures and route latency.

## Operational limitations

- The Chamoli GADM 4.1 polygon is a project reference boundary, not a legal survey.
- OSM road data is a static undirected extract and does not provide live closure, speed, access restriction or traffic information. No travel time is calculated.
- Route susceptibility coverage can be incomplete; unknown edges remain distance-only for pathfinding and are explicitly reported. A lower-exposure label requires 100% coverage for both paths.
- Historical accident statistics are annual aggregates; no blackspot points are shown without verified coordinates. Susceptibility is not a real-time forecast or a safety guarantee.
- Nominatim and public OSM tiles are third-party services. Use a provider and follow its usage policy for public traffic.
