"""Browser regression for PWA behavior; geolocation is explicitly mocked."""
from __future__ import annotations

import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "screenshots" / "pwa"
BASE = os.environ.get("SAFETYRA_BASE_URL", "http://127.0.0.1:5012")
CHROME = Path(os.environ.get("SAFETYRA_BROWSER_PATH", r"C:\Program Files\Google\Chrome\Application\chrome.exe"))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    report = {"base_url": BASE, "device_mode": "Playwright Chromium emulation; no physical device used", "viewports": [], "checks": {}, "screenshots": []}
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=str(CHROME) if CHROME.exists() else None)

        for name, viewport in [("desktop", {"width": 1440, "height": 960}), ("tablet", {"width": 768, "height": 1024}), ("mobile", {"width": 390, "height": 844})]:
            context_options = {"viewport": viewport, "service_workers": "allow"}
            if name == "mobile": context_options.update({"is_mobile": True, "has_touch": True, "device_scale_factor": 2})
            context = browser.new_context(**context_options)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            response = page.goto(BASE, wait_until="domcontentloaded", timeout=90000)
            assert response and response.status == 200
            page.wait_for_function("window.SafeYatraMap && window.SafeYatraMap.gMap()", timeout=45000)
            page.evaluate("navigator.serviceWorker.ready")
            worker = page.evaluate("navigator.serviceWorker.controller?.scriptURL || null")
            if not worker:
                page.reload(wait_until="domcontentloaded")
                page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=20000)
                worker = page.evaluate("navigator.serviceWorker.controller.scriptURL")
            assert worker.endswith("/sw.js"), worker
            manifest = page.evaluate("fetch('/static/manifest.webmanifest').then(r=>r.json())")
            assert manifest["display"] == "standalone" and len(manifest["icons"]) >= 3
            cdp = context.new_cdp_session(page)
            cdp.send("Page.enable")
            installability = cdp.send("Page.getAppManifest")
            assert not installability.get("errors"), installability.get("errors")
            report["checks"][f"{name}_chromium_manifest_validation"] = "pass"
            report["checks"][f"{name}_manifest_and_worker"] = "pass"

            # Simulate the browser's install offer; real installation UI is browser/device owned.
            page.evaluate("""() => {
              const event = new Event('beforeinstallprompt');
              event.preventDefault = () => {};
              event.prompt = async () => {};
              event.userChoice = Promise.resolve({ outcome: 'accepted', platform: 'test' });
              window.dispatchEvent(event);
            }""")
            install = page.locator("#btnInstallApp")
            install.wait_for(state="visible")
            install.click()
            report["checks"][f"{name}_install_button"] = "pass (browser prompt simulated)"

            # Exercise local favorite UI with a real named point and coords inside Chamoli.
            page.evaluate("window.SafeYatraMap.displayPlaceDetailCard({title:'Gopeshwar',subtitle:'test location',description:'test',icon:'fa-location-dot',iconColor:'#174ea6',in_chamoli:true,lat:30.4088,lon:79.3185})")
            page.locator("#btnSaveDevicePlace").click()
            page.locator("#deviceFavoritesList").get_by_text("Gopeshwar").wait_for(state="attached", timeout=10000)
            page.evaluate("window.SafeYatraMap.hidePlaceDetailCard();document.getElementById('pwaStatus')?.remove()")
            report["checks"][f"{name}_device_favorite"] = "pass"

            if name == "desktop":
                page.locator("#btnToggleSidePanel").click()
                page.locator("#tabBtnDirections").click()
                page.locator("#routeSourceInput").fill("30.3826,79.2126")
                page.locator("#routeDestInput").fill("30.2618,79.2182")
                page.locator("#btnCalculateRoutes").click()
                page.locator("#routeResultsContainer").wait_for(state="visible", timeout=60000)
                assert page.locator("#resShortestDist").inner_text().strip() != "-- km"
                page.locator("#btnSaveLocalComparison").click()
                assert "km shortest" in page.locator("#deviceComparisonsList").inner_text()
                report["checks"]["real_route_and_local_comparison"] = "pass"
                shot = OUT / "desktop-route-and-local-saves.png"
                page.screenshot(path=str(shot), full_page=True)
                report["screenshots"].append(shot.relative_to(ROOT).as_posix())
                page.locator("#tabBtnSaved").click()
                page.locator("#deviceComparisonsList").get_by_text("km shortest").wait_for(state="attached", timeout=10000)
                page.wait_for_timeout(350)
                shot = OUT / "desktop-device-saved.png"
                page.screenshot(path=str(shot), full_page=True)
                report["screenshots"].append(shot.relative_to(ROOT).as_posix())
                page.locator("#tabBtnDirections").click()

                # Boundary is a server-side check against the actual committed district polygon.
                context.grant_permissions(["geolocation"], origin=BASE)
                context.set_geolocation({"latitude": 28.6139, "longitude": 77.2090})
                page.locator("#btnUseLocationAsStart").click()
                page.wait_for_function("document.getElementById('locationStatus').textContent.includes('outside')", timeout=15000)
                assert "outside" in page.locator("#locationStatus").inner_text().lower()
                report["checks"]["geolocation_outside_boundary_rejected"] = "pass (mocked Delhi coordinate)"

                context.set_geolocation({"latitude": 30.4088, "longitude": 79.3185})
                page.locator("#btnUseLocationAsStart").click()
                page.wait_for_function("document.getElementById('locationStatus').textContent.includes('not saved')", timeout=15000)
                assert page.locator("#routeSourceInput").input_value() == "My current location"
                report["checks"]["geolocation_inside_boundary_transient"] = "pass (mocked Chamoli coordinate)"

                # Cache one public boundary response, then test the service worker's offline API fallback.
                cached = page.evaluate("fetch('/api/boundary').then(r=>r.json()).then(x=>x.features.length)")
                assert cached > 0
                context.set_offline(True)
                offline_result = page.evaluate("fetch('/api/boundary').then(r=>({status:r.status,json:r.json()})).then(async x=>({status:x.status,features:(await x.json).features.length}))")
                assert offline_result["status"] == 200 and offline_result["features"] > 0
                report["checks"]["cached_public_boundary_offline"] = "pass"
                offline_dialog = []
                page.once("dialog", lambda dialog: (offline_dialog.append(dialog.message), dialog.accept()))
                page.evaluate("window.SafeYatraRoute.setCoordinate('source',30.3826,79.2126,'Pokhari');window.SafeYatraRoute.setCoordinate('dest',30.2618,79.2182,'Karnaprayag')")
                page.locator("#btnCalculateRoutes").click()
                page.wait_for_timeout(500)
                assert offline_dialog and "require an internet connection" in offline_dialog[0]
                report["checks"]["new_route_offline_explained"] = "pass"
                offline_response = page.reload(wait_until="domcontentloaded", timeout=30000)
                assert offline_response and offline_response.status == 200
                page.wait_for_function("window.SafeYatraMap && window.SafeYatraMap.gMap()", timeout=15000)
                report["checks"]["app_shell_offline"] = "pass"
                shot = OUT / "desktop-offline-shell.png"
                page.screenshot(path=str(shot), full_page=True)
                report["screenshots"].append(shot.relative_to(ROOT).as_posix())
                page.evaluate("navigator.onLine")
                context.set_offline(False)

            # Capture actual desktop/tablet/mobile app rendering and horizontal overflow.
            page.locator("#btnToggleSidePanel").click()
            dimensions = page.evaluate("({viewport:innerWidth,doc:document.documentElement.scrollWidth,body:document.body.scrollWidth,overflowX:getComputedStyle(document.documentElement).overflowX})")
            # Leaflet keeps an SVG overscan buffer off-canvas; the root clips that
            # buffer, while body sizing confirms the rendered UI itself fits.
            assert dimensions["body"] <= dimensions["viewport"] and dimensions["overflowX"] == "clip", dimensions
            page.locator("#tabBtnLayers").click()
            page.wait_for_timeout(500)
            shot = OUT / f"{name}-layers.png"
            page.screenshot(path=str(shot), full_page=True)
            report["screenshots"].append(shot.relative_to(ROOT).as_posix())
            report["viewports"].append({"name": name, **dimensions, "horizontal_overflow": False})
            page.close(); context.close()

        browser.close()
    report["browser_errors"] = errors
    assert not errors, errors
    (OUT / "pwa-browser-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
