"""
MITS NbN Portal OAuth 2.0 PKCE Authentication Service.
Handles authorization initiation, PKCE generation, state validation,
code exchange, secure at-rest token encryption (Fernet), refresh rotation, and revocation.
"""

import base64
import hashlib
import os
import secrets
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Tuple, Any
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.database import LinkedNbnAccount, NbnOAuthState

logger = logging.getLogger(__name__)
settings = get_settings()


# ── Token Encryption (At-Rest Security) ──────────────────────

def _get_fernet_key() -> bytes:
    """
    Derive a valid 32-byte URL-safe base64 key for Fernet.
    If NBN_ENCRYPTION_KEY is provided and valid, use it;
    otherwise derive a deterministic key using SHA-256 on SECRET_KEY.
    """
    raw_key = getattr(settings, "NBN_ENCRYPTION_KEY", "").strip()
    if raw_key:
        try:
            # Verify if already valid 32-byte base64
            decoded = base64.urlsafe_b64decode(raw_key.encode())
            if len(decoded) == 32:
                return raw_key.encode()
        except Exception:
            pass

    # Deterministic fallback derived from SECRET_KEY
    digest = hashlib.sha256(settings.SECRET_KEY.encode()).digest()
    return base64.urlsafe_b64encode(digest)


_fernet = Fernet(_get_fernet_key())


def encrypt_token(plain_token: str) -> str:
    """Encrypt sensitive OAuth tokens before database storage."""
    if not plain_token:
        return ""
    return _fernet.encrypt(plain_token.encode("utf-8")).decode("utf-8")


def decrypt_token(cipher_token: str) -> str:
    """Decrypt stored OAuth tokens for backend-only API calls."""
    if not cipher_token:
        return ""
    return _fernet.decrypt(cipher_token.encode("utf-8")).decode("utf-8")


# ── PKCE (Proof Key for Code Exchange) Utilities ─────────────

def generate_pkce_pair() -> Tuple[str, str]:
    """
    Generate PKCE code_verifier and code_challenge (RFC 7636).
    code_verifier: 64-character high-entropy cryptographic random string.
    code_challenge: Base64URL-encoded SHA-256 hash without padding (S256).
    """
    # 64 bytes of URL-safe random characters
    code_verifier = secrets.token_urlsafe(48)[:64]
    
    # SHA-256 digest
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    
    # Base64URL encoding without trailing '='
    code_challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    
    return code_verifier, code_challenge


def generate_state() -> str:
    """Generate high-entropy random state nonce to prevent CSRF."""
    return secrets.token_urlsafe(32)


def _get_nbn_client_id() -> str:
    """Return configured NbN OAuth client_id, falling back to public client ID."""
    return (settings.NBN_CLIENT_ID or "").strip() or "mits-chatbot-v1"


# ── OAuth 2.0 PKCE Flow Implementation ──────────────────────

async def initiate_nbn_oauth(
    chatbot_user_id: str,
    db: AsyncSession,
    session_id: Optional[str] = None,
    pending_query: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Initiate OAuth 2.0 PKCE flow.
    Stores transient state and verifier in DB with a 10-minute expiry window.
    Returns the authorization URL and state token.
    """
    code_verifier, code_challenge = generate_pkce_pair()
    state = generate_state()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)

    # Clean up any expired states for this user
    await db.execute(
        delete(NbnOAuthState).where(
            (NbnOAuthState.chatbot_user_id == chatbot_user_id) |
            (NbnOAuthState.expires_at < datetime.now(timezone.utc))
        )
    )

    # Persist pending PKCE state
    oauth_state = NbnOAuthState(
        state=state,
        code_verifier=code_verifier,
        chatbot_user_id=chatbot_user_id,
        session_id=session_id,
        pending_query=pending_query,
        expires_at=expires_at,
    )
    db.add(oauth_state)
    await db.commit()

    # Build authorization URL pointing to NbN's backend OAuth entry point
    params = {
        "response_type": "code",
        "client_id": _get_nbn_client_id(),
        "redirect_uri": settings.NBN_REDIRECT_URI,
        "scope": settings.NBN_SCOPES,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }

    base_url = settings.NBN_BASE_URL.rstrip("/")
    auth_url = f"{base_url}/api/chatbot-oauth/authorize?{urlencode(params)}"

    return {
        "authorization_url": auth_url,
        "state": state,
        "expires_in_seconds": 600,
    }


async def exchange_nbn_code(
    code: str,
    state: str,
    db: AsyncSession,
) -> Dict[str, Any]:
    """
    Exchange authorization code for scoped integration tokens.
    Validates state against database, enforces single-use,
    sends PKCE code_verifier, and securely encrypts tokens at rest.
    """
    # 1. Fetch & validate state record
    result = await db.execute(
        select(NbnOAuthState).where(NbnOAuthState.state == state)
    )
    oauth_state = result.scalar_one_or_none()

    if not oauth_state:
        logger.warning(f"NbN OAuth callback invalid state: {state}")
        raise ValueError("Invalid or expired OAuth state parameter.")

    now = datetime.now(timezone.utc)
    if oauth_state.expires_at < now:
        await db.delete(oauth_state)
        await db.commit()
        raise ValueError("OAuth authorization request has expired. Please try again.")

    chatbot_user_id = oauth_state.chatbot_user_id
    code_verifier = oauth_state.code_verifier
    saved_session_id = oauth_state.session_id
    saved_pending_query = oauth_state.pending_query

    # Delete one-time state immediately
    await db.delete(oauth_state)
    await db.commit()

    # 2. Exchange code at NbN token endpoint (PKCE public client; omit client_secret when empty)
    token_url = f"{settings.NBN_BASE_URL.rstrip('/')}/api/chatbot-oauth/token"
    token_payload = {
        "grant_type": "authorization_code",
        "client_id": _get_nbn_client_id(),
        "code": code,
        "redirect_uri": settings.NBN_REDIRECT_URI,
        "code_verifier": code_verifier,
    }
    if settings.NBN_CLIENT_SECRET:
        token_payload["client_secret"] = settings.NBN_CLIENT_SECRET

    try:
        async with httpx.AsyncClient(timeout=float(settings.NBN_REQUEST_TIMEOUT)) as client:
            resp = await client.post(token_url, data=token_payload)
            if resp.status_code != 200:
                # Try fallback JSON if form-encoded was rejected
                resp = await client.post(token_url, json=token_payload)

            if resp.status_code != 200:
                logger.error(f"NbN token exchange error {resp.status_code}: {resp.text}")
                err_detail = resp.text
                try:
                    err_json = resp.json()
                    err_detail = err_json.get("error_description") or err_json.get("error") or err_json.get("msg") or resp.text
                except Exception:
                    pass
                raise ValueError(f"Failed to exchange code with NbN: {err_detail}")

            try:
                token_data = resp.json()
            except Exception as json_err:
                logger.error(f"Failed to parse NbN token response as JSON: {resp.text}")
                raise ValueError(f"Invalid non-JSON response from NbN token endpoint: {resp.text[:100]}")
    except httpx.RequestError as e:
        logger.error(f"Network error contacting NbN token endpoint: {e}")
        raise ValueError(f"Network error connecting to MITS NbN portal: {str(e)}")

    access_token = token_data.get("access_token")
    if not access_token:
        raise ValueError("NbN response did not include an access_token.")

    refresh_token = token_data.get("refresh_token")
    expires_in = token_data.get("expires_in")
    token_expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
        if expires_in else None
    )
    scopes = token_data.get("scope", settings.NBN_SCOPES)
    token_type = token_data.get("token_type", "Bearer")

    # 3. Optional: Query NbN /api/chatbot/me/profile to store verified student identity
    student_profile = await _fetch_nbn_profile(access_token)

    # 4. Encrypt tokens and save/update LinkedNbnAccount in database
    existing_res = await db.execute(
        select(LinkedNbnAccount).where(LinkedNbnAccount.chatbot_user_id == chatbot_user_id)
    )
    account = existing_res.scalar_one_or_none()

    if account:
        account.encrypted_access_token = encrypt_token(access_token)
        account.encrypted_refresh_token = encrypt_token(refresh_token) if refresh_token else account.encrypted_refresh_token
        account.token_type = token_type
        account.token_expires_at = token_expires_at
        account.scopes = scopes
        account.is_active = True
        if student_profile:
            account.nbn_student_id = student_profile.get("student_id") or account.nbn_student_id
            account.nbn_student_email = student_profile.get("email") or account.nbn_student_email
            account.nbn_student_name = student_profile.get("name") or account.nbn_student_name
    else:
        account = LinkedNbnAccount(
            chatbot_user_id=chatbot_user_id,
            encrypted_access_token=encrypt_token(access_token),
            encrypted_refresh_token=encrypt_token(refresh_token) if refresh_token else None,
            token_type=token_type,
            token_expires_at=token_expires_at,
            scopes=scopes,
            is_active=True,
            nbn_student_id=student_profile.get("student_id") if student_profile else None,
            nbn_student_email=student_profile.get("email") if student_profile else None,
            nbn_student_name=student_profile.get("name") if student_profile else None,
        )
        db.add(account)

    await db.commit()
    logger.info(f"Successfully linked NbN account for chatbot user {chatbot_user_id}")

    return {
        "status": "success",
        "chatbot_user_id": chatbot_user_id,
        "session_id": saved_session_id,
        "pending_query": saved_pending_query,
        "student_name": account.nbn_student_name,
        "student_id": account.nbn_student_id,
    }


async def _fetch_nbn_profile(access_token: str) -> Optional[Dict[str, Any]]:
    """Helper to fetch student profile info from NbN after OAuth exchange."""
    profile_url = f"{settings.NBN_BASE_URL.rstrip('/')}/api/chatbot/me/profile"
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(profile_url, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                # Support nested data: {"student": {...}} or direct {...}
                return data.get("student") or data.get("profile") or data
    except Exception as e:
        logger.warning(f"Could not fetch initial NbN student profile: {e}")
    return None


async def get_linked_nbn_token(chatbot_user_id: str, db: AsyncSession) -> Optional[str]:
    """
    Retrieve decrypted, valid NbN access token for the authenticated chatbot user.
    Handles token expiration and automatic refresh if refresh token is available.
    Returns None if not linked or authorization is invalid/revoked.
    """
    result = await db.execute(
        select(LinkedNbnAccount).where(
            LinkedNbnAccount.chatbot_user_id == chatbot_user_id,
            LinkedNbnAccount.is_active == True,
        )
    )
    account = result.scalar_one_or_none()
    if not account or not account.encrypted_access_token:
        return None

    # Check if access token is expired or expiring within 60 seconds
    now = datetime.now(timezone.utc)
    if account.token_expires_at and account.token_expires_at <= (now + timedelta(seconds=60)):
        if account.encrypted_refresh_token:
            try:
                refreshed_token = await refresh_nbn_token(account, db)
                return refreshed_token
            except Exception as e:
                logger.error(f"Failed to refresh NbN token for {chatbot_user_id}: {e}")
                account.is_active = False
                await db.commit()
                return None
        else:
            # Token expired without refresh capability
            account.is_active = False
            await db.commit()
            return None

    try:
        return decrypt_token(account.encrypted_access_token)
    except Exception as e:
        logger.error(f"Failed to decrypt NbN token for {chatbot_user_id}: {e}")
        return None


async def refresh_nbn_token(account: LinkedNbnAccount, db: AsyncSession) -> str:
    """
    Refresh an expired NbN OAuth integration token using the refresh_token grant.
    Saves and returns the new decrypted access token.
    """
    refresh_token = decrypt_token(account.encrypted_refresh_token or "")
    if not refresh_token:
        raise ValueError("No refresh token available.")

    token_url = f"{settings.NBN_BASE_URL.rstrip('/')}/api/chatbot-oauth/token"
    payload = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": _get_nbn_client_id(),
    }
    if settings.NBN_CLIENT_SECRET:
        payload["client_secret"] = settings.NBN_CLIENT_SECRET

    async with httpx.AsyncClient(timeout=float(settings.NBN_REQUEST_TIMEOUT)) as client:
        resp = await client.post(token_url, data=payload)
        if resp.status_code != 200:
            resp = await client.post(token_url, json=payload)

        if resp.status_code != 200:
            logger.error(f"NbN token refresh failed: {resp.text}")
            account.is_active = False
            await db.commit()
            err_detail = resp.text
            try:
                err_json = resp.json()
                err_detail = err_json.get("error_description") or err_json.get("error") or err_json.get("msg") or resp.text
            except Exception:
                pass
            raise ValueError(f"Token refresh rejected by NbN: {err_detail}")

        try:
            data = resp.json()
        except Exception:
            raise ValueError(f"Non-JSON response from NbN token refresh: {resp.text[:100]}")

    new_access = data.get("access_token")
    if not new_access:
        raise ValueError("NbN refresh response did not include access_token")

    new_refresh = data.get("refresh_token")
    expires_in = data.get("expires_in")

    account.encrypted_access_token = encrypt_token(new_access)
    if new_refresh:
        account.encrypted_refresh_token = encrypt_token(new_refresh)
    if expires_in:
        account.token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
    account.is_active = True
    await db.commit()

    return new_access


async def disconnect_nbn_account(chatbot_user_id: str, db: AsyncSession) -> bool:
    """
    Disconnect linked NbN account and revoke OAuth tokens if supported.
    """
    result = await db.execute(
        select(LinkedNbnAccount).where(LinkedNbnAccount.chatbot_user_id == chatbot_user_id)
    )
    account = result.scalar_one_or_none()
    if not account:
        return False

    # Attempt revocation at NbN if token is present
    try:
        access_token = decrypt_token(account.encrypted_access_token)
        revoke_url = f"{settings.NBN_BASE_URL.rstrip('/')}/oauth/revoke"
        revoke_payload = {
            "token": access_token,
            "token_type_hint": "access_token",
            "client_id": _get_nbn_client_id(),
        }
        if settings.NBN_CLIENT_SECRET:
            revoke_payload["client_secret"] = settings.NBN_CLIENT_SECRET
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(
                revoke_url,
                data=revoke_payload,
            )
    except Exception as e:
        logger.warning(f"Revoke call to NbN failed or unsupported: {e}")

    await db.delete(account)
    await db.commit()
    logger.info(f"Disconnected NbN account for chatbot user {chatbot_user_id}")
    return True


async def check_nbn_link_status(chatbot_user_id: str, db: AsyncSession) -> Dict[str, Any]:
    """
    Returns public link status details for UI (without exposing any secrets or tokens).
    """
    result = await db.execute(
        select(LinkedNbnAccount).where(
            LinkedNbnAccount.chatbot_user_id == chatbot_user_id,
            LinkedNbnAccount.is_active == True,
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        return {"is_linked": False}

    return {
        "is_linked": True,
        "student_name": account.nbn_student_name,
        "student_id": account.nbn_student_id,
        "student_email": account.nbn_student_email,
        "linked_at": account.created_at.isoformat() if account.created_at else None,
        "scopes": account.scopes,
    }
