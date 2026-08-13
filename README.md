# Pan-India Flood Severity Dashboard (Rule-Based)

A **rule-based** (not a trained forecasting model) flood severity scoring
system for India, computed at pincode level from static vulnerability
features and near-real-time dynamic conditions. Includes a FastAPI backend
and a plain **HTML/CSS/JS** dashboard (no React, no build step) with a
pincode search + pan-India heatmap.

## How the score works

For every pincode, 7 features are each normalized to a 0-1 sub-score via an
explicit, hand-specified rule (see `backend/app/scoring/normalize.py`), then
combined with weights (see `backend/app/weights.yaml`) into a 0-100
composite score:

| Group | Feature | Weight | Rule |
|---|---|---|---|
| Dynamic (60%) | River gauge level | 25% | `(level - normal) / (danger - normal)`, clipped 0-1 |
| Dynamic (60%) | Weather severity | 25% | precipitation intensity + probability index / 100 |
| Dynamic (60%) | Soil moisture | 10% | root-zone saturation fraction, boosted near saturation |
| Static (40%) | Urban density | 10% | percentile-normalized population density |
| Static (40%) | Elevation / slope | 10% | low elevation + flat slope = poor natural drainage |
| Static (40%) | Drainage quality | 10% | `1 - drainage_quality_index` |
| Static (40%) | Distance to water body | 10% | inverse-linear falloff with distance |

Every score returned by the API includes a full `breakdown` showing each
feature's raw value, normalized score, weight, and point contribution -
this is what makes it a transparent rule engine rather than a black box.
Risk bands: **Low (0-25) · Moderate (25-50) · High (50-75) · Severe (75-100)**.

Tune `backend/app/weights.yaml` (weights, reference thresholds, risk bands)
without touching any code.

## Repo layout

```
backend/
  app/
    main.py                    FastAPI app (score + heatmap endpoints)
    weights.yaml                All rule weights & thresholds - edit freely
    scoring/
      normalize.py              Pure 0-1 normalization functions per feature
      engine.py                 Combines features -> composite score + breakdown
    data_sources/
      pincode_repo.py            Loads pincodes.csv + static_features.csv
      weather_client.py          Dynamic: Open-Meteo (free/keyless) or OpenWeather
      river_gauge_client.py      Dynamic: pluggable gauge feed + synthetic fallback
      soil_moisture_client.py    Dynamic: NASA POWER (free/keyless)
    services/
      score_service.py           Orchestrates fetch + scoring for one pincode
      heatmap_service.py         Serves the precomputed pan-India heatmap
    cache.py                     SQLite TTL cache for dynamic API responses
  scripts/
    generate_static_features.py  Builds static_features.csv (see below)
    precompute_heatmap.py        Batch-scores every pincode -> heatmap_scores.json
  data/
    pincodes.csv                 <-- REPLACE with your full pan-India file
  requirements.txt
  Dockerfile

frontend/                        Plain HTML/CSS/JS, zero build tooling
  index.html
  css/styles.css
  js/api.js                      fetch() wrappers for the backend API
  js/render.js                   DOM rendering for the score panel
  js/app.js                      Leaflet map + wiring
  Dockerfile

docker-compose.yml
```

## Getting it running

### 1. Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# Replace data/pincodes.csv with your full file first (columns:
# pincode, latitude, longitude, district, state), then:
python scripts/generate_static_features.py   # writes data/static_features.csv
python scripts/precompute_heatmap.py         # writes data/heatmap_scores.json

uvicorn app.main:app --reload --port 8000
```

### 2. Frontend

No build step - just serve the static folder and point it at the backend:

```bash
cd frontend
python3 -m http.server 5173
# open http://localhost:5173
```

If your backend isn't on `localhost:8000`, set it before the scripts load:
add `<script>window.API_BASE_URL = "https://your-api.example.com/api/v1";</script>`
just above the `js/api.js` `<script>` tag in `index.html`.

### 3. Or run both with Docker

```bash
docker compose up --build
```

## Plugging in real data (replacing the synthetic placeholders)

This repo runs out of the box with **synthetic static features and a
synthetic river-gauge simulator** so you can see the whole pipeline (rule
engine -> API -> dashboard -> heatmap) working immediately. Two files are
where you wire in real data:

1. **`backend/scripts/generate_static_features.py`** - replace the
   `compute_urban_density`, `compute_elevation_slope`, `compute_drainage_quality`,
   `compute_water_distance`, and `compute_nearest_gauge` functions with real
   lookups:
   - Population density: WorldPop or Census 2011 PCA gridded/ward data
   - Elevation & slope: SRTM 30m or Bhoonidhi CartoDEM via `rasterio`
   - Drainage quality: municipal storm-water GIS layers, or a LULC
     imperviousness proxy where unavailable
   - Distance to water body: OSM waterway/water polygons via `geopandas`
   - Nearest gauge: your CWC/India-WRIS gauge station master list

2. **`backend/app/data_sources/river_gauge_client.py`** - set
   `RIVER_GAUGE_API_URL` / `RIVER_GAUGE_API_KEY` in `.env` once you have a
   real gauge feed (India-WRIS/CWC access is typically via a state portal or
   negotiated feed, not a stable public REST API today).

Weather (Open-Meteo) and soil moisture (NASA POWER) are already wired to
free, keyless, real APIs and work as-is.

## Running the heatmap as a scheduled job

`scripts/precompute_heatmap.py` fetches dynamic features for every pincode
and should run on a schedule (cron/systemd timer/Airflow), not per-request -
at pan-India scale (~19,000 pincodes) hitting live weather/gauge/soil APIs
per dashboard visit isn't viable. Point a cron job at it, e.g. every 30 min:

```
*/30 * * * * cd /path/to/backend && .venv/bin/python scripts/precompute_heatmap.py
```

## Notes

- This is explicitly **not** a forecasting/ML model - every number in a
  score's breakdown traces back to a documented rule and a configured
  weight, which is what you asked for and is also what makes it auditable
  for a public-facing risk dashboard.
- The Leaflet mapping library is loaded via CDN in `index.html` - it's a
  map-rendering library, not an app framework, and is the only third-party
  JS in the frontend.
