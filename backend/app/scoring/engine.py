"""
Rule-based flood severity engine.

This is intentionally NOT a trained/statistical forecasting model. It is a
transparent, weighted rule system: every raw feature -> a [0,1] normalized
sub-score via a hand-specified rule (see normalize.py) -> combined with
expert-assigned weights (see weights.yaml) -> a 0-100 composite score.

Because it's rule-based, every number in the output is explainable:
`ScoreBreakdown` shows exactly how much each feature contributed.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import TypedDict

from app.schemas import FeatureContribution, ScoreBreakdown
from app.scoring import normalize as N


class RawFeatures(TypedDict, total=False):
    # dynamic
    river_level_m: float | None
    river_normal_m: float | None
    river_danger_m: float | None
    river_source: str
    river_stale: bool

    weather_severity_index: float | None
    weather_source: str
    weather_stale: bool

    soil_moisture_fraction: float | None
    soil_source: str
    soil_stale: bool

    # static
    urban_density_persons_km2: float
    elevation_m: float
    slope_deg: float
    drainage_quality_0_1: float
    water_distance_m: float


def _band(score: float, risk_bands: list[dict]) -> tuple[str, str]:
    for band in risk_bands:
        if score < band["max"]:
            return band["label"], band["color"]
    last = risk_bands[-1]
    return last["label"], last["color"]


def compute_score(features: RawFeatures, weights_cfg: dict) -> tuple[float, float, float, ScoreBreakdown, str, str]:
    gw = weights_cfg["group_weights"]
    dw = weights_cfg["dynamic"]
    sw = weights_cfg["static"]
    p = weights_cfg["params"]

    # ---- dynamic sub-scores -------------------------------------------------
    river_missing = features.get("river_level_m") is None
    river_norm = 0.0 if river_missing else N.river_gauge_score(
        features["river_level_m"], features["river_normal_m"], features["river_danger_m"],
        p["river_gauge"]["danger_buffer_m"],
    )

    weather_missing = features.get("weather_severity_index") is None
    weather_norm = 0.0 if weather_missing else N.weather_severity_score(
        features["weather_severity_index"], p["weather_severity"]["max_severity_index"]
    )

    soil_missing = features.get("soil_moisture_fraction") is None
    soil_norm = 0.0 if soil_missing else N.soil_moisture_score(
        features["soil_moisture_fraction"], p["soil_moisture"]["saturation_knee"], p["soil_moisture"]["knee_boost"]
    )

    # ---- static sub-scores ---------------------------------------------------
    urban_norm = N.linear_high_is_risky(
        features["urban_density_persons_km2"], p["urban_density"]["low_ref"], p["urban_density"]["high_ref"]
    )
    elev_norm = N.elevation_slope_score(
        features["elevation_m"], features["slope_deg"],
        p["elevation_slope"]["elevation_low_ref"], p["elevation_slope"]["elevation_high_ref"],
        p["elevation_slope"]["slope_flat_deg"], p["elevation_slope"]["slope_steep_deg"],
    )
    drainage_norm = N.drainage_quality_score(features["drainage_quality_0_1"], p["drainage_quality"]["invert"])
    water_norm = N.water_proximity_score(
        features["water_distance_m"], p["water_proximity"]["near_ref_m"], p["water_proximity"]["far_ref_m"]
    )

    # ---- weighted combination --------------------------------------------
    dynamic_composite = (
        dw["river_gauge"] * river_norm + dw["weather_severity"] * weather_norm + dw["soil_moisture"] * soil_norm
    )
    static_composite = (
        sw["urban_density"] * urban_norm
        + sw["elevation_slope"] * elev_norm
        + sw["drainage_quality"] * drainage_norm
        + sw["water_proximity"] * water_norm
    )

    total = gw["dynamic"] * dynamic_composite + gw["static"] * static_composite
    total_100 = round(clip_100(total * 100), 2)

    def contrib(norm, group_weight, sub_weight, raw, source, stale):
        w_total = group_weight * sub_weight
        return FeatureContribution(
            raw_value=raw,
            normalized_score=round(norm, 4),
            weight_in_total=round(w_total, 4),
            contribution_to_total=round(norm * w_total * 100, 2),
            source=source,
            stale=stale,
        )

    breakdown = ScoreBreakdown(
        river_gauge=contrib(river_norm, gw["dynamic"], dw["river_gauge"], features.get("river_level_m"),
                             features.get("river_source", "unknown"), features.get("river_stale", river_missing)),
        weather_severity=contrib(weather_norm, gw["dynamic"], dw["weather_severity"], features.get("weather_severity_index"),
                                  features.get("weather_source", "unknown"), features.get("weather_stale", weather_missing)),
        soil_moisture=contrib(soil_norm, gw["dynamic"], dw["soil_moisture"], features.get("soil_moisture_fraction"),
                               features.get("soil_source", "unknown"), features.get("soil_stale", soil_missing)),
        urban_density=contrib(urban_norm, gw["static"], sw["urban_density"], features["urban_density_persons_km2"],
                               "static_features.csv", False),
        elevation_slope=contrib(elev_norm, gw["static"], sw["elevation_slope"], features["elevation_m"],
                                 "static_features.csv", False),
        drainage_quality=contrib(drainage_norm, gw["static"], sw["drainage_quality"], features["drainage_quality_0_1"],
                                  "static_features.csv", False),
        water_proximity=contrib(water_norm, gw["static"], sw["water_proximity"], features["water_distance_m"],
                                 "static_features.csv", False),
    )

    risk_label, risk_color = _band(total_100, weights_cfg["risk_bands"])
    return total_100, round(dynamic_composite * 100, 2), round(static_composite * 100, 2), breakdown, risk_label, risk_color


def clip_100(x: float) -> float:
    return max(0.0, min(100.0, x))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
