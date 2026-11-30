# SafeYatra PWA verification

**Run date:** 2026-11-30 (local development build)

**Build:** `codex/safeyatra-pwa`, based on the latest inspected `origin/main` commit `7a3306e`

**Environment:** Flask test client and local Flask development server; real desktop Chrome binary driven by Playwright with desktop, tablet and mobile viewport emulation. No physical Android or iOS device was used.

## Results

- `python -m pytest tests -q`: **22 passed**.
- `python scripts/test_pwa_browser.py`: **18 browser checks passed** across desktop, tablet and mobile emulation; no JavaScript page errors. Checks cover Chromium manifest parsing (no manifest errors), root-scoped worker registration, install-button response to a simulated browser install event, device favorites and route summaries, a successful Chamoli road route, explicit geolocation permission with mocked coordinates inside and outside the real district polygon, cached boundary retrieval offline, new-route offline explanation and app-shell reload offline.
- `python scripts/test_responsive_and_capture.py`: **passed** at 1440×1000 desktop, 768×1024 tablet and 390×844 mobile. No body horizontal overflow; layer controls for AHP, RF class and RF probability passed. The actual Pokhari–Karnaprayag graph route returned 44.07 km shortest and 48.45 km alternative. Kasba Ghat popup and route warning passed. No browser page errors.
- Flask checks: `/`, `/sw.js`, the manifest, offline page, all app icons and Apple touch icon return HTTP 200; worker advertises root scope. Chamoli HQ test coordinate is accepted; Delhi is rejected; malformed coordinates return HTTP 400.
- PNG signature and dimensions were checked: 192×192, 512×512, 512×512 maskable and 180×180 Apple touch icon.
- App maps load Leaflet locally (Leaflet 1.9.4 BSD license included). The worker does not cache cross-origin requests (including OSM tiles), account endpoints, search/reverse-geocode endpoints, POST requests, or the route API. GIS/analytics API caching is same-origin, allowlisted and size bounded.

## Browser evidence

- [Desktop route and local-save view](screenshots/pwa/desktop-route-and-local-saves.png)
- [Desktop device-saved destinations and comparisons](screenshots/pwa/desktop-device-saved.png)
- [Desktop offline app shell](screenshots/pwa/desktop-offline-shell.png)
- [Desktop GIS layers](screenshots/pwa/desktop-layers.png)
- [Tablet GIS layers](screenshots/pwa/tablet-layers.png)
- [Mobile GIS layers](screenshots/pwa/mobile-layers.png)
- Machine-readable run: [browser report](screenshots/pwa/pwa-browser-report.json)
- Existing map, analytics, route, and blackspot screenshots were refreshed in [`screenshots/final/`](screenshots/final/).

## Limitations

- The install button is displayed when Chromium emits `beforeinstallprompt`; the browser event was simulated in the test. The browser-owned installation sheet and a physical device install were not exercised. iPhone/iPad users must use Safari **Share → Add to Home Screen**.
- Mobile/tablet are browser-emulated viewports/touch settings, not physical devices. Safari-specific installation and iOS safe-area behavior remain unverified on hardware.
- Geolocation used mocked coordinates and a granted test permission. No physical device location was read. Real geolocation requires user consent, HTTPS, enabled location services and a position inside the application’s Chamoli boundary. A route request transmits the selected coordinates to the app to compute that route; the location feature does not add it to account/search history.
- Offline support provides the application shell and only previously fetched small, public, same-origin datasets. No OSM tiles, account data or new routes/searches are available offline. The large RF probability overlay may exceed the cache-size limit. Browser storage can be evicted by the operating system.
- A Render cold start cannot be reproduced by this local browser run. The user-facing route failure message now tells visitors that a free instance may be waking and to retry.

## Deployment state

This report is for local validation before publication. It does not claim that the PWA has already been deployed. Render is configured to deploy `main`; public HTTPS verification must be performed after the validated development branch is merged and the existing service finishes deployment. No paid hosting or new Render environment variables are required.
