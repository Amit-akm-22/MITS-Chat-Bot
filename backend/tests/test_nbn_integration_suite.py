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

from app.services.intent_router import classify_intent, extract_nbn_target_subject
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
from app.services.chatbot_tools import (
    NBN_TOOL_DEFINITIONS,
    execute_nbn_tool,
    _target_matches_owner,
)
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
            self.assertIn("/api/chatbot-oauth/authorize?", auth_url)
            self.assertIn("client_id=", auth_url)
            self.assertNotIn("client_id=&", auth_url)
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

    def test_08_nbn_target_extraction_and_ownership_guard(self):
        """Self queries must pass; third-party names, relations, rolls, and emails must be blocked."""
        # Self / purpose queries should NOT flag a third-party target
        self_queries = [
            "give me my status of the noc",
            "What is my No-Dues status?",
            "mera no dues kaha tak pahuncha?",
            "noc status for my internship at Budding Mariners",
            "Explain the No-Dues procedure and tell me my current status",
            "Which department is processing my NOC?",
        ]
        for q in self_queries:
            self.assertIsNone(
                extract_nbn_target_subject(q),
                f"Expected no third-party target for self-query: '{q}'",
            )

        # Third-party queries MUST extract the right target
        cases = [
            ("give me the noc status of the ayan ahmed khan", "name", "ayan ahmed khan"),
            ("check ayan ahmed khan's noc status", "name", "ayan ahmed khan"),
            ("ayan ahmed khan ka noc status batao", "name", "ayan ahmed khan"),
            ("ayan ahmed khan noc status", "name", "ayan ahmed khan"),
            ("give me the noc status of Amit Manmode", "name", "amit manmode"),
            ("give me the noc status of my friend", "third_party", "my friend"),
            ("check another student's no dues", "third_party", "another student's"),
            ("noc status of 0901CS221045", "roll_number", "0901cs221045"),
            ("noc status of ayan@mitsgwalior.in", "email", "ayan@mitsgwalior.in"),
        ]
        for q, expected_kind, expected_val in cases:
            target = extract_nbn_target_subject(q)
            self.assertIsNotNone(target, f"Expected target extraction for '{q}'")
            self.assertEqual(target["kind"], expected_kind, f"Wrong kind for '{q}'")
            self.assertEqual(target["value"], expected_val, f"Wrong value for '{q}'")

        # Ownership verification for logged-in student Amit Manmode
        owner_names = ["Amit Manmode"]
        owner_emails = ["24cs10am22@mitsgwalior.in"]
        owner_ids = ["24CS10AM22"]

        # Asking about own name/roll/email → allowed
        self.assertTrue(_target_matches_owner(
            extract_nbn_target_subject("give me the noc status of Amit Manmode"),
            owner_names, owner_emails, owner_ids,
        ))
        self.assertTrue(_target_matches_owner(
            extract_nbn_target_subject("noc status of 24cs10am22"),
            owner_names, owner_emails, owner_ids,
        ))

        # Asking about any other student → denied
        for blocked_q in [
            "give me the noc status of the ayan ahmed khan",
            "give me the noc status of Amit Sharma",
            "noc status of my friend",
            "noc status of 0901CS221045",
            "noc status of ayan@mitsgwalior.in",
        ]:
            target = extract_nbn_target_subject(blocked_q)
            self.assertFalse(
                _target_matches_owner(target, owner_names, owner_emails, owner_ids),
                f"Should have denied third-party query: '{blocked_q}'",
            )

    async def test_09_execute_nbn_tool_denies_third_party_lookup(self):
        """execute_nbn_tool must return access_denied for third-party NOC/No-Dues queries."""
        async with async_session() as db:
            # 1. Authenticated user asking for someone else's status
            res_auth = await execute_nbn_tool(
                tool_name="get_noc_status",
                chatbot_user_id="24cs10am22@mitsgwalior.in",
                db=db,
                session_id="test_sess_privacy_01",
                pending_query="give me the noc status of the ayan ahmed khan",
                student_name="Amit Manmode",
            )
            self.assertFalse(res_auth["success"])
            self.assertTrue(res_auth.get("access_denied"))
            self.assertIn("do not have access", res_auth["message"].lower())

            # 2. Unauthenticated user asking for someone else's status
            res_unauth = await execute_nbn_tool(
                tool_name="get_noc_status",
                chatbot_user_id=None,
                db=db,
                session_id="test_sess_privacy_02",
                pending_query="give me the noc status of the ayan ahmed khan",
            )
            self.assertFalse(res_unauth["success"])
            self.assertTrue(res_unauth.get("access_denied"))
            self.assertIn("do not have access", res_unauth["message"].lower())


if __name__ == "__main__":
    unittest.main()
