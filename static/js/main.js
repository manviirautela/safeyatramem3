/**
 * Safe Yatra – main.js
 * Search Autocomplete, Side Drawer Navigation, and Authentication Orchestrator
 * Fully calibrated for Chamoli District, Uttarakhand
 */

"use strict";

let authCsrfToken = "";

async function ensureAuthToken() {
  if (authCsrfToken) return authCsrfToken;
  const response = await fetch("/api/auth/me");
  const data = await response.json();
  authCsrfToken = data.csrf_token || "";
  return authCsrfToken;
}

async function authFetch(url, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = { ...(options.headers || {}) };
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    await ensureAuthToken();
    headers["X-CSRF-Token"] = authCsrfToken;
  }
  return fetch(url, { ...options, headers });
}

document.addEventListener("DOMContentLoaded", () => {
  // 1. Initialize Map centered on Chamoli
  window.SafeYatraMap.initSafeYatraMap();

  // 2. Initialize Route Manager
  window.SafeYatraRoute.initRouteManager();

  // 3. Load Statistics for Analytics Panel
  window.SafeYatraDashboard.loadAnalyticsAndHealth();

  // 4. Initialize Search Autocomplete & Input
  initSearchAutocomplete();

  // 5. Initialize Side Panel Tabs and Toggles
  initSidePanelControls();

  // 6. Initialize Auth System & Modals
  initAuthSystem();
});

// ── Search & Autocomplete ───────────────────────────────────────────────────

let searchDebounceTimer = null;

function initSearchAutocomplete() {
  const input = document.getElementById("mainSearchInput");
  const clearBtn = document.getElementById("btnClearSearch");
  const dropdown = document.getElementById("autocompleteDropdown");
  const suggestionsList = document.getElementById("suggestionsList");

  input.addEventListener("input", (e) => {
    const val = e.target.value.trim();
    if (val.length > 0) {
      clearBtn.classList.remove("hidden");
    } else {
      clearBtn.classList.add("hidden");
      dropdown.classList.add("hidden");
      return;
    }

    clearTimeout(searchDebounceTimer);
    searchDebounceTimer = setTimeout(() => {
      fetchSuggestions(val);
    }, 300);
  });

  clearBtn.addEventListener("click", () => {
    input.value = "";
    clearBtn.classList.add("hidden");
    dropdown.classList.add("hidden");
  });

  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      const val = input.value.trim();
      if (val) executeDirectSearch(val);
    }
  });

  document.getElementById("btnTriggerSearch").addEventListener("click", () => {
    const val = input.value.trim();
    if (val) executeDirectSearch(val);
  });
}

async function fetchSuggestions(query) {
  const dropdown = document.getElementById("autocompleteDropdown");
  const list = document.getElementById("suggestionsList");

  try {
    const res = await fetch(`/api/search?q=${encodeURIComponent(query)}`);
    if (!res.ok) throw new Error("Search service failed");
    const results = await res.json();

    if (!Array.isArray(results) || results.length === 0) {
      list.innerHTML = `<li class="suggestion-item empty-state">No matching places found in Chamoli District.</li>`;
      dropdown.classList.remove("hidden");
      return;
    }

    list.innerHTML = results.map(item => {
      const isChamoli = item.in_chamoli !== false;
      const badgeHtml = isChamoli 
        ? `<span style="color:#1b873f;font-size:11px;font-weight:600;"><i class="fa-solid fa-check"></i> Chamoli</span>` 
        : `<span style="color:#d93025;font-size:11px;font-weight:600;"><i class="fa-solid fa-triangle-exclamation"></i> Outside Chamoli</span>`;

      return `
        <li class="suggestion-item" 
            data-lat="${item.lat}" 
            data-lon="${item.lon}" 
            data-name="${escapeHtml(item.name || item.display_name)}"
            data-in-chamoli="${isChamoli}"
            data-status="${escapeHtml(item.boundary_status || '')}">
          <i class="fa-solid fa-location-dot suggestion-icon" style="color:${isChamoli ? '#1a73e8' : '#d93025'};"></i>
          <div class="suggestion-text">
            <div class="suggestion-name" style="display:flex;justify-content:space-between;align-items:center;">
              <span>${escapeHtml(item.name || query)}</span>
              ${badgeHtml}
            </div>
            <div class="suggestion-sub">${escapeHtml(item.clean_label || item.display_name)}</div>
          </div>
        </li>
      `;
    }).join("");

    dropdown.classList.remove("hidden");
    attachSuggestionClicks();

  } catch (err) {
    console.warn("Autocomplete error:", err);
  }
}

function attachSuggestionClicks() {
  const items = document.querySelectorAll(".suggestion-item");
  const dropdown = document.getElementById("autocompleteDropdown");
  const input = document.getElementById("mainSearchInput");

  items.forEach(item => {
    item.addEventListener("click", () => {
      const lat = parseFloat(item.dataset.lat);
      const lon = parseFloat(item.dataset.lon);
      const name = item.dataset.name;
      const inChamoli = item.dataset.inChamoli === "true";
      const statusMsg = item.dataset.status;

      if (isNaN(lat) || isNaN(lon)) return;

      input.value = name;
      dropdown.classList.add("hidden");

      // Log to recent searches in background
      authFetch("/api/auth/log-search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: name, selected_location: { name, lat, lon } })
      });

      // Fly map to place and show place detail card
      const map = window.SafeYatraMap.gMap();
      map.flyTo([lat, lon], 14, { duration: 1.2 });

      window.SafeYatraMap.displayPlaceDetailCard({
        icon: inChamoli ? "fa-location-dot" : "fa-triangle-exclamation",
        iconColor: inChamoli ? "#1a73e8" : "#d93025",
        title: name,
        subtitle: `Coordinates: ${lat.toFixed(4)}, ${lon.toFixed(4)}`,
        in_chamoli: inChamoli,
        chips: [
          `<span class="metric-chip"><i class="fa-solid fa-compass"></i> ${statusMsg}</span>`
        ],
        description: inChamoli
          ? `Verified destination in Chamoli District. Use directions panel to compute route on genuine OpenStreetMap road network.`
          : `⚠️ Note: This location is outside Chamoli District. Safe Yatra road network routing is specialized for Chamoli District.`,
        lat: lat,
        lon: lon
      });
    });
  });
}

function executeDirectSearch(query) {
  fetchSuggestions(query);
}

// ── Side Panel Drawer & Tab Controls ─────────────────────────────────────────

function initSidePanelControls() {
  const panel = document.getElementById("sidePanel");
  const toggleBtn = document.getElementById("btnToggleSidePanel");
  const closeBtn = document.getElementById("btnCloseSidePanel");
  const directionsBtn = document.getElementById("btnOpenDirections");

  toggleBtn.addEventListener("click", () => {
    panel.classList.toggle("hidden");
  });

  closeBtn.addEventListener("click", () => {
    panel.classList.add("hidden");
  });

  directionsBtn.addEventListener("click", () => {
    panel.classList.remove("hidden");
    openPanelTab("tab-directions");
  });

  // Tab switching
  const tabs = document.querySelectorAll(".tab-btn");
  tabs.forEach(tab => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.tab;
      openPanelTab(target);
    });
  });

  // Detail card close button
  document.getElementById("btnCloseDetailCard").addEventListener("click", () => {
    window.SafeYatraMap.hidePlaceDetailCard();
  });
}

function openPanelTab(tabId) {
  const panel = document.getElementById("sidePanel");
  panel.classList.remove("hidden");

  // Deactivate all tabs
  document.querySelectorAll(".tab-btn").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.tab === tabId);
  });

  // Toggle tab contents
  document.querySelectorAll(".tab-pane").forEach(pane => {
    pane.classList.toggle("active", pane.id === tabId);
    pane.classList.toggle("hidden", pane.id !== tabId);
  });

  // If opening Saved tab, reload saved places
  if (tabId === "tab-saved") {
    loadSavedPlacesAndRecents();
  }
}

// ── Authentication & User Account System ───────────────────────────────────

function setAuthMessage(message, success = false) {
  ["authStatusFeedback", "profileStatusFeedback"].forEach(id => {
    const element = document.getElementById(id);
    if (!element) return;
    element.textContent = message;
    element.classList.toggle("hidden", !message);
    element.classList.toggle("success", success);
  });
}

function setFormFeedback(element, message) {
  element.textContent = message;
  element.classList.toggle("hidden", !message);
}

function initAuthSystem() {
  const modalOverlay = document.getElementById("authModalOverlay");
  const loginForm = document.getElementById("loginForm");
  const signupForm = document.getElementById("signupForm");

  document.getElementById("btnOpenAccountModal").addEventListener("click", () => {
    modalOverlay.classList.remove("hidden");
    checkAuthStatus();
  });
  document.getElementById("btnCloseAuthModal").addEventListener("click", () => modalOverlay.classList.add("hidden"));
  modalOverlay.addEventListener("click", event => { if (event.target === modalOverlay) modalOverlay.classList.add("hidden"); });

  document.getElementById("tabBtnLogin").addEventListener("click", () => {
    document.getElementById("tabBtnLogin").classList.add("active");
    document.getElementById("tabBtnSignup").classList.remove("active");
    loginForm.classList.remove("hidden"); signupForm.classList.add("hidden");
  });
  document.getElementById("tabBtnSignup").addEventListener("click", () => {
    document.getElementById("tabBtnSignup").classList.add("active");
    document.getElementById("tabBtnLogin").classList.remove("active");
    signupForm.classList.remove("hidden"); loginForm.classList.add("hidden");
  });

  loginForm.addEventListener("submit", async event => {
    event.preventDefault();
    const button = loginForm.querySelector('button[type="submit"]');
    const feedback = document.getElementById("loginFeedback");
    button.disabled = true; button.textContent = "Signing in…";
    try {
      const response = await authFetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: document.getElementById("loginEmail").value.trim(), password: document.getElementById("loginPassword").value }) });
      const data = await response.json();
      if (!response.ok) { setFormFeedback(feedback, data.message || "Sign in failed."); return; }
      authCsrfToken = data.csrf_token || "";
      document.getElementById("loginPassword").value = "";
      setFormFeedback(feedback, ""); setAuthMessage("Signed in. Your saved SafeYatra data is synced.", true);
      await checkAuthStatus(); await loadSavedPlacesAndRecents();
    } catch (error) { setFormFeedback(feedback, "Account service is unavailable. Please try again shortly."); }
    finally { button.disabled = false; button.innerHTML = "Sign In to Safe Yatra"; }
  });

  signupForm.addEventListener("submit", async event => {
    event.preventDefault();
    const button = signupForm.querySelector('button[type="submit"]');
    const feedback = document.getElementById("signupFeedback");
    button.disabled = true; button.textContent = "Creating account…";
    try {
      const response = await authFetch("/api/auth/signup", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: document.getElementById("signupName").value.trim(), email: document.getElementById("signupEmail").value.trim(), password: document.getElementById("signupPassword").value }) });
      const data = await response.json();
      if (!response.ok) { setFormFeedback(feedback, data.message || "Account creation failed."); return; }
      authCsrfToken = data.csrf_token || "";
      document.getElementById("signupPassword").value = "";
      setFormFeedback(feedback, ""); setAuthMessage("Account created. Your SafeYatra profile is ready.", true);
      await checkAuthStatus(); await loadSavedPlacesAndRecents();
    } catch (error) { setFormFeedback(feedback, "Account service is unavailable. Please try again shortly."); }
    finally { button.disabled = false; button.innerHTML = "Create Free Account"; }
  });

  document.getElementById("btnLogout").addEventListener("click", async () => {
    try {
      const response = await authFetch("/api/auth/logout", { method: "POST" });
      if (!response.ok) { setAuthMessage("Sign out could not reach account storage. Try again shortly."); return; }
      authCsrfToken = ""; setAuthMessage("You are signed out.", true); await checkAuthStatus();
    } catch (error) { setAuthMessage("Account service is unavailable. Please try again shortly."); }
  });

  document.getElementById("btnSaveThisPlace").addEventListener("click", async () => {
    const place = window.SafeYatraMap.getCurrentPlace();
    if (!place) return;
    const button = document.getElementById("btnSaveThisPlace");
    button.disabled = true;
    try {
      const response = await authFetch("/api/auth/save-place", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: place.title, lat: place.lat, lon: place.lon }) });
      const data = await response.json();
      if (response.status === 401) { modalOverlay.classList.remove("hidden"); setAuthMessage("Sign in to save this place."); }
      else if (!response.ok) setAuthMessage(data.message || "Could not save this place.");
      else { setAuthMessage(`Saved ${place.title} to your places.`, true); await loadSavedPlacesAndRecents(); }
    } catch (error) { setAuthMessage("Account service is unavailable. Please try again shortly."); }
    finally { button.disabled = false; }
  });

  document.getElementById("btnSaveRoute").addEventListener("click", async () => {
    const selection = window.SafeYatraRoute.getActiveRouteForSave();
    const feedback = document.getElementById("routeSaveFeedback");
    if (!selection) { setFormFeedback(feedback, "Calculate a route before saving it."); return; }
    const button = document.getElementById("btnSaveRoute"); button.disabled = true;
    try {
      const response = await authFetch("/api/auth/save-route", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(selection) });
      const data = await response.json();
      if (!response.ok) setFormFeedback(feedback, data.message || "Could not save route.");
      else { setFormFeedback(feedback, "Calculated route saved to your account."); feedback.classList.add("success"); await loadSavedPlacesAndRecents(); }
    } catch (error) { setFormFeedback(feedback, "Account service is unavailable. Please try again shortly."); }
    finally { button.disabled = false; }
  });

  document.getElementById("btnRefreshSaved").addEventListener("click", loadSavedPlacesAndRecents);
  document.getElementById("btnClearSearchHistory").addEventListener("click", async () => {
    if (!window.confirm("Clear your recent SafeYatra searches?")) return;
    try {
      const response = await authFetch("/api/auth/search-history", { method: "DELETE" });
      const data = await response.json();
      if (!response.ok) { setAuthMessage(data.message || "Could not clear search history."); return; }
      setAuthMessage("Recent searches cleared.", true); await loadSavedPlacesAndRecents();
    } catch (error) { setAuthMessage("Account service is unavailable. Please try again shortly."); }
  });
  checkAuthStatus();
}

async function checkAuthStatus() {
  const guestView = document.getElementById("authGuestView");
  const profileView = document.getElementById("authProfileView");
  const userIcon = document.querySelector(".account-action-btn");
  try {
    const response = await fetch("/api/auth/me");
    const data = await response.json();
    if (!response.ok) { setAuthMessage(data.message || "Account storage is unavailable. Map and routing remain available."); return; }
    authCsrfToken = data.csrf_token || authCsrfToken;
    if (data.status === "ok") {
      guestView.classList.add("hidden"); profileView.classList.remove("hidden");
      document.getElementById("profileNameDisplay").textContent = data.name;
      document.getElementById("profileEmailDisplay").textContent = data.email;
      document.getElementById("profileSavedCount").textContent = data.saved_places?.length || 0;
      document.getElementById("profileSearchCount").textContent = data.recent_searches?.length || 0;
      userIcon.innerHTML = '<i class="fa-solid fa-circle-user" style="color:#1a73e8;"></i>';
      if (document.getElementById("tab-saved").classList.contains("active")) renderAccountData(data);
    } else {
      guestView.classList.remove("hidden"); profileView.classList.add("hidden");
      userIcon.innerHTML = '<i class="fa-regular fa-circle-user"></i>';
    }
  } catch (error) { setAuthMessage("Account service is unavailable. Map and routing remain available."); }
}

function makeListItem(label, className = "saved-item") {
  const item = document.createElement("li"); item.className = className;
  const text = document.createElement("span"); text.textContent = label; item.appendChild(text);
  return item;
}

function addActionButton(parent, label, className, action, title = label) {
  const button = document.createElement("button"); button.type = "button"; button.className = className;
  button.textContent = label; button.title = title; button.addEventListener("click", action); parent.appendChild(button);
  return button;
}

function renderAccountData(data) {
  const savedUl = document.getElementById("savedPlacesList");
  const routesUl = document.getElementById("savedRoutesList");
  const historyUl = document.getElementById("recentSearchesList");
  savedUl.replaceChildren(); routesUl.replaceChildren(); historyUl.replaceChildren();
  (data.saved_places || []).forEach(place => {
    const item = document.createElement("li"); item.className = "saved-item saved-record-row";
    const open = addActionButton(item, place.name, "saved-record-open", () => {
      window.SafeYatraRoute.setCoordinate("dest", Number(place.lat), Number(place.lon), place.name);
      openPanelTab("tab-directions");
    }, `Set ${place.name} as destination`);
    open.classList.add("saved-record-open");
    addActionButton(item, "Delete", "saved-record-delete", async () => {
      const response = await authFetch(`/api/auth/saved-places/${encodeURIComponent(place.id)}`, { method: "DELETE" });
      const result = await response.json();
      if (!response.ok) setAuthMessage(result.message || "Could not delete saved place.");
      else { setAuthMessage("Saved place deleted.", true); await loadSavedPlacesAndRecents(); }
    }, `Delete ${place.name}`);
    savedUl.appendChild(item);
  });
  if (!savedUl.children.length) savedUl.innerHTML = '<li class="empty-state">No saved places yet. Save locations from search results.</li>';

  (data.saved_routes || []).forEach(route => {
    const item = document.createElement("li"); item.className = "saved-item saved-record-row";
    const score = route.risk_score == null ? "Exposure unavailable" : `Exposure ${Number(route.risk_score).toFixed(1)} · ${route.risk_coverage_pct == null ? "coverage unknown" : `${Number(route.risk_coverage_pct).toFixed(1)}% coverage`}`;
    addActionButton(item, `${route.start_name} → ${route.destination_name} · ${Number(route.distance_km).toFixed(2)} km · ${score}`, "saved-record-open", () => window.SafeYatraRoute.showSavedRoute(route), "Reopen saved route on map");
    addActionButton(item, "Delete", "saved-record-delete", async () => {
      const response = await authFetch(`/api/auth/saved-routes/${encodeURIComponent(route.id)}`, { method: "DELETE" });
      const result = await response.json();
      if (!response.ok) setAuthMessage(result.message || "Could not delete saved route.");
      else { setAuthMessage("Saved route deleted.", true); await loadSavedPlacesAndRecents(); }
    }, "Delete saved route");
    routesUl.appendChild(item);
  });
  if (!routesUl.children.length) routesUl.innerHTML = '<li class="empty-state">No saved routes yet. Calculate and save a route to keep it here.</li>';

  (data.search_history || []).forEach(entry => {
    const item = makeListItem(entry.query, "recent-item saved-record-row");
    if (entry.selected_location) item.title = `${entry.selected_location.name} · ${entry.selected_location.lat}, ${entry.selected_location.lon}`;
    addActionButton(item, "Search", "saved-record-open", () => {
      const input = document.getElementById("mainSearchInput"); input.value = entry.query;
      fetchSuggestions(entry.query); openPanelTab("tab-directions");
    }, "Search this place again");
    historyUl.appendChild(item);
  });
  if (!historyUl.children.length) historyUl.innerHTML = '<li class="empty-state">No search history recorded.</li>';
}

async function loadSavedPlacesAndRecents() {
  try {
    const response = await fetch("/api/auth/me");
    const data = await response.json();
    if (data.csrf_token) authCsrfToken = data.csrf_token;
    if (response.ok && data.status === "ok") renderAccountData(data);
    else if (response.status === 401) setAuthMessage("Sign in to view your saved SafeYatra data.");
    else setAuthMessage(data.message || "Account storage is unavailable. Try again shortly.");
  } catch (error) { setAuthMessage("Account service is unavailable. Please try again shortly."); }
}

function escapeHtml(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

window.SafeYatraMain = {
  openPanelTab,
  fetchSuggestions
};
