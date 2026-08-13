"""
Builds backend/data/static_features.csv from backend/data/pincodes.csv.

This script ships with a documented SYNTHETIC generator so the whole system
is runnable immediately. Replace `compute_*` functions below with real
geospatial lookups when you have the layers - this is the single file you
need to touch to go from demo -> production static features:

  urban_density_persons_km2 : gridded population (WorldPop / Census 2011 PCA
                               at ward/town level) sampled at the pincode centroid,
                               or aggregated within pincode boundary.
  elevation_m, slope_deg    : SRTM 30m / Bhoonidhi CartoDEM. Use rasterio +
                               `richdem` or `xdem` to derive slope from the DEM.
  drainage_quality_0_1      : derive from municipal storm-water drainage GIS
                               layers where available; else proxy from land
                               use/land cover (LULC) impervious-surface ratio
                               and stormwater infrastructure density.
  water_distance_m          : nearest-neighbour distance to OSM waterway /
                               water polygon layers (rivers, lakes, coast)
                               using geopandas + a spatial index (e.g. STRtree).
  nearest_river_gauge_id    : nearest-neighbour join against your CWC/India-WRIS
                               gauge station master list (lat/lon of each gauge).

Run:
    python scripts/generate_static_features.py
"""
from __future__ import annotations

import hashlib
import math
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import get_settings  # noqa: E402


def _seed(pincode: str) -> int:
    return int(hashlib.sha256(pincode.encode()).hexdigest(), 16)


def compute_urban_density(pincode: str, lat: float, lon: float) -> float:
    """TODO(production): sample gridded population raster at (lat, lon)."""
    s = _seed(pincode)
    # Rough heuristic for demo: metro-ish clusters (lat/lon bands with many
    # pincodes) get higher synthetic density than a purely random draw would.
    base = (s % 15000) + 300
    return round(base, 1)


def compute_elevation_slope(pincode: str, lat: float, lon: float) -> tuple[float, float]:
    """TODO(production): sample SRTM/CartoDEM raster + slope raster at (lat, lon)."""
    s = _seed(pincode)
    elevation = round(((s >> 8) % 3000) / 10.0, 1)   # 0 - 300 m synthetic
    slope = round(((s >> 16) % 150) / 10.0, 1)        # 0 - 15 deg synthetic
    return elevation, slope


def compute_drainage_quality(pincode: str) -> float:
    """TODO(production): derive from municipal drainage GIS / LULC imperviousness."""
    s = _seed(pincode)
    return round(((s >> 24) % 100) / 100.0, 2)


def compute_water_distance(pincode: str, lat: float, lon: float) -> float:
    """TODO(production): nearest-neighbour distance to OSM river/lake/coast layer."""
    s = _seed(pincode)
    return round(((s >> 32) % 8000) + 50, 1)


def compute_nearest_gauge(pincode: str, lat: float, lon: float) -> str:
    """TODO(production): nearest-neighbour join against real gauge station list."""
    return f"SYN-{pincode[:3]}"


def main():
    settings = get_settings()
    pin_df = pd.read_csv(settings.pincodes_csv, dtype={"pincode": str})
    pin_df["pincode"] = pin_df["pincode"].str.zfill(6)

    rows = []
    for _, r in pin_df.iterrows():
        # Skip rows with missing latitude or longitude
        if pd.isna(r["latitude"]) or pd.isna(r["longitude"]) or r["latitude"] == "NA" or r["longitude"] == "NA":
            continue
        
        try:
            pincode, lat, lon = r["pincode"], float(r["latitude"]), float(r["longitude"])
        except (ValueError, TypeError):
            # Skip rows where coordinates can't be converted to float
            continue
            
        elevation, slope = compute_elevation_slope(pincode, lat, lon)
        rows.append({
            "pincode": pincode,
            "urban_density_persons_km2": compute_urban_density(pincode, lat, lon),
            "elevation_m": elevation,
            "slope_deg": slope,
            "drainage_quality_0_1": compute_drainage_quality(pincode),
            "water_distance_m": compute_water_distance(pincode, lat, lon),
            "nearest_river_gauge_id": compute_nearest_gauge(pincode, lat, lon),
        })

    out_df = pd.DataFrame(rows)
    out_df.to_csv(settings.static_features_csv, index=False)
    print(f"Wrote {len(out_df)} rows to {settings.static_features_csv}")
    print("NOTE: these are SYNTHETIC placeholder values - see module docstring "
          "for how to wire in real DEM / population / drainage / OSM layers.")


if __name__ == "__main__":
    main()
