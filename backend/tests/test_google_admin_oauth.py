"""
Unit tests for Admin Google OAuth security (/auth/google/login, /callback, /verify).
"""

import unittest
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

from app.api import admin as admin_api


class _MockResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self):
        return self._payload


class _MockAsyncClientFactory:
    def __init__(self, userinfo_payload: dict):
        self._userinfo = userinfo_payload

    def __call__(self, *args, **kwargs):
        userinfo = self._userinfo

        class _Client:
            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def post(self, url, **kwargs):
                return _MockResponse(200, {"access_token": "mock-google-token"})

            async def get(self, url, **kwargs):
                return _MockResponse(200, userinfo)

        return _Client()


class TestGoogleAdminOAuthSecurity(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        admin_api._CONSUMED_GOOGLE_OAUTH_NONCES.clear()

    async def test_login_sets_valid_single_use_state(self):
        resp = await admin_api.google_oauth_login()
        self.assertEqual(resp.status_code, 307)
        location = resp.headers["location"]
        parsed = urlparse(location)
        qs = parse_qs(parsed.query)
        self.assertIn("state", qs)
        state = qs["state"][0]
        self.assertTrue(admin_api._validate_google_oauth_state(state))
        # Replay of the same state must fail
        self.assertFalse(admin_api._validate_google_oauth_state(state))

    async def test_callback_rejects_missing_or_invalid_state(self):
        resp = await admin_api.google_oauth_callback(code="abc", state=None)
        self.assertEqual(resp.status_code, 307)
        self.assertIn("error=invalid_state", resp.headers["location"])

        resp_bad = await admin_api.google_oauth_callback(code="abc", state="forged.jwt.state")
        self.assertEqual(resp_bad.status_code, 307)
        self.assertIn("error=invalid_state", resp_bad.headers["location"])

    async def test_callback_fails_closed_when_allowed_emails_empty(self):
        state = admin_api._create_google_oauth_state()
        userinfo = {"email": "someone@gmail.com", "email_verified": True, "name": "Test"}
        with patch.object(admin_api.settings, "GOOGLE_ALLOWED_EMAILS", ""), \
             patch.object(admin_api.httpx, "AsyncClient", _MockAsyncClientFactory(userinfo)):
            resp = await admin_api.google_oauth_callback(code="code-123", state=state)
        self.assertEqual(resp.status_code, 307)
        self.assertIn("error=unauthorized_email", resp.headers["location"])

    async def test_callback_rejects_unverified_email(self):
        state = admin_api._create_google_oauth_state()
        userinfo = {"email": "admin@mitsgwalior.in", "email_verified": False, "name": "Admin"}
        with patch.object(admin_api.settings, "GOOGLE_ALLOWED_EMAILS", "admin@mitsgwalior.in"), \
             patch.object(admin_api.httpx, "AsyncClient", _MockAsyncClientFactory(userinfo)):
            resp = await admin_api.google_oauth_callback(code="code-123", state=state)
        self.assertEqual(resp.status_code, 307)
        self.assertIn("error=unverified_email", resp.headers["location"])

    async def test_callback_allows_verified_whitelisted_admin(self):
        state = admin_api._create_google_oauth_state()
        userinfo = {"email": "Admin@mitsgwalior.in", "email_verified": True, "name": "Admin"}
        with patch.object(admin_api.settings, "GOOGLE_ALLOWED_EMAILS", "admin@mitsgwalior.in"), \
             patch.object(admin_api.httpx, "AsyncClient", _MockAsyncClientFactory(userinfo)):
            resp = await admin_api.google_oauth_callback(code="code-123", state=state)
        self.assertEqual(resp.status_code, 307)
        self.assertIn("?token=", resp.headers["location"])


if __name__ == "__main__":
    unittest.main()
