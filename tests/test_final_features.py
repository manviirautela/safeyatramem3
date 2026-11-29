import unittest
import networkx as nx
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
import uuid

import app as webapp
from database import Base, User, dispose_engines, get_engine, session_scope


class FinalFeatureTests(unittest.TestCase):
  def test_health_endpoint_is_ready(self):
    response = webapp.app.test_client().get("/healthz")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.json["status"], "ok")


  def test_blackspot_corridor_is_official_and_unplottable_site_stays_unlocated(self):
    response = webapp.app.test_client().get("/api/accidents")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.json["status"], "partial_verified_blackspots")
    self.assertEqual(len(response.json["features"]), 1)
    feature = response.json["features"][0]
    self.assertEqual(feature["geometry"]["type"], "LineString")
    self.assertEqual(feature["properties"]["chainage_km"], "17.000–17.750")
    self.assertEqual(feature["properties"]["geometry_status"], "approximate_chainage_on_OSM_route")
    self.assertIsNone(feature["properties"]["accident_count"])
    candidates = response.json["documented_candidates"]
    self.assertEqual(len(candidates), 2)
    self.assertTrue(all(row["latitude"] is None and row["longitude"] is None for row in candidates))
    self.assertEqual(candidates[1]["official_gis_coordinate"], [30.0, 79.0])
    self.assertEqual(candidates[1]["coordinate_status"], "unlocated_official_placeholder_coordinate")
    self.assertTrue(all(row["accident_count"] is None for row in candidates))


  def test_combined_risk_explains_missing_road_level_accidents(self):
    response = webapp.app.test_client().get("/api/combined-risk")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.json["status"], "unavailable")
    self.assertEqual(response.json["features"], [])
    self.assertFalse(response.json["available_inputs"]["road_linked_accident_records"])
    self.assertIn("road-linked accident", response.json["message"])


  def test_unavailable_composite_is_removed_from_map_and_documented_in_methodology(self):
    client = webapp.app.test_client()
    home = client.get("/").get_data(as_text=True)
    methodology = client.get("/about").get_data(as_text=True)
    self.assertNotIn("chkLayerCombined", home)
    self.assertNotIn("Combined Road Risk Segments", home)
    self.assertIn("Combined Road Risk Methodology Limitation", methodology)
    self.assertIn("does not publish a combined road-risk score", methodology)


  def test_statistics_separate_crash_points_from_blackspot_sections(self):
    response = webapp.app.test_client().get("/api/statistics")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.json["accident_points"], 0)
    self.assertEqual(response.json["official_blackspot_sections_mapped"], 1)


  def test_nandprayag_ghat_route_warns_near_official_blackspot_corridor(self):
    client = webapp.app.test_client()
    response = client.post("/api/find-route", json={
      "source_lat": 30.3279, "source_lon": 79.3214,
      "dest_lat": 30.25848, "dest_lon": 79.44812, "lambda": 0.5,
    })
    self.assertEqual(response.status_code, 200)
    self.assertTrue(any("Kasba Ghat" in message for message in response.json["route_warnings"]))


  def test_risk_weight_can_select_longer_lower_exposure_path(self):
    graph = nx.Graph()
    # Short route: 10 km at index 90. Longer bypass: 12 km at index 10.
    graph.add_edge("s", "t", distance=10_000, risk_score=90)
    graph.add_edge("s", "a", distance=6_000, risk_score=10)
    graph.add_edge("a", "t", distance=6_000, risk_score=10)
    for _, _, data in graph.edges(data=True):
        data["distance_cost"] = webapp.risk_edge_cost(data["distance"], data["risk_score"], 0)
        data["risk_cost"] = webapp.risk_edge_cost(data["distance"], data["risk_score"], 0.5)
    self.assertEqual(nx.dijkstra_path(graph, "s", "t", weight="distance_cost"), ["s", "t"])
    self.assertEqual(nx.dijkstra_path(graph, "s", "t", weight="risk_cost"), ["s", "a", "t"])
    self.assertEqual(webapp.risk_edge_cost(1_000, None, 1.5), 1_000)


  def test_location_search_rejects_out_of_district_coordinate(self):
    response = webapp.app.test_client().get("/api/search?q=29.6433%2C79.4322")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.json, [])

  def test_geocoding_input_validation(self):
    client=webapp.app.test_client()
    self.assertEqual(client.get('/api/search?q='+('x'*121)).status_code,400)
    self.assertEqual(client.get('/api/reverse-geocode?lat=nan&lon=79.3').status_code,400)
    self.assertEqual(client.get('/api/reverse-geocode?lat=30.4&lon=200').status_code,400)

  def test_password_hashing_uses_scrypt(self):
    encoded = webapp._hash_pw("demonstration-password")
    self.assertTrue(encoded.startswith("scrypt:"))
    self.assertEqual(webapp._verify_pw("demonstration-password", encoded), (True, False))
    self.assertEqual(webapp._verify_pw("incorrect", encoded), (False, False))

  def test_login_session_cookie_flags_and_session_refresh(self):
    original = webapp.app.config.get("DATABASE_URL")
    with tempfile.TemporaryDirectory() as folder:
      try:
        database_url = "sqlite:///" + (Path(folder) / "users.sqlite").as_posix()
        webapp.app.config["DATABASE_URL"] = database_url
        dispose_engines()
        Base.metadata.create_all(get_engine(database_url))
        with session_scope(database_url) as dbs:
          dbs.add(User(id=uuid.uuid4(), full_name="Member", email="member@example.test", password_hash=webapp._hash_pw("SafeYatra-password-42")))
        client = webapp.app.test_client()
        csrf = client.get("/api/auth/me").json["csrf_token"]
        with client.session_transaction() as sess:
          sess["prelogin"] = "stale"
        response = client.post("/api/auth/login",json={"email":"member@example.test","password":"SafeYatra-password-42"}, headers={"X-CSRF-Token":csrf})
        self.assertEqual(response.status_code,200)
        self.assertEqual(client.get("/api/auth/me").json["email"],"member@example.test")
        cookie=response.headers.get("Set-Cookie","").lower()
        self.assertIn("httponly",cookie)
        self.assertIn("samesite=lax",cookie)
        with client.session_transaction() as sess: self.assertNotIn("prelogin",sess)
      finally:
        webapp.app.config["DATABASE_URL"] = original
        dispose_engines()

  def test_production_requires_environment_secret(self):
    env=os.environ.copy(); env["APP_ENV"]="production"; env.pop("SECRET_KEY",None)
    result=subprocess.run([sys.executable,"-c","import app"],cwd=webapp.BASE_DIR,env=env,capture_output=True,text=True)
    self.assertNotEqual(result.returncode,0)
    self.assertIn("SECRET_KEY must be configured",result.stderr)


if __name__ == "__main__":
    unittest.main()
