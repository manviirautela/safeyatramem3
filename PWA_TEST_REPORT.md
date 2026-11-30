# SafeYatra PWA verification

**Run date:** 2026-11-30 (public deployment verification)

**Build:** `main` merge commit `0854530ec4c50962075cdf214212ea98c8c10684`

**Environment:** Public HTTPS deployment at [safeyatra-chamoli.onrender.com](https://safeyatra-chamoli.onrender.com), Flask test client, and desktop Chrome driven by Playwright with desktop/tablet/mobile emulation. No physical Android or iOS device was used.

## Results

- `python -m pytest tests -q`: **22 passed**.
- Public `python scripts/test_pwa_browser.py`: **18 browser checks passed** across desktop, tablet and mobile emulation; no JavaScript page errors. Checks cover Chromium manifest parsing (no manifest errors), root-scoped worker registration, install-button behavior when a browser install event is simulated, device favorites and route summaries, a successful Chamoli road route, explicit geolocation permission with mocked coordinates inside and outside the actual district polygon, cached boundary retrieval offline, new-route offline explanation and app-shell reload offline.
- Public `python scripts/test_responsive_and_capture.py`: **passed** at 1440×1000 desktop, 768×1024 tablet and 390×844 mobile. No body horizontal overflow; AHP, RF class and RF probability controls passed. The Pokhari–Karnaprayag graph route returned 44.07 km shortest and 48.45 km alternative. Kasba Ghat popup and route warning passed. No browser page errors.
- Public HTTP smoke: `/healthz`, `/`, `/sw.js`, manifest, all icons, all three susceptibility PNGs, and GIS/analytics APIs returned HTTP 200. APIs returned 1 Chamoli boundary, 1,203 clipped OSM road features, 5,948 road exposure segments, 62 landslide polygons and the mapped accident corridor; AHP/RF/risk analytics returned successfully. The worker response sets `Service-Worker-Allowed: /` and excludes cross-origin tile and authenticated requests.
- Public PostgreSQL read-only smoke: one CSRF-protected login lookup for a synthetic address under `example.invalid` returned HTTP 401 as expected for a nonexistent user, rather than the database-unavailable response. No account was created and no saved data was modified. This confirms the live lookup path responded; it is not a new registration/persistence test.
- Public boundary validation accepted Chamoli HQ, rejected Delhi and returned HTTP 400 for malformed coordinates.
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
- The public test used an awake Render instance, so idle-to-live cold-start latency was not measured. Route failures tell visitors that the free instance may be waking and to retry.

## Deployment state

The merged `main` build is serving the PWA at [https://safeyatra-chamoli.onrender.com](https://safeyatra-chamoli.onrender.com); `/healthz` returned HTTP 200 and public browser/API checks passed on 2026-11-30. Render remains on the existing free service and the same URL. No paid hosting or new Render environment variables were required. Render Free can sleep when idle and the first cold-start request may be delayed.
