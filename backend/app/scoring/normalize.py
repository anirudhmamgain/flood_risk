"""
Pure, dependency-light normalization functions.
Every function returns a float in [0, 1] where 1 = maximum flood-risk
contribution from that feature. Keeping these as small pure functions
makes the rule engine auditable and easy to unit test.
"""
from __future__ import annotations


def clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def linear_high_is_risky(value: float, low_ref: float, high_ref: float) -> float:
    """Higher raw value -> higher risk. e.g. urban density, weather severity."""
    if high_ref == low_ref:
        return 0.0
    return clip01((value - low_ref) / (high_ref - low_ref))


def linear_low_is_risky(value: float, low_ref: float, high_ref: float) -> float:
    """Lower raw value -> higher risk. e.g. elevation, distance from water body
    when used inverted, drainage quality."""
    if high_ref == low_ref:
        return 0.0
    return clip01((high_ref - value) / (high_ref - low_ref))


def river_gauge_score(level_m: float, normal_m: float, danger_m: float, danger_buffer_m: float) -> float:
    """0 at/below normal level, 1 at (danger + buffer) or above."""
    span = (danger_m + danger_buffer_m) - normal_m
    if span <= 0:
        return 0.0
    return clip01((level_m - normal_m) / span)


def weather_severity_score(index_0_100: float, max_index: float) -> float:
    return clip01(index_0_100 / max_index) if max_index else 0.0


def soil_moisture_score(saturation_fraction: float, knee: float, knee_boost: float) -> float:
    """Near-linear, but boosted once soil is close to saturated (runoff spikes)."""
    s = clip01(saturation_fraction)
    if s <= knee:
        return clip01(s / knee * 0.8)  # 0 -> 0.8 across [0, knee]
    # remaining range [knee, 1.0] maps to [0.8, 1.0] with a boost multiplier
    frac = (s - knee) / (1 - knee) if knee < 1 else 1.0
    return clip01(0.8 + frac * 0.2 * knee_boost)


def elevation_slope_score(
    elevation_m: float,
    slope_deg: float,
    elevation_low_ref: float,
    elevation_high_ref: float,
    slope_flat_deg: float,
    slope_steep_deg: float,
) -> float:
    """Combine elevation (lower = riskier) with slope (flatter = riskier, pooling)."""
    elev_component = linear_low_is_risky(elevation_m, elevation_low_ref, elevation_high_ref)
    if slope_deg <= slope_flat_deg:
        slope_component = 1.0
    elif slope_deg >= slope_steep_deg:
        slope_component = 0.15  # steep terrain still carries some flash-flood risk
    else:
        span = slope_steep_deg - slope_flat_deg
        slope_component = clip01(1 - (slope_deg - slope_flat_deg) / span)
    return clip01(0.6 * elev_component + 0.4 * slope_component)


def drainage_quality_score(quality_0_1: float, invert: bool = True) -> float:
    q = clip01(quality_0_1)
    return clip01(1 - q) if invert else q


def water_proximity_score(distance_m: float, near_ref_m: float, far_ref_m: float) -> float:
    """Closer to a water body -> higher risk. Uses inverse-linear falloff."""
    if distance_m <= near_ref_m:
        return 1.0
    if distance_m >= far_ref_m:
        return 0.0
    span = far_ref_m - near_ref_m
    return clip01(1 - (distance_m - near_ref_m) / span)
