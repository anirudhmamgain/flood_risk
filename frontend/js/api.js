// Plain fetch-based API client. No bundler needed - open index.html via any
// static server (see README) and it talks to the FastAPI backend below.
const API_BASE = window.API_BASE_URL || "http://localhost:8000/api/v1";

async function handleResponse(res) {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body.detail) detail = body.detail;
    } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

const Api = {
  fetchScore(pincode) {
    return fetch(`${API_BASE}/score/${encodeURIComponent(pincode)}`).then(handleResponse);
  },
  fetchHeatmap(minScore) {
    const qs = minScore ? `?min_score=${minScore}` : "";
    return fetch(`${API_BASE}/heatmap${qs}`).then(handleResponse);
  },
  fetchWeights() {
    return fetch(`${API_BASE}/weights`).then(handleResponse);
  },
};
