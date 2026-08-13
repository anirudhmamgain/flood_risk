from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    app_env: str = "development"

    weather_provider: str = "open-meteo"
    openweather_api_key: str = ""

    river_gauge_api_url: str = ""
    river_gauge_api_key: str = ""

    soil_moisture_provider: str = "nasa-power"

    cache_db_path: str = str(BASE_DIR / "data" / "cache.db")
    static_features_csv: str = str(BASE_DIR / "data" / "static_features.csv")
    pincodes_csv: str = str(BASE_DIR / "data" / "pincodes.csv")
    heatmap_output_json: str = str(BASE_DIR / "data" / "heatmap_scores.json")

    weather_ttl: int = 1800
    river_gauge_ttl: int = 900
    soil_moisture_ttl: int = 21600

    batch_concurrency: int = 20


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_weights() -> dict:
    with open(Path(__file__).with_name("weights.yaml"), "r") as f:
        return yaml.safe_load(f)
