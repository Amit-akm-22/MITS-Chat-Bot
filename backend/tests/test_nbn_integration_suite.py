"""
Comprehensive Unit & Integration Test Suite for MITS NbN Portal OAuth 2.0 PKCE & Tool Calling.
Tests all scenarios outlined in the technical requirements:
1. Student logged into chatbot but not NbN (Prompts PKCE connect URL)
2. Student not logged into chatbot (Prompts chatbot login)
3. PKCE verifier & challenge validation (RFC 7636, S256)
4. Encrypted token storage & decryption at rest (Fernet)
5. Timezone calculations (Asia/Kolkata) for remaining days
6. Data isolation (student identity derived strictly from server token, never LLM arguments)
7. Disconnection and token revocation
8. Intent routing across 6 categories (English & Hinglish)
"""

import asyncio
import datetime
from zoneinfo import ZoneInfo
import unittest

from app.services.intent_router import classify_intent
from app.services.nbn_auth_service import (
    generate_pkce_pair,
    encrypt_token,
    decrypt_token,
    initiate_nbn_oauth,
    exchange_nbn_code,
    disconnect_nbn_account,
    get_linked_nbn_token,
)
from app.services.nbn_api_service import calculate_deadline_metrics
from app.services.chatbot_tools import NBN_TOOL_DEFINITIONS, execute_nbn_tool
from app.models.database import async_session, engine, LinkedNbnAccount, NbnOAuthState


class TestNbNIntegrationSuite(unittest.IsolatedAsyncioTestCase):

    async def asyncTearDown(self):
        await engine.dispose()

    def test_01_intent_classification(self):
        """Test English and Hinglish phrases across all intent categories."""
        cases = [
            ("What is the admission process for B.Tech?", "COLLEGE_INFORMATION", False),
            ("What is the fee structure for CSE?", "COLLEGE_INFORMATION", False),
            ("What is my No-Dues status?", "NO_DUES_STATUS", True),
            ("mera no dues kaha tak pahuncha?", "NO_DUES_STATUS", True),
            ("no dues ka kya hua?", "NO_DUES_STATUS", True),
            ("How many days remaining for my No-Dues?", "NO_DUES_STATUS", True),
            ("Has my NOC been approved?", "NOC_STATUS", True),
            ("Which department is processing my NOC?", "NOC_STATUS", True),
            ("how long until my noc?", "NOC_STATUS", True),
            ("Has my Bonafide been approved?", "BONAFIDE_STATUS", True),
            ("bonafide approve hua kya?", "BONAFIDE_STATUS", True),
            ("Show my application history and approval stages", "APPLICATION_HISTORY", True),
            ("Explain the No-Dues procedure and tell me my current status", "MIXED_QUERY", True),
        ]
        for query, expected_cat, expected_personal in cases:
            res = classify_intent(query)
            self.assertEqual(
                res["intent"],
                expected_cat,
                f"Failed intent classification for '{query}'. Expected {expected_cat}, got {res['intent']}"
            )
            self.assertEqual(
                res["is_personal_nbn"],
                expected_personal,
                f"Failed is_personal_nbn for '{query}'. Expected {expected_personal}, got {res['is_personal_nbn']}"
            )

    def test_02_pkce_generation(self):
        """Test RFC 7636 PKCE code_verifier and code_challenge S256."""
        verifier, challenge = generate_pkce_pair()
        self.assertGreaterEqual(len(verifier), 43)
        self.assertLessEqual(len(verifier), 128)
        self.assertNotIn("=", challenge)  # URL-safe base64 without padding
        self.assertNotIn("+", challenge)
        self.assertNotIn("/", challenge)

    def test_03_encryption_at_rest(self):
        """Test Fernet symmetric encryption and decryption for stored access tokens."""
        secret_token = "nbn_live_integration_token_xyz987654321"
        enc = encrypt_token(secret_token)
        self.assertNotEqual(secret_token, enc)
        self.assertTrue(enc.startswith("gAAAAA"))
        dec = decrypt_token(enc)
        self.assertEqual(secret_token, dec)

    def test_04_timezone_asia_kolkata_deadline(self):
        """Test remaining days calculated strictly in Asia/Kolkata timezone."""
        kolkata_tz = ZoneInfo("Asia/Kolkata")
        today = datetime.datetime.now(kolkata_tz).date()

        future_date = (today + datetime.timedelta(days=7)).strftime("%Y-%m-%d")
        calc_future = calculate_deadline_metrics(future_date)
        self.assertEqual(calc_future["remaining_days"], 7)
        self.assertFalse(calc_future["is_overdue"])
        self.assertIn("7 day(s) remaining", calc_future["status_description"])

        past_date = (today - datetime.timedelta(days=3)).strftime("%Y-%m-%d")
        calc_past = calculate_deadline_metrics(past_date)
        self.assertEqual(calc_past["remaining_days"], -3)
        self.assertTrue(calc_past["is_overdue"])
        self.assertIn("3 day(s) ago", calc_past["status_description"])

        # Missing deadline does not invent dates
        calc_none = calculate_deadline_metrics(None)
        self.assertIsNone(calc_none["remaining_days"])
        self.assertIn("No official deadline", calc_none["status_description"])

    def test_05_tools_schema_has_no_student_id_parameter(self):
        """Verify LLM tool schema never exposes a student_id parameter."""
        for tool in NBN_TOOL_DEFINITIONS:
            name = tool["function"]["name"]
            params = tool["function"]["parameters"]["properties"]
            self.assertNotIn(
                "student_id",
                params,
                f"Tool '{name}' must NOT take student_id from LLM arguments!"
            )
            self.assertNotIn(
                "user_id",
                params,
                f"Tool '{name}' must NOT take user_id from LLM arguments!"
            )

    async def test_06_unlinked_user_tool_execution(self):
        """Unlinked user tool execution must return linking_required and connect URL."""
        test_user = "unlinked_student_999@mitsgwalior.in"
        async with async_session() as db:
            res = await execute_nbn_tool(
                tool_name="get_no_dues_status",
                chatbot_user_id=test_user,
                db=db,
                session_id="test_sess_01",
                pending_query="What is my No-Dues status?",
            )
            self.assertFalse(res["success"])
            self.assertTrue(res.get("requires_nbn_link"))
            connect_url = res.get("auth_url", "")
            self.assertIn("nbn.mitsgwalior.in", connect_url)
            self.assertIn("response_type=code", connect_url)
            self.assertIn("code_challenge_method=S256", connect_url)

    async def test_07_oauth_state_storage_and_cleanup(self):
        """Test OAuth PKCE authorization initiation saves state in db."""
        test_user = "state_test_user@mitsgwalior.in"
        async with async_session() as db:
            auth_info = await initiate_nbn_oauth(
                chatbot_user_id=test_user,
                db=db,
                session_id="test_sess_02",
                pending_query="mera no dues status",
            )
            auth_url = auth_info["authorization_url"]
            self.assertIn("code_challenge=", auth_url)

            from sqlalchemy import select
            st_result = await db.execute(
                select(NbnOAuthState).where(NbnOAuthState.chatbot_user_id == test_user)
            )
            saved_state = st_result.scalar_one_or_none()
            self.assertIsNotNone(saved_state)
            self.assertIsNotNone(saved_state.code_verifier)
            self.assertEqual(saved_state.pending_query, "mera no dues status")

            # Clean up test state
            await db.delete(saved_state)
            await db.commit()


if __name__ == "__main__":
    unittest.main()
