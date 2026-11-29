# Safe Yatra deployment

See [README.md](README.md) for the full feature list, architecture, local installation, GIS/routing methodology, data sources and limitations.

## Production service

Use Python 3.10+ and install the runtime packages plus Gunicorn:

```bash
python -m pip install -r requirements.txt gunicorn
gunicorn --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:${PORT:-8000} app:app
```

Configure a persistent, randomly generated `SECRET_KEY` in the deployment platform. Set `COOKIE_SECURE=true` when served over HTTPS. The Flask development server is for local use only. Include the complete `static/data/` directory in the deployment artifact. Keep the service on one worker unless the host has sufficient memory for multiple copies of the 78k-node road graph and spatial index.

The file-backed `users.json` account store is only suitable for a single-instance demo. It is ignored by Git and created at runtime; for public multi-instance deployment use a managed database. Do not copy user data from prior Git history into a production deployment.

The web map depends on outbound access to its tile service and Nominatim. Respect Nominatim's usage policy; use a hosted geocoding service appropriate for production-scale traffic. No GeoTIFF/GDAL/Rasterio dependency is required at runtime.

## Rebuild raster overlays (optional)

The committed app already contains the generated PNG overlays and `static/data/susceptibility_rasters.json`. To regenerate them, first retrieve only the required source TIFFs from a separate GIS repository checkout:

```bash
git lfs install
git lfs pull --include="member1_gis/13_final_outout/Safeyatra_susceptibility_ahp-final_map.tif,member1_gis/00_Project/SafeYatra_Susceptibility_Classes.tif,member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_5_classes.tif,member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_probability.tif"
git lfs checkout
git lfs ls-files
```

From the Member 3 app checkout, install optional build packages and pass the GIS checkout path:

```bash
python -m pip install -r requirements-raster-build.txt
python scripts/build_susceptibility_overlays.py --gis-root ../Safeyatra-chamoli
```

The build verifies the supplied AHP class raster against the final AHP map, validates Random Forest probability range, reprojects to EPSG:3857, and applies NoData and district-boundary alpha transparency. This is a build-time operation only. Never commit the large source GeoTIFFs to the Member 3 app repository.

## Operations check

After deploy, verify `/`, `/api/statistics`, `/api/road-exposure`, and `/api/analytics`. Confirm the three raster overlays load in the Layers panel and test route requests within the supplied district polygon. Routes can be unavailable where the committed OSM graph has no connected path. A missing exposure match is reported as unknown; it must not be interpreted as zero risk.
