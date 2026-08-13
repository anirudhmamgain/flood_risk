"""
Soil moisture adapter.

Default provider: NASA POWER (free, keyless, daily granularity, global
coverage) - reasonable for a daily-refreshed static-ish "dynamic" layer.
For higher resolution / more frequent updates, swap in ISRO Bhuvan soil
moisture products or a commercial provider using the same
`fetch_soil_moisture(lat, lon)` contract.
"""
from __future__ import annotations

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from app.cache import get_cache
from app.config import get_settings

# GWETROOT = root-zone soil wetness, a fraction 0-1 of saturation capacity.
NASA_POWER_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
async def _fetch_nasa_power(client: httpx.AsyncClient, lat: float, lon: float) -> dict:
    import datetime as dt

    end = dt.date.today()
    start = end - dt.timedelta(days=2)
    params = {
        "parameters": "GWETROOT",
        "community": "AG",
        "longitude": lon,
        "latitude": lat,
        "start": start.strftime("%Y%m%d"),
        "end": end.strftime("%Y%m%d"),
        "format": "JSON",
    }
    resp = await client.get(NASA_POWER_URL, params=params, timeout=20)
    resp.raise_for_status()
    return resp.json()


async def fetch_soil_moisture(lat: float, lon: float, client: httpx.AsyncClient | None = None):
    """Returns (saturation_fraction_0_1 or None, source, is_stale)."""
    settings = get_settings()
    cache = get_cache()
    cache_key = f"soil:{round(lat, 2)}:{round(lon, 2)}"

    cached = await cache.get(cache_key)
    if cached is not None:
        return cached["value"], cached["source"], False

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient()
    try:
        payload = await _fetch_nasa_power(client, lat, lon)
        series = payload["properties"]["parameter"]["GWETROOT"]
        values = [v for v in series.values() if v is not None and v != -999.0]
        if not values:
            raise ValueError("no valid GWETROOT readings")
        latest = values[-1]
        await cache.set(cache_key, {"value": latest, "source": "nasa-power"}, settings.soil_moisture_ttl)
        return latest, "nasa-power", False
    except Exception:
        return None, "unavailable", True
    finally:
        if owns_client:
            await client.aclose()
