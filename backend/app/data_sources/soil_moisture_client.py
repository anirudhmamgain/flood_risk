"""
Soil moisture adapter.

Two distinct depths matter for flood risk and are exposed separately:

  - SURFACE (~0-3 to 0-5 cm)  -> drives immediate runoff/infiltration risk.
    Once the top layer is saturated, fresh rain can't soak in and runs off
    almost immediately - this is the layer that matters for flash-flood-style
    rule scoring. Real satellite-retrieved surface moisture comes from NASA's
    SMAP mission (SPL3SMP_E, ~9km, updated ~daily). SMAP requires a free NASA
    Earthdata account + bearer token (see NASA_EARTHDATA_TOKEN in .env).

  - ROOT-ZONE (~0-100 cm)     -> reflects slower-onset, cumulative wetness.
    Useful context but reacts over days/weeks, not hours. Sourced from NASA
    POWER's `GWETROOT` (free, keyless, daily, global - good default with no
    signup required).

Fallback chain for the primary (surface) feature used by the rule engine:
    1. SMAP L3 surface soil moisture (real satellite retrieval, ~0-5cm)
       - requires NASA_EARTHDATA_TOKEN to be set.
    2. NASA POWER `GWETTOP`  (modeled surface-layer proxy, free/keyless)
    3. unavailable -> engine treats the feature as missing (fail-open)

For higher resolution / more frequent updates than either of these, swap in
ISRO Bhuvan soil moisture products or a commercial provider - keep the same
`fetch_soil_moisture(lat, lon)` contract so nothing else needs to change.
"""
from __future__ import annotations

import datetime as dt

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from app.cache import get_cache
from app.config import get_settings

NASA_POWER_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"

# CMR (Common Metadata Repository) granule search - used to locate the SMAP
# granule covering (lat, lon) for the most recent available date, then we
# read the point value out of its associated OPeNDAP/quicklook access.
# NOTE: SMAP point extraction has no single stable "give me one number" REST
# endpoint the way NASA POWER does. NASA's AppEEARS point-sample API
# (https://appeears.earthdatacloud.nasa.gov/api) is the officially supported
# way to do this but is task/async based (submit -> poll -> download), which
# doesn't fit a sub-second request/response contract. The function below
# talks to AppEEARS' lightweight "point sample" endpoint where available;
# if your Earthdata token/App setup differs, treat `_fetch_smap_surface` as
# the single place to adapt - everything downstream just wants a 0-1 fraction.
APPEEARS_POINT_URL = "https://appeears.earthdatacloud.nasa.gov/api/point"


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
async def _fetch_nasa_power(client: httpx.AsyncClient, lat: float, lon: float, parameter: str) -> dict:
    end = dt.date.today()
    start = end - dt.timedelta(days=3)
    params = {
        "parameters": parameter,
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


def _latest_valid(series: dict) -> float | None:
    values = [v for v in series.values() if v is not None and v != -999.0]
    return values[-1] if values else None


async def _fetch_power_layer(client: httpx.AsyncClient, lat: float, lon: float, parameter: str) -> float | None:
    payload = await _fetch_nasa_power(client, lat, lon, parameter)
    series = payload["properties"]["parameter"][parameter]
    return _latest_valid(series)


@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=1, max=6))
async def _fetch_smap_surface(client: httpx.AsyncClient, lat: float, lon: float, token: str, short_name: str, version: str) -> float | None:
    """
    Real SMAP L3 surface (~0-5cm) soil moisture via NASA Earthdata, point-sampled
    at (lat, lon) for the most recent available date. Returns a 0-1 volumetric
    fraction, or None if unavailable (e.g. token invalid, no recent granule,
    ocean/no-retrieval pixel).
    """
    end = dt.date.today()
    start = end - dt.timedelta(days=5)  # SMAP has occasional data gaps; widen the window
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start.strftime("%Y-%m-%d"),
        "end_date": end.strftime("%Y-%m-%d"),
        "short_name": short_name,
        "version": version,
        "layer": "soil_moisture",  # SPL3SMP_E: 'Soil_Moisture_Retrieval_Data_AM_soil_moisture'
    }
    resp = await client.get(
        APPEEARS_POINT_URL,
        params=params,
        headers={"Authorization": f"Bearer {token}"},
        timeout=25,
    )
    resp.raise_for_status()
    data = resp.json()

    # Response shape depends on your AppEEARS point-sample setup; adapt this
    # parse if your account/endpoint returns a different structure.
    readings = [
        r["value"] for r in data.get("results", [])
        if r.get("value") is not None and 0.0 <= r["value"] <= 1.0
    ]
    return readings[-1] if readings else None


async def fetch_soil_moisture(lat: float, lon: float, client: httpx.AsyncClient | None = None):
    """
    Primary contract used by the rule engine: returns the best available
    SURFACE (~0-3/5cm) soil moisture as (saturation_fraction_0_1 or None, source, is_stale).
    """
    settings = get_settings()
    cache = get_cache()
    cache_key = f"soil_surface:{round(lat, 2)}:{round(lon, 2)}"

    cached = await cache.get(cache_key)
    if cached is not None:
        return cached["value"], cached["source"], False

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient()
    try:
        # 1. Try real SMAP surface retrieval if an Earthdata token is configured.
        if settings.nasa_earthdata_token:
            try:
                smap_val = await _fetch_smap_surface(
                    client, lat, lon,
                    settings.nasa_earthdata_token, settings.smap_short_name, settings.smap_version,
                )
                if smap_val is not None:
                    await cache.set(cache_key, {"value": smap_val, "source": "smap-spl3smp_e"}, settings.soil_moisture_ttl)
                    return smap_val, "smap-spl3smp_e", False
            except Exception:
                pass  # fall through to POWER surface proxy

        # 2. Fall back to NASA POWER's surface-layer proxy (GWETTOP).
        power_val = await _fetch_power_layer(client, lat, lon, "GWETTOP")
        if power_val is not None:
            source = "nasa-power-gwettop (surface proxy; set NASA_EARTHDATA_TOKEN for real SMAP)"
            await cache.set(cache_key, {"value": power_val, "source": source}, settings.soil_moisture_ttl)
            return power_val, source, False

        raise ValueError("no valid surface soil moisture from SMAP or POWER")
    except Exception:
        return None, "unavailable", True
    finally:
        if owns_client:
            await client.aclose()


async def fetch_root_zone_moisture(lat: float, lon: float, client: httpx.AsyncClient | None = None):
    """
    Secondary feature: ROOT-ZONE (~0-100cm) soil moisture from NASA POWER's
    GWETROOT. Not used by the default 7-feature rule weights, but available
    if you want to add a slower-onset / basin-wetness rule alongside the
    surface feature - see README for how to add a new feature to weights.yaml
    and scoring/engine.py.
    """
    settings = get_settings()
    cache = get_cache()
    cache_key = f"soil_root:{round(lat, 2)}:{round(lon, 2)}"

    cached = await cache.get(cache_key)
    if cached is not None:
        return cached["value"], cached["source"], False

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient()
    try:
        val = await _fetch_power_layer(client, lat, lon, "GWETROOT")
        if val is None:
            raise ValueError("no valid GWETROOT readings")
        await cache.set(cache_key, {"value": val, "source": "nasa-power-gwetroot"}, settings.soil_moisture_ttl)
        return val, "nasa-power-gwetroot", False
    except Exception:
        return None, "unavailable", True
    finally:
        if owns_client:
            await client.aclose()