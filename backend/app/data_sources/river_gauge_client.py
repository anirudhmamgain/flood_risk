"""
River gauge level adapter.

India's CWC / India-WRIS gauge data does not currently have a stable, public,
keyless REST API - access is typically via state irrigation department
portals or a paid/negotiated data feed. This adapter is written against a
generic contract so you can point RIVER_GAUGE_API_URL at:
  - an internal proxy you stand up in front of India-WRIS,
  - a state CWC scraped/ingested feed, or
  - any vendor gauge API.

Each pincode's static feature row carries a `nearest_river_gauge_id` (filled
in by scripts/generate_static_features.py from your gauge station master
list). If no gauge is within range, or RIVER_GAUGE_API_URL is unset, this
falls back to a clearly-labeled synthetic simulator so the rest of the
pipeline (scoring, dashboard, heatmap) is fully runnable end-to-end without
that data source yet.
"""
from __future__ import annotations

import hashlib
import math

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from app.cache import get_cache
from app.config import get_settings


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
async def _fetch_real(client: httpx.AsyncClient, gauge_id: str, api_url: str, api_key: str) -> dict:
    resp = await client.get(
        f"{api_url.rstrip('/')}/gauges/{gauge_id}/latest",
        headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()  # expected: {"level_m": .., "normal_m": .., "danger_m": ..}


def _synthetic_reading(gauge_id: str) -> dict:
    """
    Deterministic, seeded synthetic gauge reading (NOT a forecast) so the
    system is demoable before a real gauge feed is wired in. Clearly flagged
    as `stale=True` / source="synthetic" in the API response and breakdown.
    """
    seed = int(hashlib.sha256(gauge_id.encode()).hexdigest(), 16) % 1000
    normal = 3.0 + (seed % 50) / 10.0          # 3.0 - 8.0 m
    danger = normal + 2.5 + (seed % 20) / 10.0  # +2.5 - 4.5 m above normal
    # Oscillate current level with a pseudo-random but stable offset
    offset = math.sin(seed) * 1.5
    level = max(0.0, normal + offset)
    return {"level_m": round(level, 2), "normal_m": round(normal, 2), "danger_m": round(danger, 2)}


async def fetch_level(gauge_id: str | None, client: httpx.AsyncClient | None = None):
    """Returns (level_m, normal_m, danger_m, source, is_stale) - any may be None."""
    settings = get_settings()
    cache = get_cache()

    if not gauge_id:
        return None, None, None, "no_gauge_in_range", True

    cache_key = f"river:{gauge_id}"
    cached = await cache.get(cache_key)
    if cached is not None:
        return cached["level_m"], cached["normal_m"], cached["danger_m"], cached["source"], False

    if not settings.river_gauge_api_url:
        reading = _synthetic_reading(gauge_id)
        reading["source"] = "synthetic (configure RIVER_GAUGE_API_URL for live CWC/India-WRIS data)"
        await cache.set(cache_key, {**reading, "source": reading["source"]}, settings.river_gauge_ttl)
        return reading["level_m"], reading["normal_m"], reading["danger_m"], reading["source"], True

    owns_client = client is None
    if owns_client:
        client = httpx.AsyncClient()
    try:
        data = await _fetch_real(client, gauge_id, settings.river_gauge_api_url, settings.river_gauge_api_key)
        result = (data["level_m"], data["normal_m"], data["danger_m"], "live_gauge_feed", False)
        await cache.set(
            cache_key,
            {"level_m": result[0], "normal_m": result[1], "danger_m": result[2], "source": result[3]},
            settings.river_gauge_ttl,
        )
        return result
    except Exception:
        reading = _synthetic_reading(gauge_id)
        return reading["level_m"], reading["normal_m"], reading["danger_m"], "synthetic (live fetch failed)", True
    finally:
        if owns_client:
            await client.aclose()
