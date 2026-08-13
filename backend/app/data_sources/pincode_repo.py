"""
Loads and indexes pincode master data + precomputed static features.

Expected `pincodes.csv` columns (this is the file the user already has):
    pincode, latitude, longitude, district, state

Expected `static_features.csv` columns (produced by scripts/generate_static_features.py,
or supplied directly if you already have real geospatial layers):
    pincode, urban_density_persons_km2, elevation_m, slope_deg,
    drainage_quality_0_1, water_distance_m, nearest_river_gauge_id
"""
from __future__ import annotations

from functools import lru_cache

import pandas as pd

from app.config import get_settings


class PincodeRepo:
    def __init__(self):
        settings = get_settings()
        # Read CSV with pincode as string; latitude/longitude will be read as object first
        # because they contain "NA" strings which can't be directly cast to float
        pin_df = pd.read_csv(settings.pincodes_csv, dtype={"pincode": str}, na_values=["NA"])
        pin_df["pincode"] = pin_df["pincode"].str.zfill(6)
        
        # Convert latitude and longitude to float, treating "NA" as NaN
        pin_df["latitude"] = pd.to_numeric(pin_df["latitude"], errors="coerce")
        pin_df["longitude"] = pd.to_numeric(pin_df["longitude"], errors="coerce")

        try:
            static_df = pd.read_csv(settings.static_features_csv, dtype={"pincode": str})
            static_df["pincode"] = static_df["pincode"].str.zfill(6)
        except FileNotFoundError:
            raise FileNotFoundError(
                f"{settings.static_features_csv} not found. Run "
                "`python scripts/generate_static_features.py` first "
                "(see README for plugging in real DEM / drainage / population data)."
            )

        merged = pin_df.merge(static_df, on="pincode", how="left")
        missing = merged[merged["elevation_m"].isna()]
        if len(missing):
            # Non-fatal: fall back to national medians so the API never 500s.
            for col in [
                "urban_density_persons_km2", "elevation_m", "slope_deg",
                "drainage_quality_0_1", "water_distance_m",
            ]:
                merged[col] = merged[col].fillna(merged[col].median())

        merged = merged.set_index("pincode", drop=False)
        self._df = merged

    def get(self, pincode: str) -> dict | None:
        pincode = pincode.strip().zfill(6)
        if pincode not in self._df.index:
            return None
        row = self._df.loc[pincode]
        if isinstance(row, pd.DataFrame):  # duplicate pincodes in source data
            row = row.iloc[0]
        return row.to_dict()

    def all_pincodes(self) -> list[str]:
        return list(self._df.index)

    def all_rows(self):
        return self._df.to_dict(orient="records")

    def __len__(self):
        return len(self._df)


@lru_cache
def get_pincode_repo() -> PincodeRepo:
    return PincodeRepo()
