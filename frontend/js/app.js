const INDIA_CENTER = [22.9734, 78.6569];

let map;
let markerLayer;

function initMap() {
  map = L.map("map", { preferCanvas: true }).setView(INDIA_CENTER, 5);
  L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
    attribution: "&copy; OpenStreetMap contributors &copy; CARTO",
    subdomains: "abcd",
    maxZoom: 19,
  }).addTo(map);
  markerLayer = L.layerGroup().addTo(map);
}

function renderHeatmapPoints(points) {
  markerLayer.clearLayers();
  const bounds = [];

  points.forEach((p) => {
    const color = riskColor(p.score);
    const marker = L.circleMarker([p.lat, p.lon], {
      radius: 7,
      color,
      fillColor: color,
      fillOpacity: 0.75,
      weight: 1,
    });
    marker.bindPopup(`<strong>${escapeHtml(p.pincode)}</strong><br/>Score: ${p.score} (${escapeHtml(p.risk_label)})`);
    marker.on("click", () => runSearch(p.pincode));
    marker.addTo(markerLayer);
    bounds.push([p.lat, p.lon]);
  });

  if (bounds.length > 0) {
    map.fitBounds(bounds, { padding: [40, 40], maxZoom: 6 });
  }
}

async function loadHeatmap() {
  const statusEl = document.getElementById("map-status");
  statusEl.textContent = "Loading pan-India scores...";
  try {
    const data = await Api.fetchHeatmap();
    renderHeatmapPoints(data.points);
    const updated = new Date(data.generated_at).toLocaleString();
    statusEl.textContent = `${data.count.toLocaleString()} pincodes scored · updated ${updated}`;
  } catch (e) {
    statusEl.textContent = "Heatmap unavailable - " + e.message;
  }
}

async function runSearch(pincode) {
  const btn = document.getElementById("search-btn");
  const errEl = document.getElementById("score-error");
  errEl.hidden = true;
  btn.disabled = true;
  btn.textContent = "...";
  try {
    const score = await Api.fetchScore(pincode);
    renderScoreResult(score);
  } catch (e) {
    renderEmptyResult();
    errEl.textContent = e.message;
    errEl.hidden = false;
  } finally {
    btn.disabled = false;
    btn.textContent = "Score";
  }
}

function initSearchForm() {
  const form = document.getElementById("search-form");
  const input = document.getElementById("pincode-input");

  input.addEventListener("input", () => {
    input.value = input.value.replace(/\D/g, "").slice(0, 6);
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const value = input.value.trim();
    if (value.length === 6) runSearch(value);
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initMap();
  initSearchForm();
  loadHeatmap();
});
