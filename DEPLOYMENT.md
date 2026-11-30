# SafeYatra deployment guide

## Runtime requirements

- Python 3.10 or newer and the packages in `requirements.txt`.
- `static/data/` in the build artifact (including all three susceptibility PNGs, the manifest, boundary, OSM roads, road exposure, historic inventory, blackspot corridor GeoJSON and source inventory).
- No GIS desktop software, GDAL, Rasterio or source GeoTIFFs are needed at runtime. Those are only needed to rebuild overlays.
- The PWA manifest, icons, service worker and offline page are committed static assets. They need no extra Render environment variables, paid add-ons or external cache service.
- An HTTPS-capable production WSGI host. OpenStreetMap tile access is an external browser dependency; Nominatim search is optional and can be rate-limited.

## Production start command

On a Linux Python web service, install Gunicorn with the application packages and run:

```bash
python -m pip install -r requirements.txt gunicorn
gunicorn --workers 1 --threads 2 --timeout 90 --bind 0.0.0.0:${PORT:-8000} app:app
```

Keep one worker: each worker builds its own 76,125-node, 76,149-edge road graph and spatial index at startup. Two request threads leave room for non-routing requests while the per-worker route gate admits at most one graph search at a time. A competing route receives HTTP 503 with `Retry-After: 2`; the UI retries a bounded number of times. Request-specific risk weights do not mutate or copy the graph. On the local Windows profile, startup RSS was 183.9 MiB and peak RSS was 215.9 MiB over 12 route requests plus a synchronized pair; baseline was 227.0/414.1 MiB. These measurements do not represent Render's Linux runtime. Configure the host's health check to request `/healthz` after startup.

`Procfile` provides the generic WSGI start command. The Render Blueprint in `render.yaml` tracks `main`; it provisions a free Python web service at [https://safeyatra-chamoli.onrender.com](https://safeyatra-chamoli.onrender.com), with generated `SECRET_KEY`, `APP_ENV=production`, secure HTTPS cookies and `/healthz` check. Render reported the routing update live at `00c680f` on 2026-11-30; the service owner confirmed the Render command uses one worker, two threads and a 90-second timeout. The live health, six route pairs and public GIS/ML APIs were verified after that deployment. The Free instance sleeps when idle and can take 50 seconds or more to wake. Its 512 MB RAM and lack of persistent disk make this a public demonstration deployment, not durable account hosting. GIS data is committed under `static/data/`. Account records, saved places/routes and search history are stored in Supabase PostgreSQL when `DATABASE_URL` is configured. Supabase Free projects can pause after inactivity and do not include automatic backups; Render Free services also sleep. No paid hosting service is selected.

### Production memory observations

The local Windows RSS profile improved from 414.1 MiB peak to 215.9 MiB (47.9% lower); it is not a production measurement. Before this release, the Render dashboard reported four OOM restarts over the Free instance's 512 MB limit. The application writes a credential-free `route_memory` log sample containing process RSS and Linux cgroup current/peak values after route requests when those host files are available. The Render Free metrics graph and shell are not available in this setup, and current application memory samples/new OOM events were not independently retrieved after the owner changed the start command. Do not infer that Render remains below the memory limit from the local profile. Full evidence and limits: [`ROUTING_MEMORY_REPORT.md`](ROUTING_MEMORY_REPORT.md) and [`reports/public-deployment-verification-2026-11-30.json`](reports/public-deployment-verification-2026-11-30.json).

## Environment variables

- `SECRET_KEY`: persistent, randomly generated secret for Flask sessions. Set in the host secret store; do not use the per-process development fallback in production.
- `COOKIE_SECURE=true`: enable when the public app is served over HTTPS. HTTP-only and `SameSite=Lax` cookies are enabled by default.
- `PORT`: service port, commonly supplied by the hosting platform.
- `DATABASE_URL`: Supabase session-pooler URL for the restricted `safeyatra_app` role (IPv4-compatible), with `sslmode=require`.
- `MIGRATION_DATABASE_URL`: temporary Supabase session-pooler URL for the database owner. Set only for a one-off migration process, then remove from Render.
- `APP_DB_PASSWORD`: temporary unique random password (24+ characters) used by migration `20261129_0002` to provision the restricted runtime role. Remove from Render after provisioning.
- `FLASK_DEBUG`: leave unset or `false` in production. The built-in server is not a production server.
- `APP_ENV=production`: makes startup fail if `SECRET_KEY` is absent and enables secure cookies by default.

Never commit `.env`, database URLs, account records, access tokens or private keys. The application does not create or fall back to `users.json`. If `DATABASE_URL` is absent or Supabase is unreachable, account endpoints return a clear 503 response while map, routing and analytics remain available. The public runtime does not need an administrator database credential. The optional legacy importer only works with a trusted file explicitly supplied by an operator; no such file was present in this checkout, so no old accounts were imported.

### One-off database migration

Before a schema-changing release, expose `MIGRATION_DATABASE_URL` and, when provisioning/rotating the app role, `APP_DB_PASSWORD` only to the migration process. Run `python scripts/safe_migrate.py`, verify the Alembic revision and PostgreSQL objects, then remove both temporary variables from the Render service before relying on it. The runner skips migrations when the admin URL is absent and never falls back to the restricted `DATABASE_URL`. Deploy application code after migration; confirm the log reports the existing migration revision and the public auth APIs succeed.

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

## PWA publication and smoke checks

The existing Render service remains configured for `main` and HTTPS. Merging a validated change into `main` triggers the existing service deployment; the PWA requires no new secret or environment variable and no paid resource. The manifest, app icons, worker endpoint `/sw.js`, and offline fallback are part of the same Flask build. Leaflet's JS/CSS are locally served so the cached app can initialize without a CDN. OpenStreetMap tiles intentionally remain network-only.

After Render reports the deployment healthy, verify `https://safeyatra-chamoli.onrender.com/`, `/static/manifest.webmanifest`, `/sw.js`, `/static/icons/icon-192.png`, `/static/icons/icon-512.png`, and `/healthz`. Install prompts are browser-owned and appear only in supported browsers; for iPhone/iPad Safari use **Share → Add to Home Screen**. The worker update check may prompt once before activating new app assets. Test with DevTools Application → Manifest/Service Workers and enable Offline to confirm the shell/public-data behavior; new route/search requests require internet. Do not use a bulk tile downloader or include OSM tiles in the service-worker cache. The local PWA browser and API tests are documented in `PWA_TEST_REPORT.md`.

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

The application is deployed at [https://safeyatra-chamoli.onrender.com](https://safeyatra-chamoli.onrender.com) using Render's free Python web service. Public route/API/browser checks are recorded in `FINAL_TEST_REPORT.md`. Runtime account storage requires `DATABASE_URL`; `MIGRATION_DATABASE_URL` and `APP_DB_PASSWORD` are only for one-off administrative migrations and must not be kept in the production runtime. Verify `/healthz`, account endpoints and the migration revision after deployment. Supabase Free can pause after inactivity and has no automatic backups. Keep an independent backup before relying on saved account data. No paid plan is used.
