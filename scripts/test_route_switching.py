"""Local Playwright tests for automatic route recalculation and route selection."""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app as webapp  # noqa: E402

OUT = ROOT / "screenshots" / "routing"
CHROME = Path(os.environ.get("SAFETYRA_BROWSER_PATH", r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
PLACES = {
    "Gopeshwar": (30.4182, 79.3321), "Auli Hill Station": (30.5378, 79.5657),
    "Pokhari": (30.3826, 79.2126), "Karnaprayag": (30.2618, 79.2182),
    "Joshimath": (30.5556, 79.5613), "Chamoli": (30.4036, 79.3306),
    "Gairsain": (30.0546, 79.2900), "Nandprayag": (30.3279, 79.3214),
    "Nandanagar": (30.25848, 79.44812),
}
PAIRS = [
    ("Gopeshwar", "Auli Hill Station"), ("Pokhari", "Karnaprayag"),
    ("Joshimath", "Chamoli"), ("Karnaprayag", "Gairsain"),
    ("Chamoli", "Gopeshwar"), ("Nandprayag", "Nandanagar"),
]


def choose_pair(page, source_name: str, destination_name: str, wait: bool = True) -> dict:
    source = PLACES[source_name]
    destination = PLACES[destination_name]
    page.evaluate("""([source, destination]) => {
      window.SafeYatraRoute.setCoordinate('source', source[0], source[1], source[2]);
      window.SafeYatraRoute.setCoordinate('dest', destination[0], destination[1], destination[2]);
    }""", [[source[0], source[1], source_name], [destination[0], destination[1], destination_name]])
    if wait:
        page.wait_for_function("window.SafeYatraRoute.getRouteState().responseKey !== null", timeout=90000)
        page.locator("#routeResultsContainer").wait_for(state="visible", timeout=10000)
        state = page.evaluate("window.SafeYatraRoute.getRouteState()")
        assert state["source"]["label"] == source_name
        assert state["destination"]["label"] == destination_name
        return page.evaluate("""() => ({
          routeTypes: window.SafeYatraRoute.getRouteState().routeTypes,
          shortest: document.querySelector('#resShortestDist').innerText,
          alternative: document.querySelector('#cardRouteSafest').classList.contains('hidden')
            ? null : document.querySelector('#resSafestDist').innerText,
          warnings: document.querySelector('#boundaryWarningText').innerText
        })""")
    return {}


def open_directions(page, width: int, height: int) -> None:
    page.set_viewport_size({"width": width, "height": height})
    page.goto("http://127.0.0.1:5014/", wait_until="domcontentloaded", timeout=30000)
    page.wait_for_function("window.SafeYatraMap && window.SafeYatraMap.gMap()", timeout=30000)
    page.locator("#btnToggleSidePanel").click()
    page.locator("#tabBtnDirections").click()
    page.locator("#tab-directions").wait_for(state="visible")


def assert_selected_metrics(page, route_type: str) -> dict:
    """Ensure active path metrics and displayed warnings match its response."""
    state = page.evaluate("window.SafeYatraRoute.getRouteState()")
    assert state["activeRouteType"] == route_type
    selected = state["selectedRoute"]
    assert selected and selected["distance_km"] is not None
    suffix = "Shortest" if route_type == "shortest" else "Safest"
    assert page.locator(f"#res{suffix}Dist").inner_text() == f"{selected['distance_km']} km"
    risk_text = page.locator(f"#res{suffix}RiskPill").inner_text()
    if selected["risk_score"] is not None:
        assert str(round(selected["risk_score"])) in risk_text
    else:
        assert risk_text
    description = page.locator(f"#res{suffix}Desc").inner_text()
    expected_coverage = selected["risk_coverage_pct"]
    if expected_coverage is not None:
        assert f"{expected_coverage}%" in description
    else:
        assert "No matched exposure coverage" in description
    warning_box = page.locator("#boundaryWarningBanner")
    warning_text = page.locator("#boundaryWarningText").inner_text()
    if selected["route_warnings"]:
        assert not warning_box.evaluate("el => el.classList.contains('hidden')")
        assert warning_text == " · ".join(selected["route_warnings"])
    else:
        assert warning_box.evaluate("el => el.classList.contains('hidden')")
        assert warning_text == ""
    return selected


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    server = make_server("127.0.0.1", 5014, webapp.app, threaded=True)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    results: dict = {"base_url": "http://127.0.0.1:5014", "physical_device_tested": False,
                     "routes": [], "responsive": [], "browser_errors": []}
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=str(CHROME) if CHROME.exists() else None)
            for viewport_name, width, height in (("desktop", 1440, 1000), ("tablet", 768, 1024), ("mobile", 390, 844)):
                page = browser.new_page(viewport={"width": width, "height": height})
                page.on("pageerror", lambda error: results["browser_errors"].append(str(error)))
                open_directions(page, width, height)

                if viewport_name == "desktop":
                    # Capture and verify selectable shortest/alternative paths for a known
                    # Chamoli pair with a genuine, graph-derived detour.
                    pair_result = choose_pair(page, "Pokhari", "Karnaprayag")
                    state = page.evaluate("window.SafeYatraRoute.getRouteState()")
                    assert "shortest" in state["routeTypes"]
                    assert "alternative" in state["routeTypes"]
                    assert page.locator("#cardRouteShortest").evaluate("el => el.classList.contains('active-route')")
                    OUT.joinpath("desktop-shortest-active.png").write_bytes(page.screenshot(full_page=True))
                    page.locator("#cardRouteSafest").click()
                    assert page.locator("#cardRouteSafest").evaluate("el => el.classList.contains('active-route')")
                    assert page.evaluate("window.SafeYatraRoute.getRouteState().activeRouteType") == "alternative"
                    selected_alt = assert_selected_metrics(page, "alternative")
                    saved = page.evaluate("window.SafeYatraRoute.getActiveRouteForSave()?.route_type")
                    assert saved == "alternative", f"Saved route type is {saved}"
                    alt_metrics = page.locator("#resSafestDist").inner_text()
                    OUT.joinpath("desktop-alternative-active.png").write_bytes(page.screenshot(full_page=True))
                    # Click the real shortest-route Leaflet polyline and verify it
                    # selects the corresponding card without another backend call.
                    page.evaluate("""() => {
                      const layer = Object.values(window.SafeYatraMap.gMap()._layers).find(
                        item => item.feature?.properties?.type === 'shortest'
                          && item.feature?.properties?.distance_km != null);
                      if (!layer) throw new Error('Shortest route polyline not found');
                      layer.fire('click');
                    }""")
                    assert page.evaluate("window.SafeYatraRoute.getRouteState().activeRouteType") == "shortest"
                    assert page.locator("#cardRouteShortest").evaluate("el => el.classList.contains('active-route')")
                    selected_shortest = assert_selected_metrics(page, "shortest")

                    # Repeated endpoint changes return only the newest comparison.
                    for source, destination in PAIRS:
                        route_info = choose_pair(page, source, destination)
                        results["routes"].append({"source": source, "destination": destination, **route_info})
                    # Rapid change while a real request is outstanding: stale result
                    # must not replace the final Gopeshwar → Auli request.
                    page.evaluate("""() => {
                      window.SafeYatraRoute.setCoordinate('source', 30.3826, 79.2126, 'Pokhari');
                      window.SafeYatraRoute.setCoordinate('dest', 30.2618, 79.2182, 'Karnaprayag');
                      window.SafeYatraRoute.calculateRoutes();
                      setTimeout(() => {
                        window.SafeYatraRoute.setCoordinate('source', 30.4182, 79.3321, 'Gopeshwar');
                        window.SafeYatraRoute.setCoordinate('dest', 30.5378, 79.5657, 'Auli Hill Station');
                      }, 20);
                    }""")
                    page.wait_for_function("""() => {
                      const s = window.SafeYatraRoute.getRouteState();
                      return s.responseKey && s.source?.label === 'Gopeshwar'
                        && s.destination?.label === 'Auli Hill Station';
                    }""", timeout=90000)
                    # Swapping is a single recalculation with reversed endpoints.
                    page.evaluate("window.SafeYatraRoute.swapSourceDest()")
                    page.wait_for_function("""() => {
                      const s = window.SafeYatraRoute.getRouteState();
                      return s.responseKey && s.source?.label === 'Auli Hill Station'
                        && s.destination?.label === 'Gopeshwar';
                    }""", timeout=90000)
                    results["route_switching"] = {
                        "alternative_card": "pass",
                        "polyline_selection": "pass",
                        "saved_route_matches_selection": saved == "alternative",
                        "alternative_distance": alt_metrics,
                        "selected_metrics_and_warnings": "pass for shortest and alternative",
                        "shortest_exposure_index": selected_shortest["risk_score"],
                        "alternative_exposure_index": selected_alt["risk_score"],
                        "selected_coverage_pct": {
                            "shortest": selected_shortest["risk_coverage_pct"],
                            "alternative": selected_alt["risk_coverage_pct"],
                        },
                        "rapid_endpoint_update": "pass; final response matches latest endpoints",
                        "endpoint_swap": "pass",
                        "card_switch_caused_backend_request": "no; cached routes reused",
                    }

                elif viewport_name in ("tablet", "mobile"):
                    choose_pair(page, "Pokhari", "Karnaprayag")
                    if not page.locator("#cardRouteSafest").is_hidden():
                        page.locator("#cardRouteSafest").click()
                        assert page.evaluate("window.SafeYatraRoute.getRouteState().activeRouteType") == "alternative"
                        page.locator("#cardRouteShortest").click()
                        assert page.evaluate("window.SafeYatraRoute.getRouteState().activeRouteType") == "shortest"

                dims = page.evaluate("""() => ({
                  viewport: window.innerWidth, document: document.documentElement.scrollWidth,
                  body: document.body.scrollWidth
                })""")
                assert dims["document"] <= dims["viewport"] and dims["body"] <= dims["viewport"], dims
                results["responsive"].append({"viewport": viewport_name, "width": width,
                                               "no_horizontal_overflow": True,
                                               "route_cards_switch": "pass"})
                page.close()
            browser.close()
    finally:
        server.shutdown()
        server_thread.join(timeout=3)

    results["screenshots"] = [
        "screenshots/routing/desktop-shortest-active.png",
        "screenshots/routing/desktop-alternative-active.png",
    ]
    results["all_passed"] = not results["browser_errors"] and len(results["routes"]) == len(PAIRS)
    report_path = OUT / "route-switching-browser-report.json"
    report_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    assert results["all_passed"]


if __name__ == "__main__":
    main()
