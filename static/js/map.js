/**
 * Safe Yatra – map.js
 * Chamoli District GIS Interactive Map Controller
 * Displays verified OSM road network and authoritative Chamoli administrative boundary
 * Fully equipped for teammate GIS dataset integration:
 * - Independent map layer controls (Leaflet control + synced drawer toggles)
 * - Bottom-right collapsible risk classification legend
 * - Road-specific and hazard-specific rich interactive popups
 * - Robust missing-dataset handling
 */

"use strict";

const CHAMOLI_COORDS = [30.4088, 79.3185]; // Gopeshwar / Chamoli District HQ
const DEFAULT_ZOOM = 10;

// Global map instance & layers
let gMap = null;
let leafletLayerControl = null;
let documentedBlackspotCandidates = [];
let blackspotLayerMessage = "Officially documented blackspot sections. One approximate corridor is mapped; one lacks usable coordinates.";
let combinedRiskMessage = "Combined road risk is unavailable because no road-linked accident observations are supplied; Member 2 landslide exposure remains available.";

const mapLayers = {
  boundary: null,
  roads: null,
  exposure: null,
  ahp: null,
  rf: null,
  rfProbability: null,
  combined: null,
  landslides: null,
  accidents: null,
  searchMarker: null
};

// Risk color function (Standard 5-Tier GIS classification)
function getRiskColor(score) {
  if (score <= 20) return "#1b873f"; // Very Low (Green)
  if (score <= 40) return "#57bb8a"; // Low (Light Green)
  if (score <= 60) return "#f9ab00"; // Moderate (Yellow/Amber)
  if (score <= 80) return "#e37400"; // High (Orange)
  return "#d93025";                 // Very High (Red)
}

function getRiskCategory(score) {
  if (score <= 20) return "Very Low";
  if (score <= 40) return "Low";
  if (score <= 60) return "Moderate";
  if (score <= 80) return "High";
  return "Very High";
}

function escapePopupStr(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function initSafeYatraMap() {
  if (gMap) return;

  // Initialize Leaflet Map centered on Chamoli District
  gMap = L.map("map", {
    center: CHAMOLI_COORDS,
    zoom: DEFAULT_ZOOM,
    zoomControl: false, // Handled by custom floating zoom buttons
    attributionControl: true
  });

  // Base map: OpenStreetMap standard tiles
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors · Safe Yatra Chamoli'
  }).addTo(gMap);

  // Initialize Layer Groups
  mapLayers.boundary = L.layerGroup().addTo(gMap);
  mapLayers.roads = L.layerGroup().addTo(gMap);
  mapLayers.exposure = L.layerGroup();
  mapLayers.ahp = L.layerGroup();
  mapLayers.rf = L.layerGroup();
  mapLayers.rfProbability = L.layerGroup();
  mapLayers.combined = L.layerGroup();
  mapLayers.landslides = L.layerGroup();
  mapLayers.accidents = L.layerGroup();

  // Load GIS Datasets asynchronously
  loadBoundaryLayer();
  loadRoadsLayer();
  loadRoadExposureLayer();
  loadSusceptibilityLayers();
  loadCombinedRiskLayer();
  loadLandslidesLayer();
  loadAccidentsLayer();

  // 1. Independent Map Layer Control (Top Right of Map)
  const overlayMaps = {
    '<i class="fa-solid fa-draw-polygon" style="color:#673ab7;width:18px;"></i> Chamoli Boundary': mapLayers.boundary,
    '<i class="fa-solid fa-road" style="color:#1a73e8;width:18px;"></i> Roads Network (OSM)': mapLayers.roads,
    '<i class="fa-solid fa-mountain" style="color:#e37400;width:18px;"></i> Member 2 Road Exposure': mapLayers.exposure,
    '<i class="fa-solid fa-layer-group" style="color:#673ab7;width:18px;"></i> Member 1 AHP susceptibility': mapLayers.ahp,
    '<i class="fa-solid fa-tree" style="color:#00897b;width:18px;"></i> Member 2 RF susceptibility classes': mapLayers.rf,
    '<i class="fa-solid fa-chart-area" style="color:#d93025;width:18px;"></i> Member 2 RF susceptibility probability': mapLayers.rfProbability,
    '<i class="fa-solid fa-chart-line" style="color:#6c3483;width:18px;"></i> Combined Road Risk': mapLayers.combined,
    '<i class="fa-solid fa-mountain" style="color:#ea8600;width:18px;"></i> Landslide Zones': mapLayers.landslides,
    '<i class="fa-solid fa-triangle-exclamation" style="color:#b31412;width:18px;"></i> Accident Blackspots': mapLayers.accidents
  };
  leafletLayerControl = L.control.layers(null, overlayMaps, { position: "topright", collapsed: true }).addTo(gMap);

  // Two-way synchronization between Leaflet Layer Control and Side Panel Checkboxes
  gMap.on("overlayadd", (e) => {
    syncCheckboxWithLayer(e.layer, true);
    if (e.layer.getLayers().length === 0 && (e.layer === mapLayers.combined || e.layer === mapLayers.landslides || e.layer === mapLayers.accidents)) {
      if (e.layer === mapLayers.accidents) showBlackspotStatus();
      else if (e.layer === mapLayers.combined) showLayerUnavailableToast(combinedRiskMessage);
      else showLayerUnavailableToast("Historical landslide inventory is unavailable.");
    }
  });

  gMap.on("overlayremove", (e) => {
    syncCheckboxWithLayer(e.layer, false);
  });

  // 2. Floating Risk Legend Control (Bottom Right of Map)
  initMapRiskLegend();

  // Attach Floating Control Listeners
  document.getElementById("btnZoomIn").addEventListener("click", () => gMap.zoomIn());
  document.getElementById("btnZoomOut").addEventListener("click", () => gMap.zoomOut());
  document.getElementById("btnResetView").addEventListener("click", () => {
    gMap.flyTo(CHAMOLI_COORDS, DEFAULT_ZOOM, { duration: 1 });
  });
  document.getElementById("btnLocateMe").addEventListener("click", locateUser);

  // Bind Side Panel Layer Checkbox Toggles
  bindLayerToggle("chkLayerBoundary", mapLayers.boundary);
  bindLayerToggle("chkLayerRoads", mapLayers.roads);
  bindLayerToggle("chkLayerExposure", mapLayers.exposure);
  bindLayerToggle("chkLayerAHP", mapLayers.ahp);
  bindLayerToggle("chkLayerRF", mapLayers.rf);
  bindLayerToggle("chkLayerRFProbability", mapLayers.rfProbability);
  ["AHP", "RF", "RFProbability"].forEach((key) => {
    const control = document.getElementById(`opacity${key}`);
    if (control) control.addEventListener("input", () => {
      const layer = key === "AHP" ? mapLayers.ahp : key === "RF" ? mapLayers.rf : mapLayers.rfProbability;
      layer.eachLayer((item) => item.setOpacity(Number(control.value) / 100));
      const label = document.getElementById(`opacity${key}Value`);
      if (label) label.textContent = `${control.value}%`;
    });
  });
  bindLayerToggle("chkLayerCombined", mapLayers.combined, "Combined risk");
  bindLayerToggle("chkLayerLandslides", mapLayers.landslides, "Landslide");
  bindLayerToggle("chkLayerAccidents", mapLayers.accidents, "Accident");
}

function syncCheckboxWithLayer(layer, isChecked) {
  let chkId = null;
  if (layer === mapLayers.boundary) chkId = "chkLayerBoundary";
  else if (layer === mapLayers.roads) chkId = "chkLayerRoads";
  else if (layer === mapLayers.exposure) chkId = "chkLayerExposure";
  else if (layer === mapLayers.ahp) chkId = "chkLayerAHP";
  else if (layer === mapLayers.rf) chkId = "chkLayerRF";
  else if (layer === mapLayers.rfProbability) chkId = "chkLayerRFProbability";
  else if (layer === mapLayers.combined) chkId = "chkLayerCombined";
  else if (layer === mapLayers.landslides) chkId = "chkLayerLandslides";
  else if (layer === mapLayers.accidents) chkId = "chkLayerAccidents";

  if (chkId) {
    const el = document.getElementById(chkId);
    if (el && el.checked !== isChecked) {
      el.checked = isChecked;
    }
  }
}

function bindLayerToggle(elementId, layerGroup, layerName) {
  const el = document.getElementById(elementId);
  if (!el) return;
  el.addEventListener("change", (e) => {
    if (e.target.checked) {
      if (layerGroup.getLayers().length === 0 && layerName) {
        if (layerGroup === mapLayers.accidents) showBlackspotStatus();
        else if (layerGroup === mapLayers.combined) showLayerUnavailableToast(combinedRiskMessage);
        else showLayerUnavailableToast(`${layerName} dataset for Chamoli is awaiting verified field survey inputs.`);
      }
      if (!gMap.hasLayer(layerGroup)) {
        gMap.addLayer(layerGroup);
      }
    } else {
      if (gMap.hasLayer(layerGroup)) {
        gMap.removeLayer(layerGroup);
      }
    }
  });
}

function showLayerUnavailableToast(msg) {
  const pill = document.getElementById("demoPill");
  if (!pill) return;
  const original = pill.innerHTML;
  pill.innerHTML = `<i class="fa-solid fa-triangle-exclamation" style="color:#d93025;"></i> <span>${msg}</span>`;
  setTimeout(() => {
    pill.innerHTML = original;
  }, 4000);
}

// ── Floating On-Map Risk Legend Control ──────────────────────────────────────
function initMapRiskLegend() {
  const legendControl = L.control({ position: "bottomright" });
  legendControl.onAdd = function() {
    const div = L.DomUtil.create("div", "leaflet-risk-legend-box");
    div.innerHTML = `
      <div class="legend-header-bar" onclick="window.SafeYatraMap.toggleMapLegend()">
        <span class="legend-header-title"><i class="fa-solid fa-shield-halved" style="color:#1a73e8;margin-right:6px;"></i>Risk Scale</span>
        <i class="fa-solid fa-chevron-down legend-chevron" id="legendChevronIcon"></i>
      </div>
      <div class="legend-body-content" id="mapLegendContent">
        <div class="legend-tier-item"><span class="tier-color-dot" style="background:#1b873f;"></span><span class="tier-label">Very Low (0 – 20)</span></div>
        <div class="legend-tier-item"><span class="tier-color-dot" style="background:#57bb8a;"></span><span class="tier-label">Low (21 – 40)</span></div>
        <div class="legend-tier-item"><span class="tier-color-dot" style="background:#f9ab00;"></span><span class="tier-label">Moderate (41 – 60)</span></div>
        <div class="legend-tier-item"><span class="tier-color-dot" style="background:#e37400;"></span><span class="tier-label">High (61 – 80)</span></div>
        <div class="legend-tier-item"><span class="tier-color-dot" style="background:#d93025;"></span><span class="tier-label">Very High (81 – 100)</span></div>
        <div class="legend-subnote"><i class="fa-solid fa-circle-info"></i> Chamoli 5-Tier Standard</div>
      </div>
    `;
    L.DomEvent.disableClickPropagation(div);
    L.DomEvent.disableScrollPropagation(div);
    return div;
  };
  legendControl.addTo(gMap);
}

function toggleMapLegend() {
  const content = document.getElementById("mapLegendContent");
  const chevron = document.getElementById("legendChevronIcon");
  if (!content || !chevron) return;
  content.classList.toggle("collapsed");
  chevron.classList.toggle("collapsed");
}

// ── 1. Chamoli Boundary Polygon (OSM Relation 374815) ─────────────────────
async function loadBoundaryLayer() {
  try {
    const res = await fetch("/api/boundary");
    if (!res.ok) return;
    const data = await res.json();
    L.geoJSON(data, {
      style: {
        color: "#673ab7",
        weight: 2.5,
        dashArray: "6,6",
        fillColor: "#673ab7",
        fillOpacity: 0.03
      },
      onEachFeature: (feat, layer) => {
        layer.bindPopup(`
          <div class="safe-yatra-feature-popup" style="padding:10px 12px;">
            <div class="popup-header-row">
              <i class="fa-solid fa-draw-polygon popup-type-icon" style="color:#673ab7;"></i>
              <div>
                <h4 class="popup-title">Chamoli District</h4>
                <span class="popup-sub">Administrative Boundary</span>
              </div>
            </div>
            <p style="font-size:11px;color:#5f6368;margin:6px 0;">Official administrative territory of Chamoli District, Uttarakhand, India (OSM Relation 374815).</p>
          </div>
        `, { maxWidth: 280 });
      }
    }).addTo(mapLayers.boundary);
  } catch (err) {
    console.warn("Boundary layer error:", err);
  }
}

// ── 2. Genuine OpenStreetMap Chamoli Road Network ─────────────────────────
async function loadRoadsLayer() {
  try {
    const res = await fetch("/api/roads");
    if (!res.ok) return;
    const data = await res.json();
    if (data.status === "unavailable") return;

    L.geoJSON(data, {
      style: (feat) => {
        const type = feat.properties?.road_type;
        const isTrunk = type === "trunk" || type === "primary";
        return {
          color: isTrunk ? "#80868b" : "#bdc1c6",
          weight: isTrunk ? 2.0 : 1.2,
          opacity: isTrunk ? 0.6 : 0.4
        };
      },
      onEachFeature: (feat, layer) => {
        layer.on("click", (e) => {
          showRoadFeatureDetails(feat);
        });
        layer.bindPopup((e) => createRoadPopupHtml(feat, e.latlng), { maxWidth: 300, className: "safe-yatra-popup" });
      }
    }).addTo(mapLayers.roads);
  } catch (err) {
    console.warn("Roads layer error:", err);
  }
}

async function loadRoadExposureLayer() {
  try {
    const res = await fetch("/api/road-exposure");
    if (!res.ok) return;
    const data = await res.json();
    L.geoJSON(data, {
      style: (feat) => {
        const cls = feat.properties?.landslide_exposure || "";
        const color = /very high/i.test(cls) ? "#b31412" : /high/i.test(cls) ? "#e37400" : /moderate/i.test(cls) ? "#f9ab00" : /low/i.test(cls) ? "#57bb8a" : "#1b873f";
        return { color, weight: 3.5, opacity: 0.9 };
      },
      onEachFeature: (feat, layer) => {
        const p = feat.properties || {};
        const safe = (v) => escapePopupStr(v == null ? "Not reported" : v);
        layer.bindPopup(`<b>${safe(p.name || p.highway || "Road segment")}</b><br>Exposure: ${safe(p.landslide_exposure)}<br>Mean susceptibility class: ${safe(p.mean_susc)} / 5<br>High/very high pixels: ${safe(p.pct_high_vhigh)}%<br>Segment length: ${safe(p.length_m)} m<br><small>Member 2 overlay · OSM way ${safe(p.osm_id)}</small>`);
      }
    }).addTo(mapLayers.exposure);
  } catch (err) { console.warn("Road exposure layer error:", err); }
}

async function loadSusceptibilityLayers() {
  try {
    const response = await fetch("/static/data/susceptibility_rasters.json");
    if (!response.ok) throw new Error("Raster metadata is unavailable");
    const manifest = await response.json();
    const add = (group, filename, opacity) => {
      const meta = manifest[filename];
      if (!meta) return;
      const b = meta.leaflet_bounds;
      const image = L.imageOverlay(`/static/data/${filename}`, [[b.south, b.west], [b.north, b.east]], { opacity, interactive: true, alt: filename, className: "susceptibility-raster-overlay" });
      group.addLayer(image);
    };
    add(mapLayers.ahp, "ahp_susceptibility_classes.png", 0.8);
    add(mapLayers.rf, "rf_susceptibility_classes.png", 0.8);
    add(mapLayers.rfProbability, "rf_susceptibility_probability.png", 0.75);
  } catch (err) { console.error("Susceptibility raster layer load error:", err); }
}

// ── 3. Combined Multi-Criteria Road Risk Layer ─────────────────────────────
async function loadCombinedRiskLayer() {
  try {
    const res = await fetch("/api/combined-risk");
    const data = await res.json();
    combinedRiskMessage = data.message || combinedRiskMessage;
    if (data.status === "unavailable" || !data.features || data.features.length === 0) return;

    L.geoJSON(data, {
      style: (feat) => {
        const rawScore = feat.properties?.risk_score;
        if (rawScore === undefined || rawScore === null || Number.isNaN(Number(rawScore))) {
          return { color: "#6b7280", weight: 4, opacity: 0.75, dashArray: "5 5" };
        }
        let normScore = rawScore <= 1.0 && rawScore > 0 ? Math.round(rawScore * 100) : Math.round(rawScore);
        return {
          color: getRiskColor(normScore),
          weight: 4.5,
          opacity: 0.85
        };
      },
      onEachFeature: (feat, layer) => {
        layer.bindPopup((e) => createCombinedRiskPopupHtml(feat, e.latlng), { maxWidth: 300 });
      }
    }).addTo(mapLayers.combined);
  } catch (err) {
    console.warn("Combined risk layer error:", err);
  }
}

// ── 4. Landslide Hazard Zones & Points ─────────────────────────────────────
async function loadLandslidesLayer() {
  try {
    const res = await fetch("/api/landslide");
    if (!res.ok) return;
    const data = await res.json();
    if (data.status === "unavailable" || !data.features || data.features.length === 0) return;

    L.geoJSON(data, {
      pointToLayer: (feat, latlng) => L.circleMarker(latlng, {
        radius: 8,
        fillColor: "#ea8600",
        color: "#ffffff",
        weight: 2,
        fillOpacity: 0.95
      }),
      style: {
        fillColor: "#ea8600",
        fillOpacity: 0.35,
        color: "#ea8600",
        weight: 2
      },
      onEachFeature: (feat, layer) => {
        layer.bindPopup((e) => createLandslidePopupHtml(feat, e.latlng), { maxWidth: 300 });
      }
    }).addTo(mapLayers.landslides);
  } catch (err) {
    console.warn("Landslides layer error:", err);
  }
}

// ── 5. Accident Blackspots ─────────────────────────────────────────────────
async function loadAccidentsLayer() {
  try {
    const res = await fetch("/api/accidents");
    if (!res.ok) return;
    const data = await res.json();
    documentedBlackspotCandidates = data.documented_candidates || [];
    blackspotLayerMessage = data.message || blackspotLayerMessage;
    if (data.status === "unavailable" || !data.features || data.features.length === 0) return;

    L.geoJSON(data, {
      style: () => ({ color: "#b31412", weight: 7, opacity: 0.9, lineCap: "round" }),
      pointToLayer: (feat, latlng) => L.circleMarker(latlng, {
        radius: 8,
        fillColor: "#d93025",
        color: "#ffffff",
        weight: 2,
        fillOpacity: 0.95
      }),
      onEachFeature: (feat, layer) => {
        layer.bindPopup((e) => createAccidentPopupHtml(feat, e.latlng), { maxWidth: 300 });
      }
    }).addTo(mapLayers.accidents);
  } catch (err) {
    console.warn("Accidents layer error:", err);
  }
}

function showBlackspotStatus() {
  showLayerUnavailableToast(blackspotLayerMessage);
}

// ── Popup HTML Builders ───────────────────────────────────────────────────

function createRoadPopupHtml(feat, latlng) {
  const p = feat.properties || {};
  const roadName = p.road_name || (p.ref ? `Corridor ${p.ref}` : "Chamoli Highway Corridor");
  const roadType = p.road_type || "Road";
  const ref = p.ref ? `<span class="popup-chip">${escapePopupStr(p.ref)}</span>` : "";
  const osmId = p.osm_id ? `<span class="popup-chip">OSM: ${escapePopupStr(p.osm_id)}</span>` : "";
  
  let riskBadge = '';
  if (p.risk_score !== undefined && p.risk_score !== null && !isNaN(p.risk_score)) {
    const rawScore = Number(p.risk_score);
    const normScore = rawScore <= 1.0 && rawScore > 0 ? Math.round(rawScore * 100) : Math.round(rawScore);
    const cat = getRiskCategory(normScore);
    const col = getRiskColor(normScore);
    riskBadge = `<div class="popup-risk-badge" style="background:${col};"><i class="fa-solid fa-shield"></i> Risk: ${cat} (${normScore}/100)</div>`;
  } else {
    riskBadge = `<div class="popup-risk-badge pending"><i class="fa-solid fa-clock-rotate-left"></i> Risk: Survey Pending</div>`;
  }

  const landslideInfo = p.landslide_susceptibility 
    ? escapePopupStr(p.landslide_susceptibility) 
    : (p.hazard_level ? escapePopupStr(p.hazard_level) : "Not Surveyed (Survey Pending)");
  
  const accidentInfo = p.accident_count !== undefined 
    ? `${p.accident_count} recorded incident(s)` 
    : (p.blackspot_rating ? escapePopupStr(p.blackspot_rating) : "No incidents in active registry");

  const lat = latlng ? latlng.lat.toFixed(5) : "";
  const lon = latlng ? latlng.lng.toFixed(5) : "";
  const coordHtml = lat && lon ? `<div class="popup-coord-row"><i class="fa-solid fa-crosshairs"></i> ${lat}, ${lon}</div>` : "";
  const safeName = escapePopupStr(roadName).replace(/'/g, "\\'");

  return `
    <div class="safe-yatra-feature-popup">
      <div class="popup-header-row">
        <i class="fa-solid fa-road popup-type-icon" style="color:#1a73e8;"></i>
        <div class="popup-header-text">
          <h4 class="popup-title">${escapePopupStr(roadName)}</h4>
          <span class="popup-sub">${escapePopupStr(roadType)}</span>
        </div>
      </div>
      ${riskBadge}
      <div class="popup-meta-grid">
        <div class="popup-meta-row">
          <span class="popup-meta-label"><i class="fa-solid fa-mountain" style="color:#ea8600;"></i> Landslide:</span>
          <span class="popup-meta-val">${landslideInfo}</span>
        </div>
        <div class="popup-meta-row">
          <span class="popup-meta-label"><i class="fa-solid fa-triangle-exclamation" style="color:#d93025;"></i> Blackspot:</span>
          <span class="popup-meta-val">${accidentInfo}</span>
        </div>
      </div>
      <div class="popup-chips-row">${ref}${osmId}</div>
      ${coordHtml}
      <div class="popup-actions-row">
        <button class="popup-action-btn" onclick="window.SafeYatraMap.routeFromHere(${lat}, ${lon}, '${safeName}')">
          <i class="fa-solid fa-circle-dot" style="color:#1a73e8;"></i> Start
        </button>
        <button class="popup-action-btn" onclick="window.SafeYatraMap.routeToHere(${lat}, ${lon}, '${safeName}')">
          <i class="fa-solid fa-location-dot" style="color:#d93025;"></i> Dest
        </button>
      </div>
    </div>
  `;
}

function createLandslidePopupHtml(feat, latlng) {
  const p = feat.properties || {};
  const name = p.landslide_name || p.name || p.zone_name || p.location || `Historical landslide record ${p.source_fid ?? ""}`;
  const lat = latlng ? latlng.lat.toFixed(5) : "";
  const lon = latlng ? latlng.lng.toFixed(5) : "";
  const safeName = escapePopupStr(name).replace(/'/g, "\\'");
  const details = [
    ["Inventory area", p.area_m2 != null ? `${Number(p.area_m2).toLocaleString()} m²` : null],
    ["Lithology", p.lithology],
    ["Land cover", p.land_cover],
    ["Recorded trigger", p.triggered_by],
    ["Nearby feature", p.near_to],
    ["Fault", p.fault]
  ].filter(([, value]) => value != null && value !== "");

  return `
    <div class="safe-yatra-feature-popup">
      <div class="popup-header-row">
        <i class="fa-solid fa-mountain popup-type-icon" style="color:#ea8600;"></i>
        <div class="popup-header-text">
          <h4 class="popup-title">${escapePopupStr(name)}</h4>
          <span class="popup-sub">Historical landslide inventory · Member 1</span>
        </div>
      </div>
      <div class="popup-meta-grid">${details.map(([label, value]) => `<div class="popup-meta-row"><span class="popup-meta-label">${escapePopupStr(label)}:</span><span class="popup-meta-val">${escapePopupStr(value)}</span></div>`).join("")}</div>
      ${lat && lon ? `<div class="popup-coord-row"><i class="fa-solid fa-crosshairs"></i> ${lat}, ${lon}</div>` : ""}
      <div class="popup-actions-row">
        <button class="popup-action-btn" onclick="window.SafeYatraMap.routeFromHere(${lat}, ${lon}, '${safeName}')">
          <i class="fa-solid fa-circle-dot" style="color:#1a73e8;"></i> Start
        </button>
        <button class="popup-action-btn" onclick="window.SafeYatraMap.routeToHere(${lat}, ${lon}, '${safeName}')">
          <i class="fa-solid fa-location-dot" style="color:#d93025;"></i> Dest
        </button>
      </div>
    </div>
  `;
}

function createAccidentPopupHtml(feat, latlng) {
  const p = feat.properties || {};
  const name = p.name || p.location || p.blackspot_name || "Accident Blackspot";
  const geometryStatus = p.geometry_status === "approximate_chainage_on_OSM_route" ? "Approximate chainage corridor" : "Officially identified section";
  const incidents = p.accident_count == null ? "Not supplied (section record, not crash-level data)" : `${p.accident_count} recorded incidents`;
  const roadDefect = p.hazard_description || "Not specified in source record";
  const lat = latlng ? latlng.lat.toFixed(5) : "";
  const lon = latlng ? latlng.lng.toFixed(5) : "";
  const safeName = escapePopupStr(name).replace(/'/g, "\\'");

  return `
    <div class="safe-yatra-feature-popup">
      <div class="popup-header-row">
        <i class="fa-solid fa-triangle-exclamation popup-type-icon" style="color:#d93025;"></i>
        <div class="popup-header-text">
          <h4 class="popup-title">${escapePopupStr(name)}</h4>
          <span class="popup-sub">Officially identified road section</span>
        </div>
      </div>
      <div class="popup-risk-badge" style="background:#d93025;">
        <i class="fa-solid fa-circle-exclamation"></i> ${escapePopupStr(geometryStatus)}
      </div>
      <div class="popup-meta-grid">
        <div class="popup-meta-row">
          <span class="popup-meta-label">Accident count:</span>
          <span class="popup-meta-val">${escapePopupStr(String(incidents))}</span>
        </div>
        <div class="popup-meta-row">
          <span class="popup-meta-label">PWD chainage:</span>
          <span class="popup-meta-val">${escapePopupStr(String(p.chainage_km || "Not supplied"))} km</span>
        </div>
        <div class="popup-meta-row">
          <span class="popup-meta-label">Source period:</span>
          <span class="popup-meta-val">${escapePopupStr(p.source_years || "See cited PWD report")}</span>
        </div>
        <div class="popup-meta-row">
          <span class="popup-meta-label">Identified Factor:</span>
          <span class="popup-meta-val">${escapePopupStr(roadDefect)}</span>
        </div>
      </div>
      <small>Approximate map alignment along OSM road geometry; not a surveyed crash coordinate.</small>
      ${p.source_url ? `<div><a href="${escapePopupStr(p.source_url)}" target="_blank" rel="noopener">Open Uttarakhand PWD source</a></div>` : ""}
      ${lat && lon ? `<div class="popup-coord-row"><i class="fa-solid fa-crosshairs"></i> ${lat}, ${lon}</div>` : ""}
      <div class="popup-actions-row">
        <button class="popup-action-btn" onclick="window.SafeYatraMap.routeFromHere(${lat}, ${lon}, '${safeName}')">
          <i class="fa-solid fa-circle-dot" style="color:#1a73e8;"></i> Start
        </button>
        <button class="popup-action-btn" onclick="window.SafeYatraMap.routeToHere(${lat}, ${lon}, '${safeName}')">
          <i class="fa-solid fa-location-dot" style="color:#d93025;"></i> Dest
        </button>
      </div>
    </div>
  `;
}

function createCombinedRiskPopupHtml(feat, latlng) {
  const p = feat.properties || {};
  const corridor = p.road_name || p.corridor || "Chamoli Road Segment";
  const hasScore = p.risk_score !== undefined && p.risk_score !== null && !Number.isNaN(Number(p.risk_score));
  const rawScore = hasScore ? Number(p.risk_score) : null;
  const normScore = hasScore ? (rawScore <= 1.0 && rawScore > 0 ? Math.round(rawScore * 100) : Math.round(rawScore)) : null;
  const cat = hasScore ? getRiskCategory(normScore) : "Unavailable";
  const col = hasScore ? getRiskColor(normScore) : "#6b7280";
  const modelNote = p.factors || p.methodology || "No validated combined-risk method or source attributes supplied";
  const lat = latlng ? latlng.lat.toFixed(5) : "";
  const lon = latlng ? latlng.lng.toFixed(5) : "";
  const safeName = escapePopupStr(corridor).replace(/'/g, "\\'");

  return `
    <div class="safe-yatra-feature-popup">
      <div class="popup-header-row">
        <i class="fa-solid fa-chart-line popup-type-icon" style="color:#6c3483;"></i>
        <div class="popup-header-text">
          <h4 class="popup-title">${escapePopupStr(corridor)}</h4>
          <span class="popup-sub">Multi-Criteria Road Risk Index</span>
        </div>
      </div>
      <div class="popup-risk-badge" style="background:${col};">
        <i class="fa-solid fa-shield-halved"></i> ${hasScore ? `Risk Score: ${normScore} / 100 (${cat})` : "Combined risk score unavailable"}
      </div>
      <div class="popup-meta-grid">
        <div class="popup-meta-row">
          <span class="popup-meta-label">Evaluation:</span>
          <span class="popup-meta-val">${escapePopupStr(modelNote)}</span>
        </div>
      </div>
      ${lat && lon ? `<div class="popup-coord-row"><i class="fa-solid fa-crosshairs"></i> ${lat}, ${lon}</div>` : ""}
      <div class="popup-actions-row">
        <button class="popup-action-btn" onclick="window.SafeYatraMap.routeFromHere(${lat}, ${lon}, '${safeName}')">
          <i class="fa-solid fa-circle-dot" style="color:#1a73e8;"></i> Start
        </button>
        <button class="popup-action-btn" onclick="window.SafeYatraMap.routeToHere(${lat}, ${lon}, '${safeName}')">
          <i class="fa-solid fa-location-dot" style="color:#d93025;"></i> Dest
        </button>
      </div>
    </div>
  `;
}

// ── Routing from Popup Actions ─────────────────────────────────────────────

function routeFromHere(lat, lon, name) {
  if (window.SafeYatraRoute && window.SafeYatraRoute.setCoordinate) {
    window.SafeYatraRoute.setCoordinate("source", lat, lon, name);
    if (window.SafeYatraMain && window.SafeYatraMain.openPanelTab) {
      window.SafeYatraMain.openPanelTab("tab-directions");
    }
  }
}

function routeToHere(lat, lon, name) {
  if (window.SafeYatraRoute && window.SafeYatraRoute.setCoordinate) {
    window.SafeYatraRoute.setCoordinate("dest", lat, lon, name);
    if (window.SafeYatraMain && window.SafeYatraMain.openPanelTab) {
      window.SafeYatraMain.openPanelTab("tab-directions");
    }
  }
}

// ── Interactive Place Detail Card ──────────────────────────────────────────

function showRoadFeatureDetails(feat) {
  const p = feat.properties || {};
  const coords = feat.geometry.coordinates;
  const midIdx = Math.floor(coords.length / 2);
  const midPt = coords[midIdx];

  displayPlaceDetailCard({
    icon: "fa-road",
    iconColor: "#1a73e8",
    title: p.road_name || "Chamoli Highway Corridor",
    subtitle: `${p.ref ? p.ref + ' · ' : ''}${p.road_type || "Road"} · OSM ID: ${p.osm_id || "N/A"}`,
    chips: [
      `<span class="metric-chip"><i class="fa-solid fa-map"></i> OpenStreetMap Verified</span>`,
      `<span class="metric-chip"><i class="fa-solid fa-layer-group"></i> Type: ${p.road_type || "Road"}</span>`
    ],
    description: `Real road corridor in Chamoli District. Mapped with authentic OpenStreetMap geometries for accurate network routing.`,
    lat: midPt[1],
    lon: midPt[0]
  });
}

let currentSelectedPlace = null;

function displayPlaceDetailCard(data) {
  currentSelectedPlace = data;
  const card = document.getElementById("placeDetailCard");
  if (!card) return;

  const iconBadge = document.getElementById("detailIconBadge");
  iconBadge.innerHTML = `<i class="fa-solid ${data.icon}"></i>`;
  iconBadge.style.color = data.iconColor;

  document.getElementById("detailTitle").textContent = data.title;
  document.getElementById("detailSubtitle").textContent = data.subtitle;

  let chipsHtml = data.chips ? data.chips.join("") : "";
  if (data.in_chamoli === false) {
    chipsHtml = `<span class="metric-chip" style="background:#fce8e6;color:#c5221f;border-color:#f5c2c7;"><i class="fa-solid fa-triangle-exclamation"></i> Outside Chamoli District</span>` + chipsHtml;
  }
  document.getElementById("detailChips").innerHTML = chipsHtml;
  document.getElementById("detailDescription").textContent = data.description;

  card.classList.remove("hidden");
}

function hidePlaceDetailCard() {
  const card = document.getElementById("placeDetailCard");
  if (card) card.classList.add("hidden");
  currentSelectedPlace = null;
}

function locateUser() {
  if (!navigator.geolocation) {
    alert("Geolocation is not supported by your browser.");
    return;
  }
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      const { latitude, longitude } = pos.coords;
      gMap.flyTo([latitude, longitude], 14);
      L.circleMarker([latitude, longitude], {
        radius: 8,
        fillColor: "#1a73e8",
        color: "#ffffff",
        weight: 3,
        fillOpacity: 1
      }).addTo(gMap).bindPopup("Your Location").openPopup();
    },
    (err) => {
      console.warn("Geolocation error:", err.message);
      alert("Unable to retrieve location. Please check browser permissions.");
    }
  );
}

window.SafeYatraMap = {
  initSafeYatraMap,
  gMap: () => gMap,
  displayPlaceDetailCard,
  hidePlaceDetailCard,
  getCurrentPlace: () => currentSelectedPlace,
  getRiskColor,
  getRiskCategory,
  toggleMapLegend,
  routeFromHere,
  routeToHere,
  CHAMOLI_COORDS
};
