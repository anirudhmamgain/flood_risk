from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class FeatureContribution(BaseModel):
    raw_value: Optional[float] = None
    normalized_score: float = Field(..., ge=0, le=1)
    weight_in_total: float
    contribution_to_total: float
    source: str
    stale: bool = False


class ScoreBreakdown(BaseModel):
    river_gauge: FeatureContribution
    weather_severity: FeatureContribution
    soil_moisture: FeatureContribution
    urban_density: FeatureContribution
    elevation_slope: FeatureContribution
    drainage_quality: FeatureContribution
    water_proximity: FeatureContribution


class PincodeScore(BaseModel):
    pincode: str
    latitude: float
    longitude: float
    district: Optional[str] = None
    state: Optional[str] = None
    composite_score: float = Field(..., ge=0, le=100)
    risk_label: str
    risk_color: str
    dynamic_subscore: float
    static_subscore: float
    breakdown: ScoreBreakdown
    computed_at: str


class HeatmapPoint(BaseModel):
    pincode: str
    lat: float
    lon: float
    score: float
    risk_label: str


class HeatmapResponse(BaseModel):
    generated_at: str
    count: int
    points: list[HeatmapPoint]
