"use strict";

(() => {
  const FAVORITES_KEY = "safeyatra.pwa.favorites.v1";
  const COMPARISONS_KEY = "safeyatra.pwa.comparisons.v1";
  const MAX_FAVORITES = 30;
  const MAX_COMPARISONS = 20;
  let installPrompt = null;
  let pendingComparison = null;

  function readList(key) {
    try {
      const value = JSON.parse(localStorage.getItem(key) || "[]");
      return Array.isArray(value) ? value : [];
    } catch { return []; }
  }

  function writeList(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); return true; }
    catch { setStatus("This browser could not save local data. Check device storage settings."); return false; }
  }

  function setStatus(message) {
    let notice = document.getElementById("pwaStatus");
    if (!notice) {
      notice = document.createElement("div");
      notice.id = "pwaStatus";
      notice.className = "pwa-status";
      notice.setAttribute("role", "status");
      notice.setAttribute("aria-live", "polite");
      document.body.appendChild(notice);
    }
    notice.textContent = message;
    notice.classList.add("visible");
    window.setTimeout(() => notice.classList.remove("visible"), 6500);
  }

  function renderLocalData() {
    const favorites = document.getElementById("deviceFavoritesList");
    const comparisons = document.getElementById("deviceComparisonsList");
    if (!favorites || !comparisons) return;
    favorites.replaceChildren();
    const savedFavorites = readList(FAVORITES_KEY);
    if (!savedFavorites.length) favorites.innerHTML = '<li class="empty-state">No device favorites yet.</li>';
    savedFavorites.forEach((place, index) => {
      const item = document.createElement("li"); item.className = "saved-item saved-record-row";
      const open = document.createElement("button"); open.type = "button"; open.className = "saved-record-open"; open.textContent = place.name;
      open.addEventListener("click", () => {
        window.SafeYatraRoute.setCoordinate("dest", place.lat, place.lon, place.name);
        window.SafeYatraMap.gMap().flyTo([place.lat, place.lon], 13);
        window.SafeYatraMain.openPanelTab("tab-directions");
      });
      const remove = document.createElement("button"); remove.type = "button"; remove.className = "saved-record-delete"; remove.textContent = "Remove";
      remove.addEventListener("click", () => { const list = readList(FAVORITES_KEY); list.splice(index, 1); writeList(FAVORITES_KEY, list); renderLocalData(); });
      item.append(open, remove); favorites.appendChild(item);
    });

    comparisons.replaceChildren();
    const savedComparisons = readList(COMPARISONS_KEY);
    if (!savedComparisons.length) comparisons.innerHTML = '<li class="empty-state">No route comparisons saved on this device.</li>';
    savedComparisons.forEach((entry, index) => {
      const item = document.createElement("li"); item.className = "saved-item saved-comparison-item";
      const details = document.createElement("span");
      const date = new Date(entry.savedAt).toLocaleDateString();
      const shortest = entry.shortest ? `${entry.shortest.distance} km shortest` : "Shortest route unavailable";
      const alternative = entry.alternative ? ` · ${entry.alternative.distance} km alternative` : " · no alternative corridor";
      const exposure = entry.alternative && entry.alternative.exposure !== null && entry.shortest?.exposure !== null
        ? ` · mapped exposure ${entry.shortest.exposure} vs ${entry.alternative.exposure}` : " · exposure comparison unavailable";
      details.textContent = `${entry.source} → ${entry.destination} · ${shortest}${alternative}${exposure} · saved ${date}`;
      const remove = document.createElement("button"); remove.type = "button"; remove.className = "saved-record-delete"; remove.textContent = "Remove";
      remove.addEventListener("click", () => { const list = readList(COMPARISONS_KEY); list.splice(index, 1); writeList(COMPARISONS_KEY, list); renderLocalData(); });
      item.append(details, remove); comparisons.appendChild(item);
    });
  }

  async function addFavorite(place) {
    if (!place || place.in_chamoli === false || !Number.isFinite(Number(place.lat)) || !Number.isFinite(Number(place.lon))) {
      setStatus("Only a verified Chamoli location can be saved as a device favorite."); return;
    }
    try {
      const response = await fetch("/api/validate-location", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ latitude: Number(place.lat), longitude: Number(place.lon) }), cache: "no-store"
      });
      const result = await response.json();
      if (!response.ok || !result.inside_chamoli) { setStatus("Only locations inside the Chamoli district boundary can be saved as favorites."); return; }
    } catch { setStatus("Connect to the internet to verify this destination before saving it locally."); return; }
    const list = readList(FAVORITES_KEY).filter(item => item.name !== place.title);
    list.unshift({ name: String(place.title).slice(0, 120), lat: Number(place.lat), lon: Number(place.lon), savedAt: new Date().toISOString() });
    if (writeList(FAVORITES_KEY, list.slice(0, MAX_FAVORITES))) { renderLocalData(); setStatus(`${place.title} saved in this browser only.`); }
  }

  function metric(route) {
    const props = route?.properties;
    if (!props) return null;
    return {
      distance: Number.isFinite(Number(props.distance_km)) ? Number(props.distance_km).toFixed(2) : "unknown",
      exposure: props.risk_score == null || !Number.isFinite(Number(props.risk_score)) ? null : Number(props.risk_score).toFixed(1),
      coverage: props.risk_coverage_pct == null || !Number.isFinite(Number(props.risk_coverage_pct)) ? null : Number(props.risk_coverage_pct).toFixed(1)
    };
  }

  window.SafeYatraPWA = {
    rememberComparison(routes, labels) { pendingComparison = { source: labels.source || "Start", destination: labels.destination || "Destination", shortest: metric(routes?.shortest), alternative: metric(routes?.alternative) }; },
    saveComparison() {
      if (!pendingComparison) { setStatus("Calculate a route comparison before saving it."); return; }
      const list = readList(COMPARISONS_KEY);
      list.unshift({ ...pendingComparison, savedAt: new Date().toISOString() });
      if (writeList(COMPARISONS_KEY, list.slice(0, MAX_COMPARISONS))) { renderLocalData(); setStatus("Route comparison saved on this device only."); }
    }
  };

  document.addEventListener("DOMContentLoaded", () => {
    renderLocalData();
    document.getElementById("btnSaveDevicePlace")?.addEventListener("click", () => addFavorite(window.SafeYatraMap.getCurrentPlace()));
    document.getElementById("btnSaveLocalComparison")?.addEventListener("click", () => window.SafeYatraPWA.saveComparison());
    document.getElementById("btnClearDeviceSaved")?.addEventListener("click", () => {
      if (!window.confirm("Clear all SafeYatra favorites and route comparisons saved in this browser?")) return;
      localStorage.removeItem(FAVORITES_KEY); localStorage.removeItem(COMPARISONS_KEY); renderLocalData(); setStatus("Device-only saved data cleared.");
    });

    const installButton = document.getElementById("btnInstallApp");
    const helpButton = document.getElementById("btnInstallAppHelp");
    const showInstall = () => installButton?.classList.remove("hidden");
    if (window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true) {
      if (installButton) { installButton.classList.remove("hidden"); installButton.innerHTML = '<i class="fa-solid fa-circle-check"></i><span>Installed</span>'; installButton.disabled = true; }
    }
    window.addEventListener("beforeinstallprompt", event => { event.preventDefault(); installPrompt = event; showInstall(); });
    const install = async () => {
      if (!installPrompt) { setStatus("For iPhone Safari: tap Share, then Add to Home Screen. Other browsers may offer Install app in their menu."); return; }
      installPrompt.prompt();
      const result = await installPrompt.userChoice;
      if (result.outcome === "accepted") setStatus("SafeYatra installation started.");
      installPrompt = null;
      if (installButton) installButton.classList.add("hidden");
    };
    installButton?.addEventListener("click", install);
    helpButton?.addEventListener("click", install);
    window.addEventListener("appinstalled", () => setStatus("SafeYatra is installed on this device."));

    const updateOnlineState = () => {
      if (!navigator.onLine) setStatus("You are offline. The app shell and previously loaded public map data may be available; new searches and route calculations require internet.");
    };
    window.addEventListener("offline", updateOnlineState);
    window.addEventListener("online", () => setStatus("Internet connection restored."));
    updateOnlineState();

    if ("serviceWorker" in navigator && window.isSecureContext) {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(registration => {
        const alreadyControlled = Boolean(navigator.serviceWorker.controller);
        let reloadedForUpdate = false;
        if (registration.waiting) showUpdate(registration.waiting);
        registration.addEventListener("updatefound", () => {
          const worker = registration.installing;
          worker?.addEventListener("statechange", () => { if (worker.state === "installed" && navigator.serviceWorker.controller) showUpdate(worker); });
        });
        navigator.serviceWorker.addEventListener("controllerchange", () => {
          if (alreadyControlled && !reloadedForUpdate) { reloadedForUpdate = true; window.location.reload(); }
        });
      }).catch(error => console.warn("SafeYatra offline support registration failed", error));
    }
  });

  function showUpdate(worker) {
    let banner = document.getElementById("pwaUpdate");
    if (!banner) {
      banner = document.createElement("div"); banner.id = "pwaUpdate"; banner.className = "pwa-update";
      const label = document.createElement("span"); label.textContent = "A SafeYatra update is ready.";
      const button = document.createElement("button"); button.type = "button"; button.textContent = "Update";
      button.addEventListener("click", () => worker.postMessage({ type: "SKIP_WAITING" }));
      banner.append(label, button); document.body.appendChild(banner);
    }
  }
})();
