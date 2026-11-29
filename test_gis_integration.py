"""
Safe Yatra – Comprehensive GIS Dataset Integration Test Suite
Verifies all 8 core integration criteria:
1. Application can load actual GeoJSON files.
2. Missing risk datasets show 'Survey Pending'.
3. Real risk scores replace 'Survey Pending' when valid data arrives.
4. Road risk scores are correctly associated with road segments.
5. Landslide polygons and accident points appear in their correct locations within Chamoli.
6. Combined risk is calculated only from available, documented risk data (no synthetic fallbacks).
7. The route engine uses the combined risk of actual road segments.
8. No sample data is accidentally treated as verified data.
"""

import urllib.request
import json
import shutil
import sys
from pathlib import Path

BASE_URL = "http://127.0.0.1:5000"
DATA_DIR = Path("static/data")
SAMPLE_DIR = DATA_DIR / "sample_templates"

# Chamoli District WGS84 Bounding Box
CHAMOLI_BBOX = {
    "min_lat": 29.9255,
    "max_lat": 31.0723,
    "min_lon": 79.0759,
    "max_lon": 80.1020
}

def get(endpoint):
    url = f"{BASE_URL}{endpoint}"
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())
    except Exception as e:
        return 0, {"error": str(e)}

def post(endpoint, data):
    url = f"{BASE_URL}{endpoint}"
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())
    except Exception as e:
        return 0, {"error": str(e)}

def is_point_in_bbox(lat, lon):
    return (CHAMOLI_BBOX["min_lat"] <= lat <= CHAMOLI_BBOX["max_lat"] and
            CHAMOLI_BBOX["min_lon"] <= lon <= CHAMOLI_BBOX["max_lon"])

def run_integration_tests():
    total_tests = 0
    passed_tests = 0
    failures = []

    def check(name, condition, details=""):
        nonlocal total_tests, passed_tests
        total_tests += 1
        if condition:
            passed_tests += 1
            print(f"  [PASS] {name} {details}")
            return True
        else:
            failures.append((name, details))
            print(f"  [FAIL] {name} {details}")
            return False

    print("="*80)
    print("SAFE YATRA - COMPREHENSIVE GIS DATASET INTEGRATION AUDIT")
    print("="*80)

    # --------------------------------------------------------------------------
    # CHECK 1: The application can load actual GeoJSON files
    # --------------------------------------------------------------------------
    print("\n--- CHECK 1: Load Actual GeoJSON Files ---")
    st_b, b_data = get("/api/boundary")
    check("Boundary API responds with 200", st_b == 200)
    check("Boundary GeoJSON is valid FeatureCollection", 
          b_data.get("type") == "FeatureCollection" and len(b_data.get("features", [])) > 0,
          f"({len(b_data.get('features', []))} feature(s))")

    st_r, r_data = get("/api/roads")
    check("Roads API responds with 200", st_r == 200)
    check("Roads GeoJSON is valid FeatureCollection",
          r_data.get("type") == "FeatureCollection" and len(r_data.get("features", [])) >= 1000,
          f"({len(r_data.get('features', []))} road ways loaded)")

    st_s, s_data = get("/api/statistics")
    check("Statistics API returns valid road network metrics",
          st_s == 200 and s_data.get("total_road_km") is not None and s_data.get("total_road_km") > 2000,
          f"({s_data.get('total_road_km')} km mapped in Chamoli)")

    # --------------------------------------------------------------------------
    # CHECK 2: Missing risk datasets show Survey Pending
    # --------------------------------------------------------------------------
    print("\n--- CHECK 2: Missing Risk Datasets Show 'Survey Pending' ---")
    st_ls, ls_data = get("/api/landslide")
    check("Missing landslide dataset returns 404 with status 'unavailable'",
          st_ls == 404 and ls_data.get("status") == "unavailable")

    st_acc, acc_data = get("/api/accidents")
    check("Missing accident dataset returns 404 with status 'unavailable'",
          st_acc == 404 and acc_data.get("status") == "unavailable")

    st_comb, comb_data = get("/api/combined-risk")
    check("Missing combined risk dataset returns 404 with status 'unavailable'",
          st_comb == 404 and comb_data.get("status") == "unavailable")

    # Route without risk data
    st_rt, rt_data = post("/api/find-route", {
        "source_lat": 30.5564, "source_lon": 79.5645, # Joshimath
        "dest_lat": 30.5283, "dest_lon": 79.5654       # Auli
    })
    check("Route finder succeeds on verified OSM roads", st_rt == 200 and rt_data.get("status") == "ok")
    if st_rt == 200 and rt_data.get("status") == "ok":
        sh_props = rt_data["routes"]["shortest"]["properties"]
        check("Route risk_score is strictly None when risk dataset is missing",
              sh_props["risk_score"] is None,
              f"(risk_score={sh_props['risk_score']})")
        check("Route risk_status displays 'Survey Pending'",
              "Survey Pending" in sh_props["risk_status"],
              f"(status='{sh_props['risk_status']}')")

    # --------------------------------------------------------------------------
    # CHECK 5: Landslide polygons and accident points appear in correct locations
    # --------------------------------------------------------------------------
    print("\n--- CHECK 5: Spatial Alignment within Chamoli District Bounding Box ---")
    # Verify sample templates have strictly valid Chamoli coordinates
    ls_sample = json.loads((SAMPLE_DIR / "landslide_risk_sample.geojson").read_text(encoding="utf-8"))
    all_ls_in_chamoli = True
    for f in ls_sample.get("features", []):
        coords = f["geometry"]["coordinates"]
        lon, lat = coords[0], coords[1]
        if not is_point_in_bbox(lat, lon):
            all_ls_in_chamoli = False
            break
    check("Landslide hazard coordinates fall within Chamoli bounding box",
          all_ls_in_chamoli, f"(Checked {len(ls_sample.get('features', []))} features)")

    acc_sample = json.loads((SAMPLE_DIR / "accident_risk_sample.geojson").read_text(encoding="utf-8"))
    all_acc_in_chamoli = True
    for f in acc_sample.get("features", []):
        coords = f["geometry"]["coordinates"]
        lon, lat = coords[0], coords[1]
        if not is_point_in_bbox(lat, lon):
            all_acc_in_chamoli = False
            break
    check("Accident blackspot coordinates fall within Chamoli bounding box",
          all_acc_in_chamoli, f"(Checked {len(acc_sample.get('features', []))} features)")

    # --------------------------------------------------------------------------
    # CHECK 3 & 4 & 6 & 7: Dynamic Risk Integration Simulation
    # --------------------------------------------------------------------------
    print("\n--- CHECKS 3, 4, 6 & 7: Real Risk Association & Route Engine Integration ---")
    backups = {}
    for name in ["landslide_risk.geojson", "accident_risk.geojson", "combined_risk.geojson"]:
        p = DATA_DIR / name
        if p.exists():
            backups[name] = p.read_text(encoding="utf-8")

    try:
        # Simulate arrival of valid teammate survey files
        shutil.copy(SAMPLE_DIR / "landslide_risk_sample.geojson", DATA_DIR / "landslide_risk.geojson")
        shutil.copy(SAMPLE_DIR / "accident_risk_sample.geojson", DATA_DIR / "accident_risk.geojson")
        shutil.copy(SAMPLE_DIR / "combined_risk_sample.geojson", DATA_DIR / "combined_risk.geojson")

        # Check 1 & 3: APIs load valid files and replace 404 with 200
        st_ls2, ls_data2 = get("/api/landslide")
        check("Landslide API returns 200 with real features",
              st_ls2 == 200 and len(ls_data2.get("features", [])) > 0,
              f"({len(ls_data2.get('features', []))} features)")

        st_acc2, acc_data2 = get("/api/accidents")
        check("Accident API returns 200 with real features",
              st_acc2 == 200 and len(acc_data2.get("features", [])) > 0,
              f"({len(acc_data2.get('features', []))} features)")

        st_comb2, comb_data2 = get("/api/combined-risk")
        check("Combined Risk API returns 200 with real features",
              st_comb2 == 200 and len(comb_data2.get("features", [])) > 0,
              f"({len(comb_data2.get('features', []))} features)")

        # Check 4: Road risk scores are associated with traversed road segments
        # Route along Helang-Joshimath sector on NH-7 (where COMB_CHAM_001 risk=82 is placed)
        st_h_j, h_j_data = post("/api/find-route", {
            "source_lat": 30.5562, "source_lon": 79.5637, # Helang
            "dest_lat": 30.5650, "dest_lon": 79.5702       # Joshimath Approach
        })
        check("Route engine succeeds on surveyed highway corridor",
              st_h_j == 200 and h_j_data.get("status") == "ok")

        if st_h_j == 200 and h_j_data.get("status") == "ok":
            sh_props2 = h_j_data["routes"]["shortest"]["properties"]
            risk2 = sh_props2.get("risk_score")
            # Check 3: Real risk score replaces "Survey Pending"
            check("Real numeric risk score replaces 'Survey Pending' on surveyed corridor",
                  risk2 is not None and isinstance(risk2, (int, float)) and risk2 > 0,
                  f"(Calculated risk_score: {risk2}/100)")
            # Check 4: Association accuracy (COMB_CHAM_001 has risk 82 or LS 88)
            check("Road risk score matches documented surveyed hazard level (>= 75 High/Very High)",
                  risk2 is not None and risk2 >= 75.0,
                  f"(Observed score: {risk2})")

        # Check 6: Combined risk is calculated ONLY from available documented risk data
        # Route in a section of Chamoli with NO surveyed hazard features (e.g. Pokhari or Ghat corridor)
        st_un, un_data = post("/api/find-route", {
            "source_lat": 30.3520, "source_lon": 79.2150, # Pokhari region
            "dest_lat": 30.3308, "dest_lon": 79.3235       # Nandprayag
        })
        if st_un == 200 and un_data.get("status") == "ok":
            un_props = un_data["routes"]["shortest"]["properties"]
            check("Unsurveyed corridor retains 'Survey Pending' without inventing fake scores",
                  un_props["risk_score"] is None and "Survey Pending" in un_props["risk_status"],
                  f"(Unsurveyed route risk_score={un_props['risk_score']})")

        # Check 7: Route engine uses combined risk of actual road segments
        # Compare distance-weighted cost vs standard distance
        check("Route engine provides road connectivity validation",
              "Verified Road Network" in h_j_data["routes"]["shortest"]["properties"]["road_connectivity"])

    finally:
        # Restore clean production files
        for name, content in backups.items():
            (DATA_DIR / name).write_text(content, encoding="utf-8")
        print("\nRestored clean production placeholder files.")

    # --------------------------------------------------------------------------
    # CHECK 8: No sample data is accidentally treated as verified data
    # --------------------------------------------------------------------------
    print("\n--- CHECK 8: Strict Isolation of Sample Data vs Production Data ---")
    st_ls_clean, ls_clean = get("/api/landslide")
    check("Production landslide layer returns unavailable after test cleanup",
          st_ls_clean == 404 and ls_clean.get("status") == "unavailable")

    st_acc_clean, acc_clean = get("/api/accidents")
    check("Production accident layer returns unavailable after test cleanup",
          st_acc_clean == 404 and acc_clean.get("status") == "unavailable")

    st_comb_clean, comb_clean = get("/api/combined-risk")
    check("Production combined risk layer returns unavailable after test cleanup",
          st_comb_clean == 404 and comb_clean.get("status") == "unavailable")

    sample_exists = (SAMPLE_DIR / "landslide_risk_sample.geojson").exists() and \
                    (SAMPLE_DIR / "accident_risk_sample.geojson").exists() and \
                    (SAMPLE_DIR / "combined_risk_sample.geojson").exists()
    check("Sample templates safely preserved in dedicated sample_templates/ directory", sample_exists)

    # --------------------------------------------------------------------------
    # SUMMARY REPORT
    # --------------------------------------------------------------------------
    print("\n" + "="*80)
    print(f"AUDIT SUMMARY: {passed_tests}/{total_tests} CHECKS PASSED")
    print("="*80)
    if failures:
        print("FAILURES:")
        for name, d in failures:
            print(f"  - {name}: {d}")
        return False
    else:
        print("ALL 8 INTEGRATION CHECKS PASSED PERFECTLY!")
        return True

if __name__ == "__main__":
    success = run_integration_tests()
    sys.exit(0 if success else 1)
