/**
 * Safe Yatra – route.js
 * Chamoli District Directions & Network Routing Module
 * Features:
 * - Dynamic geocoding autocomplete with clean, non-duplicated place names
 * - Popups displaying role, place name, administrative context, and exact coordinates
 * - Real OpenStreetMap road network Dijkstra pathfinding
 * - Renders ONLY the selected route in one clear prominent blue line
 * - Alternative routes rendered separately upon selection (no overlapping duplicate layers)
 * - Strict validation checks: "Verified Road Network (OSM)" or "OpenStreetMap road-network route"
 * - No invented travel times or fake risk scores
 * - Turn-by-turn road corridor breakdown with exact geometry distances
 */

"use strict";

const RouteManager = {
  sourceCoords: null, // { lat, lon, label, meta }
  destCoords: null,   // { lat, lon, label, meta }
  pickingTarget: null, // "source" | "dest" | null
  
  // Layer instances on map
  sourceMarker: null,
  destMarker: null,
  routeLayers: {},
  activeRouteLayer: null,
  
  // Route data response cache
  cachedRoutes: null,
  saveContext: null,
  activeRouteType: "shortest",
  responseKey: null,
  requestKey: null,
  requestController: null,
  requestSequence: 0,
  autoCalculateTimer: null,
  suspendAutoCalculate: false,
  busyRetryCount: 0
};

let sourceDebounceTimer = null;
let destDebounceTimer = null;

function escapeHtml(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function initRouteManager() {
  const map = window.SafeYatraMap.gMap();

  // Swap Locations Button
  document.getElementById("btnSwapLocations").addEventListener("click", swapSourceDest);

  // Pick on Map Buttons
  document.getElementById("btnPickSourceOnMap").addEventListener("click", () => startMapPicking("source"));
  document.getElementById("btnPickDestOnMap").addEventListener("click", () => startMapPicking("dest"));
  document.getElementById("btnCancelMapPick").addEventListener("click", cancelMapPicking);

  // Setup Autocomplete & Clear buttons for Waypoint inputs
  setupWaypointAutocomplete("source");
  setupWaypointAutocomplete("dest");

  // Lambda Slider
  const slider = document.getElementById("routeLambdaSlider");
  const display = document.getElementById("lambdaValDisplay");
  slider.addEventListener("input", (e) => {
    display.textContent = e.target.value;
    invalidateRouteResults();
    scheduleRouteCalculation();
  });

  // Calculate Routes Button
  document.getElementById("btnCalculateRoutes").addEventListener("click", calculateRoutes);
  document.getElementById("btnRetryRoute").addEventListener("click", calculateRoutes);

  // Clear Route Button
  document.getElementById("btnClearRoute").addEventListener("click", resetRouteFinder);

  // Map Click Handler for Coordinate Picking with REVERSE GEOCODING
  map.on("click", async (e) => {
    if (!RouteManager.pickingTarget) return;
    const target = RouteManager.pickingTarget;
    const { lat, lng } = e.latlng;
    cancelMapPicking();

    const tempCoordStr = `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
    setCoordinate(target, lat, lng, `Locating: ${tempCoordStr}...`);

    try {
      const res = await fetch(`/api/reverse-geocode?lat=${lat}&lon=${lng}`);
      if (res.ok) {
        const data = await res.json();
        const readable = data.readable_label || data.name || `Location (${tempCoordStr})`;
        setCoordinate(target, lat, lng, readable, data);
      } else {
        setCoordinate(target, lat, lng, `Location (${tempCoordStr})`);
      }
    } catch (err) {
      setCoordinate(target, lat, lng, `Location (${tempCoordStr})`);
    }
  });

  // Global click listener to close waypoint autocomplete dropdowns when clicking outside
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#tab-directions")) {
      document.getElementById("sourceAutocompleteDropdown")?.classList.add("hidden");
      document.getElementById("destAutocompleteDropdown")?.classList.add("hidden");
    } else {
      if (!e.target.closest(".waypoint-group:first-child")) {
        document.getElementById("sourceAutocompleteDropdown")?.classList.add("hidden");
      }
      if (!e.target.closest(".waypoint-group:last-child")) {
        document.getElementById("destAutocompleteDropdown")?.classList.add("hidden");
      }
    }
  });

  // Route Alternative Selection Click Events
  document.getElementById("cardRouteShortest").addEventListener("click", () => switchActiveRoute("shortest"));
  document.getElementById("cardRouteSafest").addEventListener("click", () => switchActiveRoute("alternative"));
  [["cardRouteShortest", "shortest"], ["cardRouteSafest", "alternative"]].forEach(([id, type]) => {
    document.getElementById(id).addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        switchActiveRoute(type);
      }
    });
  });

  // Detail Card Action Buttons (from search place card)
  document.getElementById("btnDirectionsToHere").addEventListener("click", () => {
    const place = window.SafeYatraMap.getCurrentPlace();
    if (!place) return;
    setCoordinate("dest", place.lat, place.lon, place.title);
    window.SafeYatraMain.openPanelTab("tab-directions");
  });

  document.getElementById("btnDirectionsFromHere").addEventListener("click", () => {
    const place = window.SafeYatraMap.getCurrentPlace();
    if (!place) return;
    setCoordinate("source", place.lat, place.lon, place.title);
    window.SafeYatraMain.openPanelTab("tab-directions");
  });
}

function setupWaypointAutocomplete(target) {
  const isSource = target === "source";
  const input = document.getElementById(isSource ? "routeSourceInput" : "routeDestInput");
  const clearBtn = document.getElementById(isSource ? "btnClearSource" : "btnClearDest");
  const dropdown = document.getElementById(isSource ? "sourceAutocompleteDropdown" : "destAutocompleteDropdown");

  // Typing listener
  input.addEventListener("input", (e) => {
    const val = e.target.value.trim();
    const selected = isSource ? RouteManager.sourceCoords : RouteManager.destCoords;
    if (selected && val !== selected.label) {
      clearWaypointCoordinate(target);
    }
    if (val.length > 0) {
      clearBtn.classList.remove("hidden");
    } else {
      clearBtn.classList.add("hidden");
      dropdown.classList.add("hidden");
      return;
    }

    // Check if input is a direct coordinate: "lat, lon"
    const coordMatch = val.match(/^([-+]?\d{1,2}(?:\.\d+)?)[,\s]+([-+]?\d{1,3}(?:\.\d+)?)$/);
    if (coordMatch) {
      const lat = parseFloat(coordMatch[1]);
      const lon = parseFloat(coordMatch[2]);
      if (!isNaN(lat) && !isNaN(lon)) {
        dropdown.classList.add("hidden");
        setCoordinate(target, lat, lon, `Coordinates ${lat.toFixed(5)}, ${lon.toFixed(5)}`);
        return;
      }
    }

    // Debounced geocoding search
    if (isSource) {
      clearTimeout(sourceDebounceTimer);
      sourceDebounceTimer = setTimeout(() => fetchWaypointSuggestions("source", val), 250);
    } else {
      clearTimeout(destDebounceTimer);
      destDebounceTimer = setTimeout(() => fetchWaypointSuggestions("dest", val), 250);
    }
  });

  // Clear button handler
  clearBtn.addEventListener("click", () => {
    resetWaypoint(target);
  });

  // Enter key selection
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      const firstItem = dropdown.querySelector(".waypoint-sugg-item");
      if (firstItem && !dropdown.classList.contains("hidden")) {
        firstItem.click();
      }
    }
  });
}

async function fetchWaypointSuggestions(target, query) {
  const isSource = target === "source";
  const dropdown = document.getElementById(isSource ? "sourceAutocompleteDropdown" : "destAutocompleteDropdown");
  const list = document.getElementById(isSource ? "sourceSuggestionsList" : "destSuggestionsList");

  try {
    const res = await fetch(`/api/search?q=${encodeURIComponent(query)}`);
    if (!res.ok) throw new Error("Search failed");
    const results = await res.json();

    if (!Array.isArray(results) || results.length === 0) {
      list.innerHTML = `<li style="padding:10px 12px;font-size:12px;color:#5f6368;"><i class="fa-solid fa-circle-question" style="margin-right:6px;"></i>No matching places found in Chamoli District.</li>`;
      dropdown.classList.remove("hidden");
      return;
    }

    list.innerHTML = results.map(item => {
      const isChamoli = item.in_chamoli !== false;
      const cleanLabel = item.clean_label || item.name;

      // Subtitle with non-duplicated administrative hierarchy
      const subParts = [item.village_town, item.tehsil, item.district, item.state].filter(Boolean);
      const cleanSubParts = subParts.filter(p => !item.name.toLowerCase().includes(p.toLowerCase()));
      const subtitle = cleanSubParts.length > 0 ? cleanSubParts.join(", ") : (item.district || "Chamoli, Uttarakhand");

      const badgeHtml = isChamoli
        ? `<span class="waypoint-sugg-badge in-chamoli"><i class="fa-solid fa-check"></i> Chamoli</span>`
        : `<span class="waypoint-sugg-badge outside-chamoli"><i class="fa-solid fa-triangle-exclamation"></i> Outside</span>`;

      return `
        <li class="waypoint-sugg-item"
            data-lat="${item.lat}"
            data-lon="${item.lon}"
            data-name="${escapeHtml(cleanLabel)}"
            data-shortname="${escapeHtml(item.name)}"
            data-tehsil="${escapeHtml(item.tehsil || '')}"
            data-village="${escapeHtml(item.village_town || '')}"
            data-district="${escapeHtml(item.district || 'Chamoli')}"
            data-state="${escapeHtml(item.state || 'Uttarakhand')}">
          <i class="fa-solid fa-location-dot waypoint-sugg-icon" style="color:${isChamoli ? '#1a73e8' : '#ea4335'};"></i>
          <div class="waypoint-sugg-content">
            <div class="waypoint-sugg-title-row">
              <span class="waypoint-sugg-name">${escapeHtml(item.name)}</span>
              ${badgeHtml}
            </div>
            <div class="waypoint-sugg-sub">${escapeHtml(subtitle)}</div>
          </div>
        </li>
      `;
    }).join("");

    dropdown.classList.remove("hidden");

    // Suggestion click listener
    list.querySelectorAll(".waypoint-sugg-item").forEach(el => {
      el.addEventListener("click", () => {
        const lat = parseFloat(el.dataset.lat);
        const lon = parseFloat(el.dataset.lon);
        const name = el.dataset.name;
        if (isNaN(lat) || isNaN(lon)) return;

        const meta = {
          name: el.dataset.shortname,
          village_town: el.dataset.village,
          tehsil: el.dataset.tehsil,
          district: el.dataset.district,
          state: el.dataset.state
        };

        setCoordinate(target, lat, lon, name, meta);
        dropdown.classList.add("hidden");
      });
    });

  } catch (err) {
    console.warn("Waypoint autocomplete error:", err);
  }
}

function startMapPicking(target) {
  RouteManager.pickingTarget = target;
  const indicator = document.getElementById("mapPickIndicator");
  const text = document.getElementById("mapPickInstructionText");
  text.textContent = target === "source" 
    ? "Click anywhere on the map to set Starting Point (A)"
    : "Click anywhere on the map to set Destination (B)";
  indicator.classList.remove("hidden");
  document.getElementById("map").style.cursor = "crosshair";
}

function cancelMapPicking() {
  RouteManager.pickingTarget = null;
  document.getElementById("mapPickIndicator").classList.add("hidden");
  document.getElementById("map").style.cursor = "";
}

function setCoordinate(target, lat, lon, label, meta) {
  const map = window.SafeYatraMap.gMap();
  const isSource = target === "source";
  const inputId = isSource ? "routeSourceInput" : "routeDestInput";
  const clearBtnId = isSource ? "btnClearSource" : "btnClearDest";

  const prior = isSource ? RouteManager.sourceCoords : RouteManager.destCoords;
  const changed = !prior || prior.lat !== lat || prior.lon !== lon || prior.label !== label;
  if (changed) invalidateRouteResults();
  document.getElementById(inputId).value = label;
  document.getElementById(clearBtnId).classList.remove("hidden");

  const pinColor = isSource ? "#1a73e8" : "#d93025";
  const pinLetter = isSource ? "A" : "B";
  const pinTitle = isSource ? "Starting Point (A)" : "Destination (B)";

  // Clean location hierarchy for popup
  let adminDetails = "";
  if (meta) {
    const parts = [meta.village_town, meta.tehsil, meta.district, meta.state].filter(Boolean);
    const uniqueParts = parts.filter(p => !label.toLowerCase().includes(p.toLowerCase()));
    if (uniqueParts.length > 0) {
      adminDetails = `<div style="font-size:11px;color:#5f6368;margin-bottom:3px;">${escapeHtml(uniqueParts.join(", "))}</div>`;
    }
  }

  const popupContent = `
    <div style="font-family:Roboto,sans-serif;font-size:12px;min-width:200px;line-height:1.4;">
      <div style="font-weight:700;color:${pinColor};margin-bottom:4px;display:flex;align-items:center;gap:6px;">
        <span style="background:${pinColor};color:#fff;border-radius:50%;width:18px;height:18px;display:inline-flex;align-items:center;justify-content:center;font-size:10px;font-weight:bold;">${pinLetter}</span>
        ${pinTitle}
      </div>
      <div style="font-size:13px;font-weight:600;color:#202124;margin-bottom:2px;">${escapeHtml(label)}</div>
      ${adminDetails}
      <div style="font-size:11px;color:#1a73e8;background:#e8f0fe;padding:2px 6px;border-radius:4px;display:inline-block;margin-top:2px;font-weight:500;">
        <i class="fa-solid fa-crosshairs"></i> ${lat.toFixed(5)}°N, ${lon.toFixed(5)}°E
      </div>
    </div>
  `;

  if (isSource) {
    RouteManager.sourceCoords = { lat, lon, label, meta };
    if (RouteManager.sourceMarker) map.removeLayer(RouteManager.sourceMarker);
    RouteManager.sourceMarker = L.marker([lat, lon], {
      icon: L.divIcon({
        html: `<div style="background:#1a73e8;width:26px;height:26px;border-radius:50%;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.35);display:flex;align-items:center;justify-content:center;color:#fff;font-size:12px;font-weight:bold;">A</div>`,
        className: "",
        iconSize: [26, 26],
        iconAnchor: [13, 13],
        popupAnchor: [0, -14]
      })
    }).bindPopup(popupContent).addTo(map);
    RouteManager.sourceMarker.openPopup();
  } else {
    RouteManager.destCoords = { lat, lon, label, meta };
    if (RouteManager.destMarker) map.removeLayer(RouteManager.destMarker);
    RouteManager.destMarker = L.marker([lat, lon], {
      icon: L.divIcon({
        html: `<div style="background:#d93025;width:26px;height:26px;border-radius:50%;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.35);display:flex;align-items:center;justify-content:center;color:#fff;font-size:12px;font-weight:bold;">B</div>`,
        className: "",
        iconSize: [26, 26],
        iconAnchor: [13, 13],
        popupAnchor: [0, -14]
      })
    }).bindPopup(popupContent).addTo(map);
    RouteManager.destMarker.openPopup();
  }
  if (changed && !RouteManager.suspendAutoCalculate) scheduleRouteCalculation();
}

function clearWaypointCoordinate(target) {
  const map = window.SafeYatraMap.gMap();
  const isSource = target === "source";
  if (isSource) {
    RouteManager.sourceCoords = null;
    if (RouteManager.sourceMarker) map.removeLayer(RouteManager.sourceMarker);
    RouteManager.sourceMarker = null;
  } else {
    RouteManager.destCoords = null;
    if (RouteManager.destMarker) map.removeLayer(RouteManager.destMarker);
    RouteManager.destMarker = null;
  }
  invalidateRouteResults();
}

function invalidateRouteResults() {
  clearTimeout(RouteManager.autoCalculateTimer);
  RouteManager.requestSequence += 1;
  RouteManager.requestController?.abort();
  RouteManager.requestController = null;
  RouteManager.requestKey = null;
  RouteManager.responseKey = null;
  RouteManager.cachedRoutes = null;
  RouteManager.saveContext = null;
  const map = window.SafeYatraMap.gMap();
  Object.values(RouteManager.routeLayers).forEach(layer => map.removeLayer(layer));
  RouteManager.routeLayers = {};
  RouteManager.activeRouteLayer = null;
  document.getElementById("routeResultsContainer").classList.add("hidden");
  document.getElementById("boundaryWarningBanner").classList.add("hidden");
  const calculateButton = document.getElementById("btnCalculateRoutes");
  calculateButton.disabled = false;
  calculateButton.innerHTML = `<i class="fa-solid fa-route"></i> Calculate Route`;
  setRouteFeedback("", "info", false);
}

function scheduleRouteCalculation(delay = 350) {
  if (RouteManager.suspendAutoCalculate) return;
  clearTimeout(RouteManager.autoCalculateTimer);
  if (!RouteManager.sourceCoords || !RouteManager.destCoords) return;
  RouteManager.autoCalculateTimer = setTimeout(() => calculateRoutes(), delay);
}

function resetWaypoint(target) {
  const map = window.SafeYatraMap.gMap();
  const isSource = target === "source";
  if (isSource) {
    RouteManager.sourceCoords = null;
    document.getElementById("routeSourceInput").value = "";
    document.getElementById("btnClearSource").classList.add("hidden");
    document.getElementById("sourceAutocompleteDropdown").classList.add("hidden");
    if (RouteManager.sourceMarker) {
      map.removeLayer(RouteManager.sourceMarker);
      RouteManager.sourceMarker = null;
    }
  } else {
    RouteManager.destCoords = null;
    document.getElementById("routeDestInput").value = "";
    document.getElementById("btnClearDest").classList.add("hidden");
    document.getElementById("destAutocompleteDropdown").classList.add("hidden");
    if (RouteManager.destMarker) {
      map.removeLayer(RouteManager.destMarker);
      RouteManager.destMarker = null;
    }
  }

  invalidateRouteResults();
}

function swapSourceDest() {
  const src = RouteManager.sourceCoords;
  const dst = RouteManager.destCoords;
  const srcLabel = document.getElementById("routeSourceInput").value;
  const dstLabel = document.getElementById("routeDestInput").value;

  if (src && dst) {
    RouteManager.suspendAutoCalculate = true;
    setCoordinate("source", dst.lat, dst.lon, dstLabel, dst.meta);
    setCoordinate("dest", src.lat, src.lon, srcLabel, src.meta);
    RouteManager.suspendAutoCalculate = false;
    scheduleRouteCalculation(0);
  } else if (src && !dst) {
    setCoordinate("dest", src.lat, src.lon, srcLabel, src.meta);
    resetWaypoint("source");
  } else if (!src && dst) {
    setCoordinate("source", dst.lat, dst.lon, dstLabel, dst.meta);
    resetWaypoint("dest");
  }
}

async function calculateRoutes() {
  if (!RouteManager.sourceCoords || !RouteManager.destCoords) {
    setRouteFeedback("Choose a valid starting point and destination in Chamoli District.", "warning", false);
    return;
  }

  const btn = document.getElementById("btnCalculateRoutes");
  const lambdaVal = parseFloat(document.getElementById("routeLambdaSlider").value) || 0.5;
  const payload = {
    source_lat: RouteManager.sourceCoords.lat,
    source_lon: RouteManager.sourceCoords.lon,
    dest_lat: RouteManager.destCoords.lat,
    dest_lon: RouteManager.destCoords.lon,
    source_label: document.getElementById("routeSourceInput").value.trim(),
    destination_label: document.getElementById("routeDestInput").value.trim(),
    lambda: lambdaVal
  };
  const key = JSON.stringify(payload);
  if (RouteManager.responseKey === key && RouteManager.cachedRoutes) {
    switchActiveRoute(RouteManager.activeRouteType || "shortest");
    return;
  }
  if (RouteManager.requestKey === key && RouteManager.requestController) return;

  RouteManager.requestController?.abort("superseded");
  const controller = new AbortController();
  RouteManager.requestController = controller;
  RouteManager.requestKey = key;
  const sequence = ++RouteManager.requestSequence;
  let timedOut = false;
  const timeout = setTimeout(() => {
    timedOut = true;
    controller.abort("timeout");
  }, 60000);
  btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Calculating Route...`;
  btn.disabled = true;
  document.getElementById("btnRetryRoute").classList.add("hidden");
  setRouteFeedback("Calculating routes on the Chamoli road network…", "loading", true);

  try {
    const res = await fetch("/api/find-route", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: controller.signal
    });
    const data = await res.json().catch(() => ({}));
    if (sequence !== RouteManager.requestSequence) return;
    if (!res.ok || data.status === "error" || data.status === "unavailable") {
      const retryable = res.status === 429 || res.status === 502 || res.status === 503 || res.status === 504 || data.code === "route_engine_busy";
      const message = data.message || (res.status === 404
        ? "No connected road path exists between these locations in the mapped Chamoli network."
        : `The route service returned HTTP ${res.status}.`);
      setRouteFeedback(message, retryable ? "warning" : "error", retryable);
      if (data.code === "route_engine_busy" && RouteManager.busyRetryCount < 3) {
        RouteManager.busyRetryCount += 1;
        scheduleRouteCalculation(1200 * RouteManager.busyRetryCount);
      }
      return;
    }

    RouteManager.cachedRoutes = data.routes;
    RouteManager.saveContext = data.save_context || null;
    RouteManager.responseKey = key;
    RouteManager.busyRetryCount = 0;
    RouteManager.activeRouteType = "shortest";
    setRouteFeedback("Route comparison updated.", "success", false);
    renderRouteAlternatives(data.routes);
    window.SafeYatraPWA?.rememberComparison(data.routes, {
      source: payload.source_label,
      destination: payload.destination_label
    });

  } catch (err) {
    if (sequence !== RouteManager.requestSequence) return;
    if (err.name === "AbortError" && !timedOut) return;
    console.error("Route calculation error:", err);
    const message = !navigator.onLine
      ? "You are offline. New route calculations need an internet connection."
      : timedOut
        ? "The route service took too long to respond. Render may be waking from an idle period; retry in a moment."
        : "SafeYatra could not reach the route service. The free host may be waking or temporarily unavailable.";
    setRouteFeedback(message, "error", true);
  } finally {
    clearTimeout(timeout);
    if (sequence === RouteManager.requestSequence) {
      RouteManager.requestController = null;
      RouteManager.requestKey = null;
      btn.innerHTML = `<i class="fa-solid fa-route"></i> Calculate Route`;
      btn.disabled = false;
    }
  }
}

function setRouteFeedback(message, kind = "info", showRetry = false) {
  const box = document.getElementById("routeFeedback");
  if (!box) return;
  box.textContent = message;
  box.className = `route-feedback route-feedback-${kind}${message ? "" : " hidden"}`;
  box.setAttribute("role", kind === "error" ? "alert" : "status");
  const retry = document.getElementById("btnRetryRoute");
  if (retry) retry.classList.toggle("hidden", !showRetry);
}

/** Render each returned route candidate and keep its layer available for selection. */
function renderRouteLayers(routes) {
  const map = window.SafeYatraMap.gMap();
  Object.values(RouteManager.routeLayers).forEach(layer => map.removeLayer(layer));
  RouteManager.routeLayers = {};
  ["shortest", "alternative"].forEach(type => {
    const feature = routes?.[type];
    if (!feature?.geometry?.coordinates?.length) return;
    RouteManager.routeLayers[type] = L.geoJSON(feature, {
      style: () => routeStyle(type, type === RouteManager.activeRouteType),
      onEachFeature: (_feature, layer) => layer.on("click", event => {
        L.DomEvent.stopPropagation(event);
        switchActiveRoute(type);
      })
    }).addTo(map);
  });
}

function routeStyle(type, selected) {
  const feature = RouteManager.cachedRoutes?.[type];
  const name = feature?.properties?.route_name || "";
  const color = type === "shortest" ? "#1a73e8"
    : (/lower.*exposure/i.test(name) ? "#188038" : "#65758b");
  return { color, weight: selected ? 7 : 4, opacity: selected ? 0.98 : 0.32,
    lineCap: "round", lineJoin: "round", dashArray: type === "alternative" ? "8 5" : null };
}

function renderRouteAlternatives(routes) {
  const shortest = routes.shortest;
  const alternative = routes.alternative;

  const container = document.getElementById("routeResultsContainer");
  container.classList.remove("hidden");

  // 1. Populate Primary Route Card
  if (shortest) {
    const p = shortest.properties;
    document.getElementById("resShortestTitle").textContent = p.route_name || p.label || "Route 1 · Primary Highway";
    document.getElementById("resShortestDist").textContent = `${p.distance_km} km`;
    
    // Status: Only display "Verified Road" if validated
    const isValidated = p.snap_src_m <= 3500 && p.snap_dst_m <= 3500 && (p.road_connectivity?.includes("Verified") || false);
    const statusText = isValidated ? "Verified Road Network (OSM)" : "OpenStreetMap road-network route";
    document.getElementById("resShortestConnectivity").innerHTML = `<i class="fa-solid fa-circle-check"></i> ${statusText}`;
    document.getElementById("resShortestSnapText").textContent = `Snapped (A:${p.snap_src_m}m, B:${p.snap_dst_m}m)`;

    // Risk Score: only display if actual verified risk data is available
    const riskPill = document.getElementById("resShortestRiskPill");
    if (p.risk_score !== null && p.risk_score !== undefined) {
      const color = window.SafeYatraMap?.getRiskColor ? window.SafeYatraMap.getRiskColor(p.risk_score) : "#e37400";
      const cat = window.SafeYatraMap?.getRiskCategory ? window.SafeYatraMap.getRiskCategory(p.risk_score) : "";
      riskPill.style.background = color;
      riskPill.textContent = `Exposure: ${Math.round(p.risk_score)} (${cat})`;
    } else {
      riskPill.style.background = "#5f6368";
      riskPill.textContent = p.risk_status || "Survey Pending";
    }

    const shortCoverage = p.risk_coverage_pct != null ? ` Mapped exposure coverage: ${p.risk_coverage_pct}%.` : " No matched exposure coverage.";
    document.getElementById("resShortestDesc").textContent = (p.selection_explanation || "Calculated shortest path along verified Chamoli road network.") + shortCoverage;
  }

  // 2. Populate Alternative Route Card (if genuine alternative corridor exists)
  const cardAlternative = document.getElementById("cardRouteSafest");
  const cardSingleCorridor = document.getElementById("cardSingleCorridorNote");

  if (alternative) {
    const altP = alternative.properties;
    const isLowerExposureCandidate = /lower.*exposure/i.test(altP.route_name || altP.label || "");
    cardAlternative.classList.remove("hidden");
    cardSingleCorridor.classList.add("hidden");
    const alternativeStripe = cardAlternative.querySelector(".route-color-stripe");
    if (alternativeStripe) {
      alternativeStripe.style.background = isLowerExposureCandidate ? "#188038" : "#65758b";
      alternativeStripe.title = isLowerExposureCandidate
        ? "Lower mapped-exposure candidate route"
        : "Alternative mapped road route";
    }

    document.getElementById("resSafestTitle").innerHTML = `<i class="fa-solid fa-code-fork"></i> ${escapeHtml(altP.route_name || altP.label || "Route 2 · Alternative")}`;
    document.getElementById("resSafestDist").textContent = `${altP.distance_km} km`;
    
    const isAltValidated = altP.snap_src_m <= 3500 && altP.snap_dst_m <= 3500 && (altP.road_connectivity?.includes("Verified") || false);
    const altStatusText = isAltValidated ? "Verified Road Network (OSM)" : "OpenStreetMap road-network route";
    document.getElementById("resSafestConnectivity").innerHTML = `<i class="fa-solid fa-circle-check"></i> ${altStatusText}`;
    document.getElementById("resSafestSnapText").textContent = `Snapped (A:${altP.snap_src_m}m, B:${altP.snap_dst_m}m)`;

    const altRiskPill = document.getElementById("resSafestRiskPill");
    if (altP.risk_score !== null && altP.risk_score !== undefined) {
      const altColor = window.SafeYatraMap?.getRiskColor ? window.SafeYatraMap.getRiskColor(altP.risk_score) : "#e37400";
      const altCat = window.SafeYatraMap?.getRiskCategory ? window.SafeYatraMap.getRiskCategory(altP.risk_score) : "";
      altRiskPill.style.background = altColor;
      altRiskPill.textContent = `Exposure: ${Math.round(altP.risk_score)} (${altCat})`;
    } else {
      altRiskPill.style.background = "#5f6368";
      altRiskPill.textContent = altP.risk_status || "Survey Pending";
    }

    const altCoverage = altP.risk_coverage_pct != null ? ` Mapped exposure coverage: ${altP.risk_coverage_pct}%.` : " No matched exposure coverage.";
    document.getElementById("resSafestDesc").textContent = (altP.selection_explanation || "Alternative secondary road alignment.") + altCoverage;

  } else {
    // Single mountain corridor: Hide second route card, avoid duplicate overlapping line!
    cardAlternative.classList.add("hidden");
    cardSingleCorridor.classList.remove("hidden");
    document.getElementById("corridorNoteText").textContent = routes.corridor_note || "This mountain section has a single primary road corridor. No viable secondary road alternative exists in this valley terrain.";
  }

  renderRouteLayers(routes);
  switchActiveRoute("shortest");
}

function switchActiveRoute(type) {
  RouteManager.activeRouteType = type;
  const cardShortest = document.getElementById("cardRouteShortest");
  const cardSafest = document.getElementById("cardRouteSafest");

  if (type === "shortest" && RouteManager.cachedRoutes?.shortest) {
    RouteManager.activeRouteType = type;
    cardShortest.classList.add("active-route");
    cardSafest.classList.remove("active-route");
  } else if (type === "alternative" && RouteManager.cachedRoutes?.alternative) {
    RouteManager.activeRouteType = type;
    cardSafest.classList.add("active-route");
    cardShortest.classList.remove("active-route");
  } else {
    return;
  }
  cardShortest.setAttribute("aria-pressed", String(RouteManager.activeRouteType === "shortest"));
  cardSafest.setAttribute("aria-pressed", String(RouteManager.activeRouteType === "alternative"));
  Object.entries(RouteManager.routeLayers).forEach(([key, layer]) => {
    layer.setStyle(routeStyle(key, key === RouteManager.activeRouteType));
    if (key === RouteManager.activeRouteType) layer.bringToFront();
  });
  const selectedFeature = RouteManager.cachedRoutes[RouteManager.activeRouteType];
  RouteManager.activeRouteLayer = RouteManager.routeLayers[RouteManager.activeRouteType] || null;
  renderSegmentsList(selectedFeature.properties?.segments || []);
  updateSelectedRouteWarnings(selectedFeature);
  if (RouteManager.activeRouteLayer?.getBounds().isValid()) {
    window.SafeYatraMap.gMap().fitBounds(RouteManager.activeRouteLayer.getBounds(), { padding: [50, 50], maxZoom: 14 });
  }
}

function updateSelectedRouteWarnings(feature) {
  const props = feature?.properties || {};
  const warnings = props.route_warnings || [];
  const box = document.getElementById("boundaryWarningBanner");
  const text = document.getElementById("boundaryWarningText");
  if (warnings.length) {
    text.textContent = warnings.join(" · ");
    box.classList.remove("hidden");
  } else {
    box.classList.add("hidden");
    text.textContent = "";
  }
}

function renderSegmentsList(segments) {
  const ul = document.getElementById("segmentsList");
  ul.innerHTML = "";

  if (!segments || segments.length === 0) {
    ul.innerHTML = `<li class="segment-item">Continuous road alignment</li>`;
    return;
  }

  segments.forEach((seg, idx) => {
    const li = document.createElement("li");
    li.className = "segment-item";
    const kmStr = seg.distance_m ? (seg.distance_m / 1000).toFixed(2) + " km" : "OSM Segment";
    li.innerHTML = `
      <span><i class="fa-solid fa-arrow-turn-up"></i> ${escapeHtml(seg.road_name || `Corridor Link #${idx + 1}`)}</span>
      <span style="font-size:11px;color:#5f6368;font-weight:600;">${kmStr}</span>
    `;
    ul.appendChild(li);
  });
}

function resetRouteFinder() {
  resetWaypoint("source");
  resetWaypoint("dest");
  invalidateRouteResults();
  RouteManager.saveContext = null;
  document.getElementById("boundaryWarningBanner").classList.add("hidden");
  cancelMapPicking();
}

function getActiveRouteForSave() {
  const routeType = RouteManager.activeRouteType || "shortest";
  const route = RouteManager.cachedRoutes?.[routeType];
  if (!route || !RouteManager.saveContext || !route.properties?.save_token) return null;
  return { route_type: routeType, route, context: RouteManager.saveContext };
}

function showSavedRoute(route) {
  if (!route?.route_geometry) return;
  RouteManager.suspendAutoCalculate = true;
  setCoordinate("source", Number(route.source_lat), Number(route.source_lon), route.start_name);
  setCoordinate("dest", Number(route.destination_lat), Number(route.destination_lon), route.destination_name);
  RouteManager.suspendAutoCalculate = false;
  RouteManager.cachedRoutes = null;
  RouteManager.saveContext = null;
  document.getElementById("routeResultsContainer").classList.add("hidden");
  const map = window.SafeYatraMap.gMap();
  RouteManager.routeLayers.saved = L.geoJSON({ type: "Feature", geometry: route.route_geometry, properties: {} }, {
    style: { color: "#1a73e8", weight: 7, opacity: 0.95 }
  }).addTo(map);
  RouteManager.activeRouteLayer = RouteManager.routeLayers.saved;
  if (RouteManager.activeRouteLayer.getBounds().isValid()) {
    map.fitBounds(RouteManager.activeRouteLayer.getBounds(), { padding: [50, 50], maxZoom: 14 });
  }
  window.SafeYatraMain.openPanelTab("tab-directions");
}

window.SafeYatraRoute = {
  initRouteManager,
  setCoordinate,
  calculateRoutes,
  resetRouteFinder,
  swapSourceDest,
  getActiveRouteForSave,
  showSavedRoute,
  getRouteState: () => ({
    activeRouteType: RouteManager.activeRouteType,
    routeTypes: Object.keys(RouteManager.routeLayers),
    selectedRoute: (() => {
      const props = RouteManager.cachedRoutes?.[RouteManager.activeRouteType]?.properties;
      return props ? {
        distance_km: props.distance_km,
        risk_score: props.risk_score,
        risk_coverage_pct: props.risk_coverage_pct,
        route_warnings: props.route_warnings || []
      } : null;
    })(),
    source: RouteManager.sourceCoords,
    destination: RouteManager.destCoords,
    responseKey: RouteManager.responseKey,
    requestSequence: RouteManager.requestSequence
  })
};
