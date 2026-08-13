"""
Precomputes the composite score for every pincode and writes
backend/data/heatmap_scores.json for the /api/v1/heatmap endpoint to serve.

Run this on a schedule (e.g. every 15-30 min via cron/Airflow/systemd timer)
since dynamic feature APIs (weather, river gauge, soil moisture) are rate
limited and shouldn't be hit per-user-request across hundreds of thousands
of pincodes.

Usage:
    python scripts/precompute_heatmap.py [--limit N]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import get_settings  # noqa: E402
from app.data_sources.pincode_repo import get_pincode_repo  # noqa: E402
from app.scoring.engine import now_iso  # noqa: E402
from app.services.score_service import score_pincode  # noqa: E402


async def run(limit: int | None):
    settings = get_settings()
    repo = get_pincode_repo()
    pincodes = repo.all_pincodes()
    if limit:
        pincodes = pincodes[:limit]

    sem = asyncio.Semaphore(settings.batch_concurrency)
    results = []
    errors = 0

    async with httpx.AsyncClient() as client:
        async def worker(pincode: str):
            nonlocal errors
            async with sem:
                try:
                    score = await score_pincode(pincode, client)
                    results.append({
                        "pincode": score.pincode,
                        "lat": score.latitude,
                        "lon": score.longitude,
                        "score": score.composite_score,
                        "risk_label": score.risk_label,
                    })
                except Exception as e:
                    errors += 1
                    print(f"  [warn] failed for {pincode}: {e}")

        tasks = [worker(p) for p in pincodes]
        total = len(tasks)
        done = 0
        for coro in asyncio.as_completed(tasks):
            await coro
            done += 1
            if done % 500 == 0 or done == total:
                print(f"  {done}/{total} pincodes scored ({errors} errors)")

    out = {"generated_at": now_iso(), "count": len(results), "points": results}
    with open(settings.heatmap_output_json, "w") as f:
        json.dump(out, f)
    print(f"Wrote {len(results)} scored pincodes to {settings.heatmap_output_json}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None, help="limit number of pincodes (useful for testing)")
    args = parser.parse_args()
    asyncio.run(run(args.limit))
