from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_weights
from app.data_sources.pincode_repo import get_pincode_repo
from app.schemas import HeatmapResponse, PincodeScore
from app.services import heatmap_service
from app.services.score_service import PincodeNotFound, score_pincode

app = FastAPI(
    title="Pan-India Flood Severity Score API",
    description=(
        "Rule-based (non-forecasting) flood severity scoring for Indian "
        "pincodes, combining static vulnerability features with near-real-time "
        "dynamic conditions."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this to your frontend origin in production
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/weights")
def get_weights_config():
    """Expose the rule weights so the frontend can render an explainability panel."""
    return get_weights()


@app.get("/api/v1/score/{pincode}", response_model=PincodeScore)
async def get_pincode_score(pincode: str):
    try:
        return await score_pincode(pincode)
    except PincodeNotFound:
        raise HTTPException(status_code=404, detail=f"Pincode '{pincode}' not found in pincodes.csv")


@app.get("/api/v1/heatmap", response_model=HeatmapResponse)
def get_heatmap(
    state: str | None = Query(None, description="Optional state filter (not fully wired - see heatmap_service)"),
    min_score: float | None = Query(None, ge=0, le=100, description="Only return points >= this score"),
):
    try:
        return heatmap_service.load_heatmap(state=state, min_score=min_score)
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))


@app.get("/api/v1/pincodes/count")
def pincode_count():
    return {"count": len(get_pincode_repo())}
