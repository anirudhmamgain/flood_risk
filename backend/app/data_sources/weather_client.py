"""
Weather severity adapter.

Default provider: Open-Meteo (free, keyless, generous rate limits) - good fit
for a pan-India batch job. Computes a 0-100 "severity index" from forecast
precipitation intensity + probability, which the rule engine treats as a raw
dynamic feature (see weather_severity_score in normalize.py).

Swap in IMD / OpenWeather / a paid nowcasting provider by implementing the
same `fetch_severity(lat, lon)` contract.
"""
from __future__ import annotations

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from app.cache import get_cache
from app.config import get_settings

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
OPENWEATHER_URL = "https://api.openweathermap.org/data/2.5/onecall"


def _severity_from_open_meteo(payload: dict) -> float:
    """
    Turn hourly precip (mm) + probability (%) for the next 24h into a 0-100
    index. This is a simple, explainable heuristic (not a forecast model):
        severity = 0.7 * normalized_max_intensity + 0.3 * mean_probability
    """
    hourly = payload.get("hourly", {})
    precip = hourly.get("precipitation", [])[:24] or [0]
    prob = hourly.get("precipitation_probability", [])[:24] or [0]

    max_intensity = max(precip)               # mm in a single hour
    mean_prob = sum(prob) / len(prob) if prob else 0

    # 25mm/hr treated as extreme (IMD "very heavy rain" threshold is ~15.6mm/hr
    # for a day total; for hourly intensity we use a stricter reference).
    intensity_norm = min(max_intensity / 25.0, 1.0) * 100
    severity = 0.7 * intensity_norm + 0.3 * mean_prob
    return round(min(max(severity, 0), 100), 2)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
async def _fetch_open_meteo(client: httpx.AsyncClient, lat: float, lon: float) -> dict:
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": "precipitation,precipitation_probability",
        "forecast_days": 2,
        "timezone": "Asia/Kolkata",
    }
    resp = await client.get(OPEN_METEO_URL, params=params, timeout=15)
    resp.raise_for_status()
    return resp.json()


async def fetch_severity(lat: float, lon: float, client: httpx.AsyncClient | None = None) -> tuple[float | None, str, bool]:
    """Returns (severity_index_0_100 or None, source_name, is_stale_fallback)."""
    settings = get_settings()
    cache = get_cache()
    
    # Ensure lat/lon are floats (handle edge case where they might be strings)
    try:
        lat = float(lat)
        lon = float(lon)
    except (ValueError, TypeError):
        return None, "unavailable", True
    
    cache_key = f"weather:{round(lat, 3)}:{round(lon, 3)}"

    cached = await cache.get(cache_key)
    if cached is not None:
        return cached["value"], cached["source"], False

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient()
    try:
        if settings.weather_provider == "open-meteo" or not settings.openweather_api_key:
            payload = await _fetch_open_meteo(client, lat, lon)
            severity = _severity_from_open_meteo(payload)
            source = "open-meteo"
        else:
            resp = await client.get(
                OPENWEATHER_URL,
                params={"lat": lat, "lon": lon, "appid": settings.openweather_api_key, "units": "metric"},
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()
            rain_1h = data.get("current", {}).get("rain", {}).get("1h", 0)
            severity = round(min(rain_1h / 25.0, 1.0) * 100, 2)
            source = "openweathermap"

        await cache.set(cache_key, {"value": severity, "source": source}, settings.weather_ttl)
        return severity, source, False
    except Exception:
        # Fail-open: report as unavailable rather than crashing the score endpoint.
        return None, "unavailable", True
    finally:
        if owns_client:
            await client.aclose()
