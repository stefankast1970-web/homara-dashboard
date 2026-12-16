import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as homara


class TailscaleAuthTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.auth_file = Path(self.temp_dir.name) / "tailscale_auth.json"
        self.auth_file.write_text(
            json.dumps({"allowed_users": ["owner@example.com"]}),
            encoding="utf-8",
        )
        self.path_patch = patch.object(homara, "TAILSCALE_AUTH_FILE", self.auth_file)
        self.path_patch.start()
        self.client = homara.app.test_client()

    def tearDown(self):
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def test_healthcheck_is_available_without_identity(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"ok": True})

    def test_direct_access_without_tailscale_identity_is_denied(self):
        response = self.client.get("/api/notes")
        self.assertEqual(response.status_code, 401)
        self.assertFalse(response.get_json()["ok"])

    def test_unknown_tailscale_identity_is_denied(self):
        response = self.client.get(
            "/api/notes",
            headers={"Tailscale-User-Login": "other@example.com"},
        )
        self.assertEqual(response.status_code, 403)

    def test_allowed_tailscale_identity_can_access_homara(self):
        response = self.client.get(
            "/api/notes",
            headers={"Tailscale-User-Login": "OWNER@example.com"},
        )
        self.assertEqual(response.status_code, 200)

    def test_missing_allowlist_fails_closed(self):
        with patch.object(homara, "TAILSCALE_AUTH_FILE", Path(self.temp_dir.name) / "missing.json"):
            response = self.client.get(
                "/api/notes",
                headers={"Tailscale-User-Login": "owner@example.com"},
            )
        self.assertEqual(response.status_code, 503)

    def test_security_headers_are_present(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")


if __name__ == "__main__":
    unittest.main()
