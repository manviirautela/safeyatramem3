import json
import tempfile
import threading
import unittest
from pathlib import Path

from sqlalchemy import select

import app as webapp
from database import Base, User, dispose_engines, get_engine, session_scope


class DatabaseAuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        db_path = Path(self.temp.name) / "safe-yatra-test.sqlite"
        self.database_url = f"sqlite:///{db_path.as_posix()}"
        self.previous_url = webapp.app.config.get("DATABASE_URL")
        self.previous_testing = webapp.app.config.get("TESTING")
        webapp.app.config.update(DATABASE_URL=self.database_url, TESTING=True)
        dispose_engines()
        Base.metadata.create_all(get_engine(self.database_url))
        with webapp._RATE_LIMIT_LOCK:
            webapp._RATE_LIMITS.clear()
        self.client = webapp.app.test_client()
        self.csrf = self.client.get("/api/auth/me").json["csrf_token"]

    def tearDown(self):
        webapp.app.config.update(DATABASE_URL=self.previous_url, TESTING=self.previous_testing)
        dispose_engines()
        self.temp.cleanup()

    def post(self, client, path, payload):
        token = client.get("/api/auth/me").json["csrf_token"]
        return client.post(path, json=payload, headers={"X-CSRF-Token": token})

    def signup(self, client=None, email="user@example.test", name="Test User"):
        return self.post(client or self.client, "/api/auth/signup", {"name": name, "email": email, "password": "SafeYatra-password-42"})

    def test_registration_case_insensitive_uniqueness_and_hashing(self):
        response = self.signup(email="Person@Example.test")
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["email"], "person@example.test")
        duplicate = self.signup(email="PERSON@example.test")
        self.assertEqual(duplicate.status_code, 409)
        with session_scope(self.database_url) as dbs:
            row = dbs.scalar(select(User).where(User.email == "person@example.test"))
            self.assertTrue(row.password_hash.startswith("scrypt:"))
            self.assertNotEqual(row.password_hash, "SafeYatra-password-42")

    def test_authentication_logout_and_session_relogin(self):
        self.assertEqual(self.signup().status_code, 200)
        client = self.client
        bad = self.post(client, "/api/auth/login", {"email": "user@example.test", "password": "incorrect-password"})
        self.assertEqual(bad.status_code, 401)
        token = client.get("/api/auth/me").json["csrf_token"]
        logout = client.post("/api/auth/logout", headers={"X-CSRF-Token": token})
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(client.get("/api/auth/me").json["status"], "guest")
        good = self.post(client, "/api/auth/login", {"email": "USER@example.test", "password": "SafeYatra-password-42"})
        self.assertEqual(good.status_code, 200)
        self.assertEqual(client.get("/api/auth/me").json["status"], "ok")

    def test_input_validation_csrf_and_email_injection(self):
        invalid = self.signup(email="x' OR 1=1--")
        self.assertEqual(invalid.status_code, 400)
        short_password = self.post(self.client, "/api/auth/signup", {"name": "Test", "email": "short@example.test", "password": "short"})
        self.assertEqual(short_password.status_code, 400)
        csrf_missing = self.client.post("/api/auth/signup", json={"name": "X", "email": "x@example.test", "password": "SafeYatra-password-42"})
        self.assertEqual(csrf_missing.status_code, 403)

    def test_saved_places_history_deletion_and_user_isolation(self):
        self.assertEqual(self.signup(email="a@example.test").status_code, 200)
        place = self.post(self.client, "/api/auth/save-place", {"name": "Gopeshwar", "lat": 30.402, "lon": 79.32})
        self.assertEqual(place.status_code, 200, place.json)
        outside = self.post(self.client, "/api/auth/save-place", {"name": "Outside", "lat": 28.6, "lon": 77.2})
        self.assertEqual(outside.status_code, 400)
        self.assertEqual(self.post(self.client, "/api/auth/log-search", {"query": "Gopeshwar", "selected_location": {"name": "Gopeshwar", "lat": 30.402, "lon": 79.32}}).status_code, 200)
        b = webapp.app.test_client()
        self.assertEqual(self.signup(client=b, email="b@example.test", name="Other User").status_code, 200)
        foreign_delete = b.delete(f"/api/auth/saved-places/{place.json['place']['id']}", headers={"X-CSRF-Token": b.get("/api/auth/me").json["csrf_token"]})
        self.assertEqual(foreign_delete.status_code, 404)
        self.assertEqual(len(b.get("/api/auth/me").json["saved_places"]), 0)
        self.assertEqual(len(self.client.get("/api/auth/me").json["saved_places"]), 1)
        clear = self.client.delete("/api/auth/search-history", headers={"X-CSRF-Token": self.client.get("/api/auth/me").json["csrf_token"]})
        self.assertEqual(clear.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").json["search_history"], [])
        delete_place = self.client.delete(f"/api/auth/saved-places/{place.json['place']['id']}", headers={"X-CSRF-Token": self.client.get("/api/auth/me").json["csrf_token"]})
        self.assertEqual(delete_place.status_code, 200)

    def test_signed_actual_route_can_be_saved_and_reloaded_after_new_client_login(self):
        self.assertEqual(self.signup().status_code, 200)
        calculated = self.client.post("/api/find-route", json={
            "source_lat": 30.4088, "source_lon": 79.3185,
            "dest_lat": 30.402, "dest_lon": 79.32,
            "source_label": "Chamoli", "destination_label": "Gopeshwar", "lambda": 0.5,
        })
        self.assertEqual(calculated.status_code, 200, calculated.json)
        token = self.client.get("/api/auth/me").json["csrf_token"]
        feature = calculated.json["routes"]["shortest"]
        saved = self.client.post("/api/auth/save-route", json={"route_type": "shortest", "route": feature, "context": calculated.json["save_context"]}, headers={"X-CSRF-Token": token})
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertGreaterEqual(saved.json["route"]["distance_km"], 0)
        tampered = json.loads(json.dumps(feature)); tampered["properties"]["risk_score"] = 99
        rejected = self.client.post("/api/auth/save-route", json={"route_type": "shortest", "route": tampered, "context": calculated.json["save_context"]}, headers={"X-CSRF-Token": token})
        self.assertEqual(rejected.status_code, 400)
        restarted_client = webapp.app.test_client()
        csrf = restarted_client.get("/api/auth/me").json["csrf_token"]
        login = restarted_client.post("/api/auth/login", json={"email": "user@example.test", "password": "SafeYatra-password-42"}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(login.status_code, 200)
        self.assertEqual(len(restarted_client.get("/api/auth/me").json["saved_routes"]), 1)

    def test_database_outage_is_controlled_and_health_remains_available(self):
        self.assertEqual(self.signup().status_code, 200)
        webapp.app.config["DATABASE_URL"] = None
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        response = self.client.get("/api/auth/me")
        self.assertEqual(response.status_code, 503)

    def test_concurrent_account_writes(self):
        results = []
        def create(index):
            client = webapp.app.test_client()
            client.get("/api/auth/me")
            results.append(self.signup(client=client, email=f"concurrent{index}@example.test").status_code)
        threads = [threading.Thread(target=create, args=(index,)) for index in range(4)]
        for thread in threads: thread.start()
        for thread in threads: thread.join(timeout=10)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(results, [200] * 4)


if __name__ == "__main__":
    unittest.main()
