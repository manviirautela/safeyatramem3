"""Build transparent EPSG:3857 PNG overlays from the team's LFS GeoTIFFs.

Run after hydrating the four source TIFFs in Safeyatra-chamoli. Runtime hosting
uses only the generated PNGs and manifest; Rasterio is a build-time dependency.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.features import rasterize
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform, transform_geom

SOURCES = {
    "ahp_susceptibility_classes.png": (
        "member1_gis/13_final_outout/Safeyatra_susceptibility_ahp-final_map.tif", "classes"),
    "rf_susceptibility_classes.png": (
        "member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_5_classes.tif", "classes"),
    "rf_susceptibility_probability.png": (
        "member2_accidents/output/landslide_random_forest/chamoli_landslide_susceptibility_probability.tif", "probability"),
}
CLASS_COLORS = np.array([[27, 135, 63], [87, 187, 138], [249, 171, 0],
                         [227, 116, 0], [179, 20, 18]], dtype=np.uint8)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gis-root", type=Path, required=True,
                        help="Hydrated Safeyatra-chamoli checkout")
    parser.add_argument("--web-root", type=Path,
                        default=Path(__file__).resolve().parents[1],
                        help="Member 3 Flask checkout")
    args = parser.parse_args()
    data_dir = args.web_root / "static" / "data"
    boundary_fc = json.loads((data_dir / "chamoli_boundary.geojson").read_text(encoding="utf-8"))
    boundary_3857 = [transform_geom("EPSG:4326", "EPSG:3857", feature["geometry"])
                     for feature in boundary_fc.get("features", []) if feature.get("geometry")]
    if not boundary_3857:
        raise RuntimeError("Chamoli boundary GeoJSON contains no polygon geometry")

    manifest: dict[str, dict] = {}
    for output_name, (source_rel, kind) in SOURCES.items():
        source_path = args.gis_root / source_rel
        if not source_path.is_file():
            raise FileNotFoundError(f"Expected hydrated GeoTIFF is missing: {source_path}")
        with rasterio.open(source_path) as src:
            if src.crs is None or src.count != 1:
                raise ValueError(f"Expected a single-band georeferenced raster: {source_path}")
            dst_transform, width, height = calculate_default_transform(
                src.crs, "EPSG:3857", src.width, src.height, *src.bounds)
            fill = np.nan if kind == "probability" else 0
            dtype = np.float32 if kind == "probability" else np.uint8
            values = np.full((height, width), fill, dtype=dtype)
            reproject(source=rasterio.band(src, 1), destination=values,
                      src_transform=src.transform, src_crs=src.crs, src_nodata=src.nodata,
                      dst_transform=dst_transform, dst_crs="EPSG:3857", dst_nodata=fill,
                      resampling=Resampling.nearest)
            inside = rasterize([(geom, 1) for geom in boundary_3857],
                               out_shape=(height, width), transform=dst_transform,
                               fill=0, dtype="uint8", all_touched=False).astype(bool)
            valid = inside & np.isfinite(values)
            if src.nodata is not None and kind == "classes":
                valid &= values != src.nodata

            if kind == "classes":
                observed = set(np.unique(values[valid]).astype(int).tolist())
                if not observed.issubset({1, 2, 3, 4, 5}):
                    raise ValueError(f"Unexpected susceptibility class values: {sorted(observed)}")
                rgba = np.zeros((height, width, 4), dtype=np.uint8)
                counts = Counter()
                for class_code in range(1, 6):
                    selected = valid & (values == class_code)
                    rgba[selected, :3] = CLASS_COLORS[class_code - 1]
                    rgba[selected, 3] = 205
                    counts[class_code] = int(selected.sum())
                value_summary: dict = {str(k): v for k, v in counts.items() if v}
            else:
                if valid.any() and (float(np.nanmin(values[valid])) < 0 or float(np.nanmax(values[valid])) > 1):
                    raise ValueError("Probability raster contains values outside [0, 1]")
                stops = np.array([0, .25, .5, .75, 1.0])
                palette = CLASS_COLORS.astype(float)
                rgb = np.stack([np.interp(np.nan_to_num(values), stops, palette[:, i])
                                for i in range(3)], axis=-1).astype(np.uint8)
                rgba = np.dstack((rgb, np.where(valid, 205, 0).astype(np.uint8)))
                rgba[~valid] = 0
                value_summary = {"min": float(np.nanmin(values[valid])),
                                 "max": float(np.nanmax(values[valid]))}

            Image.fromarray(rgba, "RGBA").save(data_dir / output_name,
                                                 optimize=True, compress_level=9)
            xs = [dst_transform.c, dst_transform.c + width * dst_transform.a]
            ys = [dst_transform.f, dst_transform.f + height * dst_transform.e]
            lons, lats = transform("EPSG:3857", "EPSG:4326",
                                   [xs[0], xs[1], xs[1], xs[0]],
                                   [ys[0], ys[0], ys[1], ys[1]])
            manifest[output_name] = {
                "source": source_rel, "source_sha256": file_sha256(source_path),
                "source_crs": str(src.crs),
                "source_bounds": [src.bounds.left, src.bounds.bottom, src.bounds.right, src.bounds.top],
                "source_resolution_m": list(src.res), "source_width": src.width,
                "source_height": src.height, "source_nodata": src.nodata,
                "source_dtype": src.dtypes[0], "web_crs": "EPSG:3857",
                "web_transform": list(dst_transform)[:6], "web_width": width,
                "web_height": height,
                "leaflet_bounds": {"south": min(lats), "west": min(lons),
                                   "north": max(lats), "east": max(lons)},
                "kind": kind, "valid_value_counts_or_range": value_summary,
                "transparent_mask": "Chamoli boundary polygon + source NoData",
            }
        print(f"Wrote {data_dir / output_name}")

    # Member 1's class file must match the final AHP map used above.
    ahp_map = args.gis_root / SOURCES["ahp_susceptibility_classes.png"][0]
    ahp_classes = args.gis_root / "member1_gis/00_Project/SafeYatra_Susceptibility_Classes.tif"
    with rasterio.open(ahp_map) as final, rasterio.open(ahp_classes) as classes:
        grid_delta = max(abs(float(a) - float(b)) for a, b in zip(final.transform, classes.transform))
        if final.crs != classes.crs or grid_delta > 0.001 or not np.array_equal(final.read(1), classes.read(1)):
            raise ValueError("Member 1 final AHP map and class raster do not match")
    manifest["member1_class_raster_validation"] = {
        "source": "member1_gis/00_Project/SafeYatra_Susceptibility_Classes.tif",
        "source_sha256": file_sha256(ahp_classes),
        "pixel_identical_to_final_ahp_map": True,
    }
    (data_dir / "susceptibility_rasters.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote {data_dir / 'susceptibility_rasters.json'}")


if __name__ == "__main__":
    main()
