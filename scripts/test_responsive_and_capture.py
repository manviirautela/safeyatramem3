"""Browser QA for SafeYatra desktop, tablet and mobile; saves evidence screenshots."""
from __future__ import annotations

import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "screenshots" / "final"
BASE = os.environ.get("SAFETYRA_BASE_URL", "http://127.0.0.1:5012")
CHROME = Path(os.environ.get("SAFETYRA_BROWSER_PATH", r"C:\Program Files\Google\Chrome\Application\chrome.exe"))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    errors = []
    results = {"base_url": BASE, "viewports": [], "screenshots": [], "browser_errors": []}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=str(CHROME) if CHROME.exists() else None)
        for label, width, height in [("desktop", 1440, 1000), ("tablet", 768, 1024), ("mobile", 390, 844)]:
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            response = page.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_function("window.SafeYatraMap && window.SafeYatraMap.gMap()", timeout=30000)
            assert response and response.status == 200, f"Homepage HTTP {response.status if response else 'none'}"
            page.locator("#btnToggleSidePanel").click()
            page.locator("#tabBtnLayers").click()
            page.locator("#tab-layers").wait_for(state="visible")
            assert page.locator("#chkLayerCombined").count() == 0
            assert page.locator("#chkLayerAHP").is_visible()
            assert page.locator("#chkLayerRF").is_visible()
            assert page.locator("#chkLayerRFProbability").is_visible()
            page.locator("#chkLayerAHP").check(force=True)
            page.wait_for_timeout(400)
            page.locator("#opacityAHP").evaluate("(el,v)=>{el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}))}", "55")
            assert page.locator("#opacityAHPValue").inner_text() == "55%"
            page.locator("#chkLayerAHP").uncheck(force=True)
            page.locator("#chkLayerRF").check(force=True)
            page.wait_for_timeout(400)
            page.locator("#opacityRF").evaluate("(el,v)=>{el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}))}", "60")
            assert page.locator("#opacityRFValue").inner_text() == "60%"
            page.locator("#chkLayerRF").uncheck(force=True)
            page.locator("#chkLayerRFProbability").check(force=True)
            page.wait_for_timeout(400)
            page.locator("#opacityRFProbability").evaluate("(el,v)=>{el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}))}", "65")
            assert page.locator("#opacityRFProbabilityValue").inner_text() == "65%"
            page.locator("#chkLayerRFProbability").uncheck(force=True)
            overflow = page.evaluate("({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,bodyScroll:document.body.scrollWidth,overflowX:getComputedStyle(document.documentElement).overflowX})")
            results["viewports"].append({"name": label, "width": width, "height": height, "overflow": overflow,
                "no_horizontal_overflow": overflow["bodyScroll"] <= width and overflow["overflowX"] == "clip",
                "susceptibility_controls": "pass"})
            shot = OUT / f"{label}-layers.png"
            page.screenshot(path=str(shot), full_page=True)
            results["screenshots"].append(shot.relative_to(ROOT).as_posix())

            if label == "desktop":
                page.locator("#chkLayerExposure").check(force=True)
                page.wait_for_timeout(500)
                shot = OUT / "desktop-layers-and-exposure.png"
                page.screenshot(path=str(shot), full_page=True)
                results["screenshots"].append(shot.relative_to(ROOT).as_posix())
                page.locator("#tabBtnOverview").click()
                page.locator("#tab-overview").wait_for(state="visible")
                shot = OUT / "desktop-analytics.png"
                page.screenshot(path=str(shot), full_page=True)
                results["screenshots"].append(shot.relative_to(ROOT).as_posix())
                page.locator("#tabBtnInfo").click()
                page.locator("#tab-info").wait_for(state="visible")
                assert page.get_by_text("Combined Road Risk Data Limitation").count() > 0
                shot = OUT / "desktop-risk-methodology.png"
                page.screenshot(path=str(shot), full_page=True)
                results["screenshots"].append(shot.relative_to(ROOT).as_posix())
                page.locator("#tabBtnDirections").click()
                # Use the app's committed settlement coordinates so this exercises the
                # same route search as the documented project example without geocoding.
                page.locator("#routeSourceInput").fill("30.3826,79.2126")
                page.locator("#routeDestInput").fill("30.2618,79.2182")
                page.locator("#btnCalculateRoutes").click()
                page.locator("#routeResultsContainer").wait_for(state="visible", timeout=30000)
                page.wait_for_timeout(1500)
                assert page.locator("#resShortestDist").inner_text().strip() != "-- km"
                shot = OUT / "desktop-route-comparison.png"
                page.screenshot(path=str(shot), full_page=True)
                results["screenshots"].append(shot.relative_to(ROOT).as_posix())
                results["route_example"] = {"source": "Pokhari", "destination": "Karnaprayag",
                    "shortest": page.locator("#resShortestDist").inner_text(),
                    "alternative": page.locator("#resSafestDist").inner_text()}
                # Exercise actual accident overlay and official Kasba Ghat warning route.
                page.locator("#tabBtnLayers").click()
                page.locator("#chkLayerAccidents").check(force=True)
                page.wait_for_timeout(700)
                shot = OUT / "desktop-accident-blackspots.png"
                page.screenshot(path=str(shot), full_page=True)
                results["screenshots"].append(shot.relative_to(ROOT).as_posix())
                opened_popup = page.evaluate("""() => {
                  const map = window.SafeYatraMap.gMap();
                  const layer = Object.values(map._layers).find(x => x.feature?.properties?.name?.includes('Kasba Ghat'));
                  if (!layer) return false;
                  map.fitBounds(layer.getBounds(), {padding:[70,70], maxZoom:14});
                  layer.openPopup(layer.getBounds().getCenter());
                  return true;
                }""")
                assert opened_popup, "Official Kasba Ghat corridor was not found in the interactive accident layer"
                popup_locator = page.locator(".leaflet-popup-content").filter(has_text="Kasba Ghat")
                popup_locator.wait_for(state="visible", timeout=10000)
                popup = popup_locator.inner_text()
                assert "Kasba Ghat" in popup and "17.000" in popup
                results["blackspot_popup"] = popup
                shot = OUT / "desktop-kasba-blackspot-popup.png"
                page.screenshot(path=str(shot), full_page=True)
                results["screenshots"].append(shot.relative_to(ROOT).as_posix())
                page.locator("#tabBtnDirections").click()
                page.locator("#routeSourceInput").fill("30.3279,79.3214")
                page.locator("#routeDestInput").fill("30.25848,79.44812")
                page.locator("#btnCalculateRoutes").click()
                page.locator("#routeResultsContainer").wait_for(state="visible", timeout=30000)
                page.wait_for_function("document.getElementById('boundaryWarningBanner').innerText.includes('Kasba Ghat')", timeout=30000)
                warning_text = page.locator("#boundaryWarningBanner").inner_text()
                results["kasba_warning_visible"] = "Kasba Ghat" in warning_text
                shot = OUT / "desktop-kasba-route-warning.png"
                page.screenshot(path=str(shot), full_page=True)
                results["screenshots"].append(shot.relative_to(ROOT).as_posix())
                assert results["kasba_warning_visible"], "Kasba Ghat corridor warning absent from route UI"
            page.close()
        results["browser_errors"] = errors
        browser.close()
    results["all_responsive_pass"] = all(v["no_horizontal_overflow"] for v in results["viewports"])
    results["all_layers_toggled"] = True
    (OUT / "browser-qa.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    assert results["all_responsive_pass"], "Horizontal overflow found"
    assert not errors, f"Browser JavaScript errors: {errors}"
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
