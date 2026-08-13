from __future__ import annotations

import httpx

from app.config import get_weights
from app.data_sources import river_gauge_client, soil_moisture_client, weather_client
from app.data_sources.pincode_repo import get_pincode_repo
from app.schemas import PincodeScore
from app.scoring.engine import RawFeatures, compute_score, now_iso


class PincodeNotFound(Exception):
    pass


async def score_pincode(pincode: str, client: httpx.AsyncClient | None = None) -> PincodeScore:
    repo = get_pincode_repo()
    row = repo.get(pincode)
    if row is None:
        raise PincodeNotFound(pincode)

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient()
    try:
        weather_val, weather_src, weather_stale = await weather_client.fetch_severity(
            row["latitude"], row["longitude"], client
        )
        river_level, river_normal, river_danger, river_src, river_stale = await river_gauge_client.fetch_level(
            row.get("nearest_river_gauge_id"), client
        )
        soil_val, soil_src, soil_stale = await soil_moisture_client.fetch_soil_moisture(
            row["latitude"], row["longitude"], client
        )
    finally:
        if owns_client:
            await client.aclose()

    features: RawFeatures = {
        "river_level_m": river_level,
        "river_normal_m": river_normal,
        "river_danger_m": river_danger,
        "river_source": river_src,
        "river_stale": river_stale,
        "weather_severity_index": weather_val,
        "weather_source": weather_src,
        "weather_stale": weather_stale,
        "soil_moisture_fraction": soil_val,
        "soil_source": soil_src,
        "soil_stale": soil_stale,
        "urban_density_persons_km2": row["urban_density_persons_km2"],
        "elevation_m": row["elevation_m"],
        "slope_deg": row["slope_deg"],
        "drainage_quality_0_1": row["drainage_quality_0_1"],
        "water_distance_m": row["water_distance_m"],
    }

    weights_cfg = get_weights()
    total, dynamic_sub, static_sub, breakdown, label, color = compute_score(features, weights_cfg)

    return PincodeScore(
        pincode=row["pincode"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        district=row.get("district"),
        state=row.get("state"),
        composite_score=total,
        risk_label=label,
        risk_color=color,
        dynamic_subscore=dynamic_sub,
        static_subscore=static_sub,
        breakdown=breakdown,
        computed_at=now_iso(),
    )
