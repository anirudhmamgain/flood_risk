const FEATURE_LABELS = {
  river_gauge: "River gauge level",
  weather_severity: "Weather severity",
  soil_moisture: "Soil moisture",
  urban_density: "Urban density",
  elevation_slope: "Elevation & slope",
  drainage_quality: "Drainage quality",
  water_proximity: "Distance to water body",
};

function riskColor(score) {
  if (score < 25) return "#2ecc71";
  if (score < 50) return "#f1c40f";
  if (score < 75) return "#e67e22";
  return "#e74c3c";
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str ?? "";
  return div.innerHTML;
}

function renderEmptyResult() {
  document.getElementById("result-container").innerHTML = `
    <div class="card">
      <h3>Result</h3>
      <p class="empty-state">
        Enter a 6-digit pincode to see its rule-based flood severity score,
        broken down by every contributing static and dynamic factor.
      </p>
    </div>`;
}

function renderScoreResult(score) {
  const breakdownRows = Object.entries(score.breakdown)
    .map(([key, f]) => {
      const pctOfBand = Math.round(f.normalized_score * 100);
      const label = FEATURE_LABELS[key] || key;
      const staleBadge = f.stale ? '<span class="stale-badge">fallback</span>' : "";
      return `
        <div class="breakdown-item">
          <div class="row1">
            <span class="name">${escapeHtml(label)}${staleBadge}</span>
            <span class="pct">+${f.contribution_to_total} pts</span>
          </div>
          <div class="bar-track">
            <div class="bar-fill" style="width:${pctOfBand}%;background:${riskColor(pctOfBand)}"></div>
          </div>
        </div>`;
    })
    .join("");

  document.getElementById("result-container").innerHTML = `
    <div class="card">
      <h3>Result</h3>
      <div class="score-hero">
        <div class="score-circle" style="border-color:${score.risk_color};color:${score.risk_color}">
          ${Math.round(score.composite_score)}
        </div>
        <div class="score-meta">
          <div class="pincode">${escapeHtml(score.pincode)}</div>
          <div class="place">${escapeHtml(score.district ? score.district + ", " : "")}${escapeHtml(score.state || "")}</div>
          <span class="risk-pill" style="background:${score.risk_color}22;color:${score.risk_color};border:1px solid ${score.risk_color}55">
            ${escapeHtml(score.risk_label)} risk
          </span>
        </div>
      </div>
      <div class="subscore-row">
        <div class="subscore-box">
          <div class="label">Dynamic (60%)</div>
          <div class="val">${score.dynamic_subscore}</div>
        </div>
        <div class="subscore-box">
          <div class="label">Static (40%)</div>
          <div class="val">${score.static_subscore}</div>
        </div>
      </div>
    </div>
    <div class="card">
      <h3>Feature breakdown</h3>
      <div class="breakdown-list">${breakdownRows}</div>
    </div>`;
}
