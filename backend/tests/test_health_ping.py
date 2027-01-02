"""
Unit tests for lightweight keep-alive health routes and keep-alive target URL resolution.
"""

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app


class TestKeepAliveHealthRoutes(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_api_health_ping_get_and_head(self):
        resp_get = self.client.get("/api/health/ping")
        self.assertEqual(resp_get.status_code, 200)
        body = resp_get.json()
        self.assertEqual(body["status"], "ok")
        self.assertIn("uptime_seconds", body)

        resp_head = self.client.head("/api/health/ping")
        self.assertEqual(resp_head.status_code, 200)

    def test_root_health_alias_get_and_head(self):
        resp_get = self.client.get("/health")
        self.assertEqual(resp_get.status_code, 200)
        self.assertEqual(resp_get.json()["status"], "ok")

        resp_head = self.client.head("/health")
        self.assertEqual(resp_head.status_code, 200)

    def test_keep_alive_target_url_resolution(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RENDER_EXTERNAL_URL", None)
            s_local = Settings(KEEP_ALIVE_URL="")
            self.assertEqual(s_local.keep_alive_target_url, "")

            s_origin = Settings(KEEP_ALIVE_URL="https://mits-chat-bot-backend.onrender.com/")
            self.assertEqual(
                s_origin.keep_alive_target_url,
                "https://mits-chat-bot-backend.onrender.com/api/health/ping",
            )

        with patch.dict(os.environ, {"RENDER_EXTERNAL_URL": "https://mits-chat-bot-backend.onrender.com"}):
            s_render = Settings(KEEP_ALIVE_URL="")
            self.assertEqual(
                s_render.keep_alive_target_url,
                "https://mits-chat-bot-backend.onrender.com/api/health/ping",
            )


if __name__ == "__main__":
    unittest.main()
