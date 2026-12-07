"""
Chatbot LLM Tools for MITS NbN Portal.
Provides tool definitions (OpenAI/Groq compatible) and dispatch handlers.
Enforces security: No student ID parameter is exposed to the LLM.
The backend securely injects the authenticated chatbot user's context into tool execution.
"""

import json
import logging
from typing import Dict, Any, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.nbn_api_service import (
    get_no_dues_status,
    get_noc_status,
    get_bonafide_status,
    get_application_history,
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


# ── Backend Secure Tool Dispatcher ───────────────────────────

async def execute_nbn_tool(
    tool_name: str,
    chatbot_user_id: Optional[str],
    db: AsyncSession,
    session_id: Optional[str] = None,
    pending_query: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Securely execute an NbN tool on behalf of the authenticated student.
    Injects chatbot_user_id from the verified session, not from LLM inputs.
    If unauthenticated or unlinked, initiates PKCE OAuth flow and returns the authorization URL.
    """
    if not chatbot_user_id:
        return {
            "success": False,
            "requires_auth": True,
            "auth_type": "chatbot_login",
            "message": (
                "🔒 **Student Login Required**\n\n"
                "To check your personal application status on the MITS NbN Portal, please log in with your student account first."
            ),
        }

    try:
        if tool_name == "get_no_dues_status":
            data = await get_no_dues_status(chatbot_user_id, db)
            return {"success": True, "tool_name": tool_name, "data": data}

        elif tool_name == "get_noc_status":
            data = await get_noc_status(chatbot_user_id, db)
            return {"success": True, "tool_name": tool_name, "data": data}

        elif tool_name == "get_bonafide_status":
            data = await get_bonafide_status(chatbot_user_id, db)
            return {"success": True, "tool_name": tool_name, "data": data}

        elif tool_name == "get_application_history":
            data = await get_application_history(chatbot_user_id, db)
            return {"success": True, "tool_name": tool_name, "data": data}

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
