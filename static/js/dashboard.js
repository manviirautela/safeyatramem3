/**
 * Safe Yatra – dashboard.js
 * Chamoli District Analytics and Dataset Verification
 * Pulls real numbers from /api/statistics and never invents values.
 */

"use strict";

async function loadAnalyticsAndHealth() {
  try {
    const res = await fetch("/api/statistics");
    if (!res.ok) throw new Error("Statistics endpoint not reachable");
    const data = await res.json();
    const analyticsRes = await fetch("/api/analytics");
    const analytics = analyticsRes.ok ? await analyticsRes.json() : {};

    // 1. Counter Cards
    const kmEl = document.getElementById("statMappedKm");
    if (kmEl) kmEl.textContent = data.total_road_km != null ? `${data.total_road_km} km` : "Data not available";

    const segEl = document.getElementById("statRoadSegments");
    if (segEl) segEl.textContent = data.road_segments != null ? `${data.road_segments}` : "Data not available";

    const lsEl = document.getElementById("statLandslides");
    if (lsEl) lsEl.textContent = data.landslide_zones != null ? data.landslide_zones : "Awaiting survey";

    const accEl = document.getElementById("statAccidents");
    if (accEl) accEl.textContent = data.accident_total != null ? data.accident_total.toLocaleString() : "Awaiting records";

    // 2. Data File Health List
    const healthUl = document.getElementById("fileHealthList");
    if (healthUl && data.data_files) {
      healthUl.innerHTML = "";
      
      const fileLabels = {
        "chamoli_boundary.geojson": "Chamoli Boundary (Member 1 GADM 4.1 reference)",
        "roads.geojson": "Chamoli Road Network (OSM 1,226 Ways)",
        "landslide_risk.geojson": "Member 1 historical landslide inventory (62 polygons)",
        "accident_risk.geojson": "Accident Blackspots Layer",
        "combined_risk.geojson": "Composite Risk Model Layer"
        ,"road_landslide_exposure.geojson": "Member 2 road to susceptibility overlay (5,948 pieces)",
        "ahp_susceptibility_classes.png": "Member 1 georeferenced AHP susceptibility classes",
        "rf_susceptibility_classes.png": "Member 2 georeferenced Random Forest susceptibility classes",
        "rf_susceptibility_probability.png": "Member 2 georeferenced RF susceptibility probability"
      };

      for (const [filename, isPresent] of Object.entries(data.data_files)) {
        const li = document.createElement("li");
        const label = fileLabels[filename] || filename;
        li.innerHTML = `
          <span><code>${filename}</code> · <small style="color:#5f6368">${label}</small></span>
          <span style="font-weight:600; color:${isPresent ? '#1b873f' : '#d93025'}">
            ${isPresent ? '<i class="fa-solid fa-check"></i> Loaded & Verified' : '<i class="fa-solid fa-clock"></i> Awaiting Survey'}
          </span>
        `;
        healthUl.appendChild(li);
      }
    }

    const summary = analytics.accident_summary;
    const summaryEl = document.getElementById("accidentSummary");
    if (summaryEl && summary) summaryEl.textContent = `${summary.total_accidents} recorded accidents from ${summary.start_year}–${summary.end_year} (${summary.total_years} years); annual average ${summary.average_accidents}, median ${summary.median_accidents}. Source: Member 2 accident analysis.`;
    const exposureEl = document.getElementById("exposureChart");
    if (exposureEl) {
      const colors = {"Very Low":"#1b873f", "Low":"#57bb8a", "Moderate":"#f9ab00", "High":"#e37400", "Very High":"#b31412"};
      const total = Object.values(analytics.road_exposure_classes || {}).reduce((a,b)=>a+b,0) || 1;
      exposureEl.innerHTML = `<h5>Mapped road pieces by landslide exposure (${analytics.exposure_segments || 0})</h5>` + Object.entries(colors).map(([label,color]) => { const count=(analytics.road_exposure_classes||{})[label]||0; return `<div style="margin:6px 0;font-size:12px">${label}: ${count} <span style="display:inline-block;height:8px;width:${Math.max(2,Math.round(count/total*100))}%;background:${color};border-radius:5px"></span></div>`; }).join("");
    }
    const accidentEl = document.getElementById("accidentChart");
    if (accidentEl && analytics.yearly_accidents?.length) {
      const vals = analytics.yearly_accidents.map(r=>Number(r.accidents)||0), max=Math.max(...vals,1);
      accidentEl.innerHTML = `<h5>Annual accident records (${analytics.yearly_accidents[0].year}–${analytics.yearly_accidents.at(-1).year})</h5><div style="height:110px;display:flex;align-items:end;gap:2px;overflow:hidden">${analytics.yearly_accidents.map(r=>`<div title="${r.year}: ${r.accidents}" style="flex:1;min-width:4px;height:${Math.max(2,Number(r.accidents)/max*100)}%;background:#d93025"></div>`).join("")}</div><small>Source: Member 2 compiled annual accident analysis</small>`;
    }
    const previews = document.getElementById("susceptibilityImages");
    if (previews) previews.innerHTML = [[analytics.ahp_preview,"Member 1 · AHP susceptibility classes"],[analytics.rf_preview,"Member 2 · Random Forest susceptibility classes"]].filter(x=>x[0]).map(([src,label])=>`<figure style="margin:12px 0"><figcaption>${label}</figcaption><a href="${src}" target="_blank" rel="noopener"><img src="${src}" alt="${label}" style="width:100%;height:auto;border:1px solid #dadce0;border-radius:6px"></a></figure>`).join("") || "Map image unavailable";
    const cv = analytics.rf_metrics;
    if (cv && previews) previews.insertAdjacentHTML("beforeend", `<p class="stats-subtext">RF spatial validation: ROC AUC ${Number(cv.roc_auc).toFixed(3)}, balanced accuracy ${Number(cv.balanced_accuracy).toFixed(3)} (${cv.validation}). ${cv.important_limitation}</p>`);
    if (previews && analytics.rf_feature_importance?.length) {
      const rows = analytics.rf_feature_importance.map(row => ({
        name: String(row.feature || "Feature").replace(/^(numeric__|lithology__)/, "").replaceAll("_", " "),
        value: Number(row.importance)
      })).filter(row => Number.isFinite(row.value)).sort((a, b) => b.value - a.value);
      const max = Math.max(...rows.map(row => row.value), 1);
      const chart = document.createElement("section");
      chart.className = "rf-feature-importance";
      chart.innerHTML = `<h4>Random Forest susceptibility feature importance</h4>${rows.map(row => {
        const label = row.name.replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
        return `<div style="margin:6px 0;font-size:12px"><span>${label}: ${(row.value * 100).toFixed(1)}%</span><span style="display:block;height:7px;width:${Math.max(1, row.value / max * 100)}%;background:#1a73e8;border-radius:5px"></span></div>`;
      }).join("")}<small>Source: Member 2 susceptibility model's supplied feature importance.</small>`;
      previews.appendChild(chart);
    }

  } catch (err) {
    console.warn("Analytics fetch error:", err);
  }
}

window.SafeYatraDashboard = {
  loadAnalyticsAndHealth
};
