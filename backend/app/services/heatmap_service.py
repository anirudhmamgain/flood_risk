from __future__ import annotations

import json
import os

from app.config import get_settings
from app.schemas import HeatmapPoint, HeatmapResponse


def load_heatmap(state: str | None = None, min_score: float | None = None) -> HeatmapResponse:
    settings = get_settings()
    if not os.path.exists(settings.heatmap_output_json):
        raise FileNotFoundError(
            f"{settings.heatmap_output_json} not found. Run "
            "`python scripts/precompute_heatmap.py` to generate the pan-India "
            "heatmap (this fetches dynamic features for every pincode, so it's "
            "run as a scheduled batch job, not per-request)."
        )
    with open(settings.heatmap_output_json) as f:
        raw = json.load(f)

    points = [HeatmapPoint(**p) for p in raw["points"]]
    if state:
        # state filtering requires district/state in the payload; kept simple here
        points = [p for p in points if p.pincode.startswith(state)] if state.isdigit() else points
    if min_score is not None:
        points = [p for p in points if p.score >= min_score]

    return HeatmapResponse(generated_at=raw["generated_at"], count=len(points), points=points)
