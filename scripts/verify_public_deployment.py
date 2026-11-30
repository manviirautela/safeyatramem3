"""Public Render regression for live routing and route selection.

Run with: python scripts/verify_public_deployment.py
This test does not sign in, create accounts, or save user records.
"""
from __future__ import annotations

import json
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "https://safeyatra-chamoli.onrender.com"
OUT = Path(__file__).resolve().parents[1] / "screenshots" / "routing" / "public"
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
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


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    report: dict = {"base_url": BASE, "routes": [], "console_errors": [], "physical_device_tested": False}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, executable_path=str(CHROME) if CHROME.exists() else None)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: report["console_errors"].append(str(error)))
        api_responses = []
        page.on("response", lambda response: api_responses.append(response.status)
                if response.url.endswith("/api/find-route") else None)
        response = page.goto(BASE, wait_until="domcontentloaded", timeout=120_000)
        report["home_status"] = response.status if response else None
        page.wait_for_function("window.SafeYatraMap && window.SafeYatraMap.gMap()", timeout=120_000)
        page.locator("#btnToggleSidePanel").click()
        page.locator("#tabBtnDirections").click()
        page.locator("#tab-directions").wait_for(state="visible", timeout=20_000)

        def choose(source_name: str, destination_name: str) -> dict:
            source, destination = PLACES[source_name], PLACES[destination_name]
            page.evaluate("""([source, destination]) => {
              window.SafeYatraRoute.setCoordinate('source', source[0], source[1], source[2]);
              window.SafeYatraRoute.setCoordinate('dest', destination[0], destination[1], destination[2]);
            }""", [[*source, source_name], [*destination, destination_name]])
            page.wait_for_function("""([sourceName, destinationName]) => {
              const state = window.SafeYatraRoute.getRouteState();
              return state.responseKey && state.source?.label === sourceName
                && state.destination?.label === destinationName;
            }""", arg=[source_name, destination_name], timeout=120_000)
            state = page.evaluate("window.SafeYatraRoute.getRouteState()")
            comparison = state.get("cachedRoutes") or {}
            alternative_visible = not page.locator("#cardRouteSafest").evaluate(
                "el => el.classList.contains('hidden')")
            return {
                "source": source_name, "destination": destination_name,
                "route_types": state["routeTypes"],
                "shortest_display": page.locator("#resShortestDist").inner_text(),
                "alternative_display": page.locator("#resSafestDist").inner_text() if alternative_visible else None,
                "route_api_status": api_responses[-1] if api_responses else None,
            }

        for pair in PAIRS:
            report["routes"].append(choose(*pair))

        choose("Pokhari", "Karnaprayag")
        state = page.evaluate("window.SafeYatraRoute.getRouteState()")
        assert "alternative" in state["routeTypes"], state["routeTypes"]
        assert page.locator("#cardRouteShortest").evaluate("el => el.classList.contains('active-route')")
        OUT.joinpath("public-pokhari-shortest.png").write_bytes(page.screenshot(full_page=True))
        posts_before_switch = len(api_responses)
        page.locator("#cardRouteSafest").click()
        alternative_state = page.evaluate("window.SafeYatraRoute.getRouteState()")
        assert alternative_state["activeRouteType"] == "alternative"
        assert page.locator("#cardRouteSafest").evaluate("el => el.classList.contains('active-route')")
        alternative = alternative_state["selectedRoute"]
        assert page.locator("#resSafestDist").inner_text() == f"{alternative['distance_km']} km"
        assert len(api_responses) == posts_before_switch, "cached route selection triggered another API request"
        OUT.joinpath("public-pokhari-alternative.png").write_bytes(page.screenshot(full_page=True))

        page.evaluate("""() => {
          const line = Object.values(window.SafeYatraMap.gMap()._layers).find(layer =>
            layer.feature?.properties?.type === 'shortest'
              && layer.feature?.properties?.distance_km != null);
          if (!line) throw new Error('Shortest route polyline missing');
          line.fire('click');
        }""")
        shortest_state = page.evaluate("window.SafeYatraRoute.getRouteState()")
        assert shortest_state["activeRouteType"] == "shortest"
        assert page.evaluate("window.SafeYatraRoute.getActiveRouteForSave()?.route_type") == "shortest"
        report["route_switching"] = {
            "card_selection": "passed", "polyline_selection": "passed",
            "selected_distance_matches": "passed", "saved_route_matches_selection": "passed",
            "extra_api_requests_on_selection": len(api_responses) - posts_before_switch,
            "shortest_exposure_index": shortest_state["selectedRoute"]["risk_score"],
            "alternative_exposure_index": alternative["risk_score"],
            "shortest_coverage_pct": shortest_state["selectedRoute"]["risk_coverage_pct"],
            "alternative_coverage_pct": alternative["risk_coverage_pct"],
            "shortest_warnings": shortest_state["selectedRoute"]["route_warnings"],
            "alternative_warnings": alternative["route_warnings"],
        }

        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth && document.body.scrollWidth <= innerWidth")
        page.locator("#cardRouteSafest").click()
        assert page.evaluate("window.SafeYatraRoute.getRouteState().activeRouteType") == "alternative"
        OUT.joinpath("public-mobile-alternative.png").write_bytes(page.screenshot(full_page=True))
        report["mobile_browser_emulation"] = {"viewport_width": 390, "route_card_switch": "passed", "no_horizontal_overflow": True}
        report["route_api_response_statuses"] = api_responses
        report["all_passed"] = (report["home_status"] == 200 and not report["console_errors"]
                                and api_responses and all(status == 200 for status in api_responses))
        browser.close()

    OUT.joinpath("public-deployment-test-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not report["all_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
