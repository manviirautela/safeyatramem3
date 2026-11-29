/**
 * Safe Yatra – main.js
 * Search Autocomplete, Side Drawer Navigation, and Authentication Orchestrator
 * Fully calibrated for Chamoli District, Uttarakhand
 */

"use strict";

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
      fetch("/api/auth/log-search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: name })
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

function initAuthSystem() {
  const modalOverlay = document.getElementById("authModalOverlay");
  const openModalBtn = document.getElementById("btnOpenAccountModal");
  const closeModalBtn = document.getElementById("btnCloseAuthModal");
  const tabLogin = document.getElementById("tabBtnLogin");
  const tabSignup = document.getElementById("tabBtnSignup");
  const loginForm = document.getElementById("loginForm");
  const signupForm = document.getElementById("signupForm");
  const guestView = document.getElementById("authGuestView");
  const profileView = document.getElementById("authProfileView");
  const btnLogout = document.getElementById("btnLogout");

  openModalBtn.addEventListener("click", () => {
    modalOverlay.classList.remove("hidden");
    checkAuthStatus();
  });

  closeModalBtn.addEventListener("click", () => {
    modalOverlay.classList.add("hidden");
  });

  modalOverlay.addEventListener("click", (e) => {
    if (e.target === modalOverlay) modalOverlay.classList.add("hidden");
  });

  tabLogin.addEventListener("click", () => {
    tabLogin.classList.add("active");
    tabSignup.classList.remove("active");
    loginForm.classList.remove("hidden");
    signupForm.classList.add("hidden");
  });

  tabSignup.addEventListener("click", () => {
    tabSignup.classList.add("active");
    tabLogin.classList.remove("active");
    signupForm.classList.remove("hidden");
    loginForm.classList.add("hidden");
  });

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = document.getElementById("loginEmail").value.trim();
    const pw = document.getElementById("loginPassword").value;
    const feedback = document.getElementById("loginFeedback");

    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password: pw })
      });
      const data = await res.json();
      if (!res.ok || data.status === "error") {
        feedback.textContent = data.message || "Login failed.";
        feedback.classList.remove("hidden");
        return;
      }
      feedback.classList.add("hidden");
      checkAuthStatus();
    } catch (err) {
      feedback.textContent = "Server connection error.";
      feedback.classList.remove("hidden");
    }
  });

  signupForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = document.getElementById("signupName").value.trim();
    const email = document.getElementById("signupEmail").value.trim();
    const pw = document.getElementById("signupPassword").value;
    const feedback = document.getElementById("signupFeedback");

    try {
      const res = await fetch("/api/auth/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, email, password: pw })
      });
      const data = await res.json();
      if (!res.ok || data.status === "error") {
        feedback.textContent = data.message || "Registration failed.";
        feedback.classList.remove("hidden");
        return;
      }
      feedback.classList.add("hidden");
      checkAuthStatus();
    } catch (err) {
      feedback.textContent = "Server connection error.";
      feedback.classList.remove("hidden");
    }
  });

  btnLogout.addEventListener("click", async () => {
    await fetch("/api/auth/logout", { method: "POST" });
    checkAuthStatus();
  });

  document.getElementById("btnSaveThisPlace").addEventListener("click", async () => {
    const place = window.SafeYatraMap.getCurrentPlace();
    if (!place) return;
    const res = await fetch("/api/auth/save-place", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: place.title,
        lat: place.lat,
        lon: place.lon
      })
    });
    if (res.status === 401) {
      alert("Please sign in or create an account to save places.");
      modalOverlay.classList.remove("hidden");
    } else {
      alert(`Saved "${place.title}" to your Safe Yatra places.`);
    }
  });

  document.getElementById("btnRefreshSaved").addEventListener("click", loadSavedPlacesAndRecents);

  checkAuthStatus();
}

async function checkAuthStatus() {
  const guestView = document.getElementById("authGuestView");
  const profileView = document.getElementById("authProfileView");
  const userIcon = document.querySelector(".account-action-btn");

  try {
    const res = await fetch("/api/auth/me");
    const data = await res.json();

    if (data.status === "ok") {
      guestView.classList.add("hidden");
      profileView.classList.remove("hidden");
      document.getElementById("profileNameDisplay").textContent = data.name;
      document.getElementById("profileEmailDisplay").textContent = data.email;
      document.getElementById("profileSavedCount").textContent = data.saved_places?.length || 0;
      document.getElementById("profileSearchCount").textContent = data.recent_searches?.length || 0;
      userIcon.innerHTML = `<i class="fa-solid fa-circle-user" style="color:#1a73e8;"></i>`;
    } else {
      guestView.classList.remove("hidden");
      profileView.classList.add("hidden");
      userIcon.innerHTML = `<i class="fa-regular fa-circle-user"></i>`;
    }
  } catch (err) {
    console.warn("Auth check error:", err);
  }
}

async function loadSavedPlacesAndRecents() {
  const savedUl = document.getElementById("savedPlacesList");
  const recentsUl = document.getElementById("recentSearchesList");

  try {
    const res = await fetch("/api/auth/me");
    const data = await res.json();

    if (data.status === "ok") {
      if (data.saved_places && data.saved_places.length > 0) {
        savedUl.innerHTML = data.saved_places.map(p => `
          <li class="saved-item" onclick="window.SafeYatraRoute.setCoordinate('dest', ${p.lat}, ${p.lon}, '${escapeHtml(p.name)}'); window.SafeYatraMain.openPanelTab('tab-directions');">
            <i class="fa-solid fa-bookmark" style="color:#1a73e8;"></i>
            <span>${escapeHtml(p.name)}</span>
          </li>
        `).join("");
      } else {
        savedUl.innerHTML = `<li class="empty-state">No saved places yet. Save locations from search or road popups.</li>`;
      }

      if (data.recent_searches && data.recent_searches.length > 0) {
        recentsUl.innerHTML = data.recent_searches.map(q => `
          <li class="recent-item" onclick="document.getElementById('mainSearchInput').value='${escapeHtml(q)}'; window.SafeYatraMain.fetchSuggestions('${escapeHtml(q)}');">
            <i class="fa-solid fa-clock-rotate-left" style="color:#80868b;"></i>
            <span>${escapeHtml(q)}</span>
          </li>
        `).join("");
      } else {
        recentsUl.innerHTML = `<li class="empty-state">No search history recorded.</li>`;
      }
    } else {
      savedUl.innerHTML = `<li class="empty-state">Sign in to save and sync favourite destinations.</li>`;
      recentsUl.innerHTML = `<li class="empty-state">Sign in to retain your recent navigation searches.</li>`;
    }
  } catch (err) {
    console.warn("Failed to load saved items:", err);
  }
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