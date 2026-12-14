"""
MITS NbN Portal OAuth 2.0 PKCE Controller.
Handles account linking initiation, redirect, callback code exchange,
linking status checks, and token revocation.
"""

import logging
from typing import Optional
from urllib.parse import urlencode, quote_plus

from fastapi import APIRouter, Depends, Request, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.database import get_db
from app.core.security import get_student_email_from_request
from app.services.nbn_auth_service import (
    initiate_nbn_oauth,
    exchange_nbn_code,
    disconnect_nbn_account,
    check_nbn_link_status,
)

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(prefix="/api/auth/nbn", tags=["MITS NbN OAuth"])


@router.get("/authorize")
async def start_nbn_oauth(
    request: Request,
    session_id: Optional[str] = Query(None, description="Chatbot session ID to resume after linking"),
    pending_query: Optional[str] = Query(None, description="User question to auto-retry after linking"),
    student_email: Optional[str] = Query(None, description="Student email if provided via frontend query"),
    redirect: bool = Query(True, description="Whether to return a 307 redirect or JSON response"),
    db: AsyncSession = Depends(get_db),
):
    """
    Initiate OAuth 2.0 PKCE account linking with MITS NbN Portal.
    Generates cryptographically random code_verifier, code_challenge (S256), and state.
    """
    # Verify student identity strictly via signed JWT
    user_id = get_student_email_from_request(request)
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Student must be logged in to the MITS Chatbot before linking an NbN account.",
        )

    oauth_data = await initiate_nbn_oauth(
        chatbot_user_id=user_id,
        db=db,
        session_id=session_id,
        pending_query=pending_query,
    )

    if redirect:
        return RedirectResponse(url=oauth_data["authorization_url"], status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    return oauth_data


@router.get("/callback")
async def nbn_oauth_callback(
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
    error_description: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """
    OAuth 2.0 callback endpoint redirected from MITS NbN Portal consent screen.
    Validates state, exchanges code with PKCE verifier, encrypts tokens, and redirects back to frontend.
    """
    frontend_base = settings.NBN_FRONTEND_REDIRECT.rstrip("/")

    # Check for OAuth errors from NbN consent screen
    if error:
        err_msg = error_description or error
        logger.warning(f"NbN OAuth consent error: {err_msg}")
        return RedirectResponse(
            url=f"{frontend_base}/?nbn_error={quote_plus(err_msg)}",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )

    if not code or not state:
        logger.error("Missing code or state in NbN OAuth callback.")
        return RedirectResponse(
            url=f"{frontend_base}/?nbn_error={quote_plus('Missing authorization code or state parameter.')}",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )

    try:
        result = await exchange_nbn_code(code=code, state=state, db=db)
        
        # Build redirect parameters to return student back to conversation
        params = {"nbn_linked": "true"}
        if result.get("session_id"):
            params["session_id"] = result["session_id"]
            params["conversation_id"] = result["session_id"]
        if result.get("student_name"):
            params["student_name"] = result["student_name"]
        if result.get("pending_query"):
            params["resume_query"] = result["pending_query"]

        return RedirectResponse(
            url=f"{frontend_base}/?{urlencode(params)}",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )

    except ValueError as e:
        logger.error(f"NbN OAuth code exchange validation error: {e}")
        return RedirectResponse(
            url=f"{frontend_base}/?nbn_error={quote_plus(str(e))}",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )
    except Exception as e:
        logger.error(f"Unexpected error in NbN OAuth callback: {e}")
        return RedirectResponse(
            url=f"{frontend_base}/?nbn_error={quote_plus('Authentication failed while connecting to MITS NbN Portal.')}",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )


@router.get("/status")
async def get_nbn_link_status(
    request: Request,
    student_email: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """
    Check if the authenticated student has a linked MITS NbN account.
    Never exposes integration tokens or secrets.
    """
    user_id = get_student_email_from_request(request) or (student_email.strip().lower() if student_email else None)
    if not user_id:
        return {"is_linked": False, "authenticated": False}

    status_data = await check_nbn_link_status(chatbot_user_id=user_id, db=db)
    status_data["authenticated"] = True
    return status_data


@router.post("/disconnect")
async def disconnect_account(
    request: Request,
    student_email: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """
    Disconnect linked MITS NbN account and revoke tokens.
    """
    user_id = get_student_email_from_request(request) or (student_email.strip().lower() if student_email else None)
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required")

    disconnected = await disconnect_nbn_account(chatbot_user_id=user_id, db=db)
    return {
        "status": "success" if disconnected else "not_linked",
        "message": "MITS NbN account disconnected successfully." if disconnected else "No linked NbN account was found.",
    }
