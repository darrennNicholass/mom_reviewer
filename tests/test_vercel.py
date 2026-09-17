"""Serverless behavior and source packaging checks; no deployment required."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from fastapi.testclient import TestClient
from app.auth import SignedMemberGate, COOKIE, SESSION_SECONDS
from app.config import Settings, get_settings
from app.main import create_app

PASSWORD = "synthetic-serverless-password"


class VercelTests(unittest.TestCase):
    def tearDown(self):
        get_settings.cache_clear()

    def test_serverless_paths_limits_and_secure_defaults(self):
        with patch.dict(os.environ, {"VERCEL": "1", "APP_ENV": "development", "APP_RUNTIME": "local",
                                     "MAX_UPLOAD_MB": "25", "MEMBER_PASSWORD": PASSWORD,
                                     "LLM_BASE_URL": "https://example.invalid/v1", "EMBEDDING_MODEL_DIR": "model_assets",
                                     "REFERENCE_BUNDLE_PATH": "data/private.zip"}):
            get_settings.cache_clear()
            settings = get_settings()
            self.assertTrue(settings.production)
            self.assertTrue(settings.serverless)
            self.assertEqual(settings.max_upload_bytes, 4 * 1024 * 1024)
            self.assertEqual(settings.reference_bundle, Path(tempfile.gettempdir()) / "mom-reviewer/reference.zip")
            self.assertEqual(settings.model_dir, ROOT / "model_assets")

    def test_cookie_survives_cold_start_and_rejects_tampering_expiry_and_rotation(self):
        first, second = SignedMemberGate(PASSWORD), SignedMemberGate(PASSWORD)
        with patch("app.auth.time.time", return_value=1000):
            token = first.login(PASSWORD, "synthetic-client")
            self.assertTrue(second.authenticated(token))
            self.assertFalse(second.authenticated(token[:-1] + ("0" if token[-1] != "0" else "1")))
            self.assertFalse(second.authenticated("2000.invalid.invalid"))
            self.assertFalse(SignedMemberGate(PASSWORD + "rotated").authenticated(token))
            self.assertFalse(SignedMemberGate("").authenticated(token))
            self.assertNotIn(PASSWORD, token)
        with patch("app.auth.time.time", return_value=1000 + SESSION_SECONDS):
            self.assertFalse(second.authenticated(token))

    def test_cross_instance_http_auth_and_browser_logout(self):
        settings = Settings(reference_bundle=ROOT / "missing-bundle", model_dir=ROOT / "missing-model",
                            member_password=PASSWORD, serverless=True, production=True)
        with TestClient(create_app(settings), base_url="https://testserver") as first:
            response = first.post("/auth/login", json={"password": PASSWORD})
            self.assertEqual(response.status_code, 200)
            token = first.cookies.get(COOKIE)
        with TestClient(create_app(settings), base_url="https://testserver") as second:
            second.cookies.set(COOKIE, token)
            self.assertTrue(second.get("/auth/session").json()["authenticated"])
            # Set the browser cookie through HTTP to test domain/path deletion.
            second.cookies.clear()
            second.post("/auth/login", json={"password": PASSWORD})
            self.assertEqual(second.post("/auth/logout").status_code, 200)
            self.assertFalse(second.get("/auth/session").json()["authenticated"])
            self.assertEqual(second.post("/review").status_code, 401)

    def test_root_requirements_are_parseable_and_match_backend(self):
        def pins(path):
            entries = []
            for line in path.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    entries.append(stripped)
            return entries

        root_pins = pins(ROOT / "requirements.txt")
        backend_pins = pins(ROOT / "backend/requirements.txt")
        # Vercel's dependency discovery cannot follow "-r" includes, so the root
        # file must list real pins. Duplication is only safe if it cannot drift.
        self.assertEqual(root_pins, backend_pins)
        self.assertTrue(root_pins)
        for entry in root_pins:
            self.assertNotIn("-r", entry.split("=")[0])
            self.assertRegex(entry, r"^[A-Za-z0-9_.\-]+==[0-9][0-9A-Za-z.\-]*$")
        # No byte-order mark: Vercel reports unparseable requirements otherwise.
        self.assertFalse((ROOT / "requirements.txt").read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_root_entrypoint_and_packaging_configuration(self):
        configuration = json.loads((ROOT / "vercel.json").read_text())
        self.assertEqual(configuration["framework"], "fastapi")
        self.assertEqual(configuration["functions"]["index.py"]["maxDuration"], 300)
        self.assertIn("prepare_model.py", configuration["buildCommand"])
        exclusions = configuration["functions"]["index.py"]["excludeFiles"]
        for private in ("data/**", "output/**", ".env", ".git/**", "**/*.pdf"):
            self.assertIn(private, exclusions)
        self.assertEqual((ROOT / ".python-version").read_text().strip(), "3.12")
        self.assertFalse((ROOT / "render.yaml").exists())
        import index
        self.assertIsNotNone(index.app)


if __name__ == "__main__":
    unittest.main()
