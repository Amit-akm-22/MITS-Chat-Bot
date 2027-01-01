"""
Chatbot LLM Tools for MITS NbN Portal.
Provides tool definitions (OpenAI/Groq compatible) and dispatch handlers.
Enforces security: No student ID parameter is exposed to the LLM.
The backend securely injects the authenticated chatbot user's context into tool execution.
"""

import json
import re
import logging
from typing import Dict, Any, List, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import LinkedNbnAccount
from app.services.intent_router import extract_nbn_target_subject
from app.services.nbn_api_service import (
    get_no_dues_status,
    get_noc_status,
    get_bonafide_status,
    get_application_history,
    get_student_profile,
    NbnAuthRequiredError,
    NbnApiError,
)
from app.services.nbn_auth_service import initiate_nbn_oauth

logger = logging.getLogger(__name__)

# ── Tool Definitions for LLM Function Calling ─────────────────

NBN_TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "get_no_dues_status",
            "description": "Fetch the authenticated student's complete No-Dues clearance records from the MITS NbN Portal, including overall status, individual clearance status and approving officer names for each section (Central Library, Hostel, Laboratories, T&P, HOD, General Office, Accounts), coordinator gate status, dues amount, and official deadlines.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_noc_status",
            "description": "Fetch the authenticated student's active NOC (No Objection Certificate) application status, current approving department, and remaining days from the MITS NbN Portal.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_bonafide_status",
            "description": "Fetch the authenticated student's Bonafide certificate application status, current stage of verification, and official deadline metrics from the MITS NbN Portal.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_application_history",
            "description": "Fetch all submitted student applications (No-Dues, NOC, Bonafide) and full progress history from the MITS NbN Portal.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
]


# ── Ownership & Privacy Access Guard ─────────────────────────

_HONORIFICS = {"mr", "mrs", "ms", "miss", "dr", "prof", "shri", "smt", "er"}


def _name_tokens(name: str) -> List[str]:
    words = re.findall(r"[a-z]+", name.lower())
    return [w for w in words if w not in _HONORIFICS and len(w) >= 2]


def _target_matches_owner(
    target: Dict[str, str],
    owner_names: List[str],
    owner_emails: List[str],
    owner_ids: List[str],
) -> bool:
    """Strictly verify whether an extracted target subject belongs to the logged-in student."""
    kind = target.get("kind")
    val = (target.get("value") or "").strip().lower()

    if kind == "third_party" or not val:
        return False

    if kind == "email":
        return val in {e.strip().lower() for e in owner_emails if e}

    if kind == "roll_number":
        norm_ids = {i.strip().lower() for i in owner_ids if i}
        for e in owner_emails:
            if e and "@" in e:
                norm_ids.add(e.split("@", 1)[0].strip().lower())
        return val in norm_ids

    if kind == "name":
        target_toks = _name_tokens(val)
        if not target_toks:
            return False
        target_set = set(target_toks)
        for owner_name in owner_names:
            owner_toks = set(_name_tokens(owner_name))
            if not owner_toks:
                continue
            # Every token requested in the query must exist in the authenticated student's name
            if target_set.issubset(owner_toks):
                return True
        return False

    return False


async def _resolve_owner_identity(
    chatbot_user_id: Optional[str],
    db: AsyncSession,
    student_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Load verified student identity details from JWT + LinkedNbnAccount (and profile if missing)."""
    names: List[str] = []
    emails: List[str] = []
    ids: List[str] = []

    if student_name and student_name.strip():
        names.append(student_name.strip())
    if chatbot_user_id and chatbot_user_id.strip():
        emails.append(chatbot_user_id.strip().lower())

    account = None
    if chatbot_user_id and db is not None:
        res = await db.execute(
            select(LinkedNbnAccount).where(
                LinkedNbnAccount.chatbot_user_id == chatbot_user_id,
                LinkedNbnAccount.is_active == True,
            )
        )
        account = res.scalar_one_or_none()
        if account:
            if account.nbn_student_name:
                names.append(account.nbn_student_name.strip())
            if account.nbn_student_email:
                emails.append(account.nbn_student_email.strip().lower())
            if account.nbn_student_id:
                ids.append(account.nbn_student_id.strip().lower())

            # Backfill missing NbN profile name/ID if linked account lacks it
            if not account.nbn_student_name or not account.nbn_student_id:
                try:
                    profile = await get_student_profile(chatbot_user_id, db)
                    if profile.get("status") == "success":
                        if profile.get("name"):
                            account.nbn_student_name = profile["name"]
                            names.append(profile["name"].strip())
                        if profile.get("student_id"):
                            account.nbn_student_id = str(profile["student_id"])
                            ids.append(str(profile["student_id"]).strip().lower())
                        if profile.get("email"):
                            account.nbn_student_email = profile["email"]
                            emails.append(profile["email"].strip().lower())
                        await db.commit()
                except Exception as e:
                    logger.debug(f"Could not backfill NbN profile during identity check: {e}")

    primary_name = next((n for n in names if n), None)
    return {
        "names": list(dict.fromkeys(names)),
        "emails": list(dict.fromkeys(emails)),
        "ids": list(dict.fromkeys(ids)),
        "primary_name": primary_name,
    }


def _access_denied_response(target: Dict[str, str]) -> Dict[str, Any]:
    raw_target = target.get("raw", "").strip()
    if target.get("kind") == "third_party":
        detail = "another student's application status"
    elif raw_target:
        detail = f"**{raw_target}**'s application status"
    else:
        detail = "another student's application status"

    return {
        "success": False,
        "access_denied": True,
        "target": raw_target,
        "message": (
            "🔒 **Access Denied**\n\n"
            f"You do not have access to view {detail}. "
            "For privacy and security reasons, I can only access No-Dues, NOC, and Bonafide records "
            "belonging to your own logged-in student account."
        ),
    }


# ── Backend Secure Tool Dispatcher ───────────────────────────

async def execute_nbn_tool(
    tool_name: str,
    chatbot_user_id: Optional[str],
    db: AsyncSession,
    session_id: Optional[str] = None,
    pending_query: Optional[str] = None,
    student_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Securely execute an NbN tool on behalf of the authenticated student.
    Injects chatbot_user_id from the verified session, not from LLM inputs.
    Blocks third-party queries targeting any person other than the authenticated user.
    If unauthenticated or unlinked, initiates PKCE OAuth flow and returns the authorization URL.
    """
    target = extract_nbn_target_subject(pending_query or "")

    # Block third-party relationship queries immediately, even before auth prompts
    if target and target.get("kind") == "third_party":
        logger.warning(f"Blocked third-party NbN lookup ({target}) for user={chatbot_user_id}")
        return _access_denied_response(target)

    if not chatbot_user_id:
        if target:
            logger.warning(f"Blocked unauthenticated named NbN lookup ({target})")
            return _access_denied_response(target)
        return {
            "success": False,
            "requires_auth": True,
            "auth_type": "chatbot_login",
            "message": (
                "🔒 **Student Login Required**\n\n"
                "To check your personal application status on the MITS NbN Portal, please log in with your student account first."
            ),
        }

    owner = await _resolve_owner_identity(chatbot_user_id, db, student_name=student_name)

    if target and not _target_matches_owner(
        target,
        owner_names=owner["names"],
        owner_emails=owner["emails"],
        owner_ids=owner["ids"],
    ):
        logger.warning(
            f"Blocked unauthorized NbN lookup: user={chatbot_user_id} (names={owner['names']}) "
            f"requested target={target}"
        )
        return _access_denied_response(target)

    if db is None:
        return {
            "success": False,
            "error": "Database connection is currently unavailable to retrieve linked MITS NbN Portal credentials.",
        }

    try:
        if tool_name == "get_no_dues_status":
            data = await get_no_dues_status(chatbot_user_id, db)
            return {"success": True, "tool_name": tool_name, "data": data, "owner_name": owner["primary_name"]}

        elif tool_name == "get_noc_status":
            data = await get_noc_status(chatbot_user_id, db)
            return {"success": True, "tool_name": tool_name, "data": data, "owner_name": owner["primary_name"]}

        elif tool_name == "get_bonafide_status":
            data = await get_bonafide_status(chatbot_user_id, db)
            return {"success": True, "tool_name": tool_name, "data": data, "owner_name": owner["primary_name"]}

        elif tool_name == "get_application_history":
            data = await get_application_history(chatbot_user_id, db)
            return {"success": True, "tool_name": tool_name, "data": data, "owner_name": owner["primary_name"]}

        else:
            return {"success": False, "error": f"Unknown tool: {tool_name}"}

    except NbnAuthRequiredError as auth_err:
        # User is authenticated in chatbot but has not linked their NbN account yet
        oauth_info = await initiate_nbn_oauth(
            chatbot_user_id=chatbot_user_id,
            db=db,
            session_id=session_id,
            pending_query=pending_query,
        )
        return {
            "success": False,
            "requires_nbn_link": True,
            "auth_url": oauth_info["authorization_url"],
            "state": oauth_info["state"],
            "message": (
                "🔗 **Connect Your MITS NbN Account**\n\n"
                "Your chatbot account is not yet connected to the MITS NbN Portal. "
                "Please connect your account to authorize access to your No-Dues, NOC, and Bonafide records."
            ),
        }

    except NbnApiError as api_err:
        logger.error(f"NbN API Error during {tool_name}: {api_err.message}")
        return {
            "success": False,
            "error": api_err.message,
            "status_code": api_err.status_code,
        }
    except Exception as e:
        logger.error(f"Unexpected error executing {tool_name}: {e}")
        return {
            "success": False,
            "error": "Failed to retrieve information from MITS NbN Portal. Please try again later.",
        }
