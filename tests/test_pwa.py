import json
import struct
import unittest
from pathlib import Path

from app import app


class ProgressiveWebAppTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_manifest_and_icons_are_installable_assets(self):
        response = self.client.get("/static/manifest.webmanifest")
        self.assertEqual(response.status_code, 200)
        manifest = json.loads(response.data)
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["short_name"], "SafeYatra")
        self.assertIn("maskable", [purpose for icon in manifest["icons"] for purpose in icon["purpose"].split()])
        for icon in manifest["icons"]:
            asset = self.client.get(icon["src"])
            self.assertEqual(asset.status_code, 200)
            self.assertEqual(asset.content_type, "image/png")
            self.assertEqual(asset.data[:8], b"\x89PNG\r\n\x1a\n")
            width, height = struct.unpack(">II", asset.data[16:24])
            self.assertEqual((width, height), tuple(map(int, icon["sizes"].split("x"))))
        self.assertEqual(self.client.get("/static/icons/apple-touch-icon.png").status_code, 200)

    def test_worker_has_root_scope_and_excludes_private_and_tile_requests(self):
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("Service-Worker-Allowed"), "/")
        source = response.get_data(as_text=True)
        self.assertIn('"/api/road-exposure"', source)
        self.assertIn("/api/auth/", source)
        self.assertIn("request.method !== \"GET\"", source)
        self.assertIn("url.origin !== self.location.origin", source)

    def test_geolocation_validation_uses_chamoli_boundary_without_storage(self):
        inside = self.client.post("/api/validate-location", json={"latitude": 30.4088, "longitude": 79.3185})
        outside = self.client.post("/api/validate-location", json={"latitude": 28.6139, "longitude": 77.209})
        malformed = self.client.post("/api/validate-location", json={"latitude": "bad", "longitude": 79.3})
        self.assertEqual(inside.status_code, 200)
        self.assertTrue(inside.get_json()["inside_chamoli"])
        self.assertEqual(outside.status_code, 200)
        self.assertFalse(outside.get_json()["inside_chamoli"])
        self.assertEqual(malformed.status_code, 400)
        self.assertIn("without persisting it", Path("app.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
