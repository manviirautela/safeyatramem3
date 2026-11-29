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

    // 1. Counter Cards
    const kmEl = document.getElementById("statMappedKm");
    if (kmEl) kmEl.textContent = data.total_road_km != null ? `${data.total_road_km} km` : "Data not available";

    const segEl = document.getElementById("statRoadSegments");
    if (segEl) segEl.textContent = data.road_segments != null ? `${data.road_segments}` : "Data not available";

    const lsEl = document.getElementById("statLandslides");
    if (lsEl) lsEl.textContent = data.landslide_zones != null ? data.landslide_zones : "Awaiting survey";

    const accEl = document.getElementById("statAccidents");
    if (accEl) accEl.textContent = data.accident_points != null ? data.accident_points : "Awaiting records";

    // 2. Data File Health List
    const healthUl = document.getElementById("fileHealthList");
    if (healthUl && data.data_files) {
      healthUl.innerHTML = "";
      
      const fileLabels = {
        "chamoli_boundary.geojson": "Chamoli Boundary (OSM Rel 374815)",
        "roads.geojson": "Chamoli Road Network (OSM 1,226 Ways)",
        "landslide_risk.geojson": "Landslide Susceptibility Points",
        "accident_risk.geojson": "Accident Blackspots Layer",
        "combined_risk.geojson": "Composite Risk Model Layer"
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

  } catch (err) {
    console.warn("Analytics fetch error:", err);
  }
}

window.SafeYatraDashboard = {
  loadAnalyticsAndHealth
};