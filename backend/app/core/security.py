"""
Security utilities — JWT auth for admin, student, and guest ownership identities.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional
import uuid
from fastapi import HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt

from app.config import get_settings

settings = get_settings()
security = HTTPBearer()

ALGORITHM = "HS256"
GUEST_COOKIE_NAME = "mits_guest_token"
GUEST_HEADER_NAME = "X-Guest-Token"


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)


def verify_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


async def get_current_admin(credentials: HTTPAuthorizationCredentials = Depends(security)) -> dict:
    payload = verify_token(credentials.credentials)
    if payload.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return payload


def authenticate_admin(username: str, password: str) -> bool:
    return username == settings.ADMIN_USERNAME and password == settings.ADMIN_PASSWORD


def decode_student_token(token: str) -> Optional[dict]:
    """Decode and verify student/user JWT token, returning payload or None."""
    try:
        payload = verify_token(token)
        return payload
    except Exception:
        return None


def create_guest_identity() -> tuple[str, str]:
    """Create a cryptographically signed server-verified guest identity (owner_id, token)."""
    guest_owner_id = f"guest:{uuid.uuid4()}"
    token = create_access_token(
        {"sub": guest_owner_id, "role": "guest"},
        expires_delta=timedelta(seconds=settings.GUEST_IDENTITY_TTL_SECONDS),
    )
    return guest_owner_id, token


def decode_guest_token(token: str) -> Optional[str]:
    """Verify a signed guest token and return canonical guest:<uuid> owner ID or None."""
    if not token:
        return None
    try:
        payload = verify_token(token)
        sub = str(payload.get("sub") or "").strip()
        if payload.get("role") == "guest" and sub.startswith("guest:"):
            return sub
    except Exception:
        return None
    return None


def get_student_identity_from_request(request) -> dict:
    """Extract authenticated student email and name strictly from a verified Authorization Bearer JWT."""
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        payload = decode_student_token(token)
        if payload and payload.get("sub") and payload.get("role") != "guest":
            return {
                "email": str(payload.get("sub")).strip().lower(),
                "name": str(payload.get("name")).strip() if payload.get("name") else None,
            }
    return {"email": None, "name": None}


def get_student_email_from_request(request) -> Optional[str]:
    """Extract authenticated student email strictly from a verified Authorization Bearer JWT."""
    return get_student_identity_from_request(request)["email"]


def get_guest_owner_from_request(request) -> Optional[str]:
    """Extract verified guest:<uuid> owner ID from X-Guest-Token header or HttpOnly cookie."""
    header_token = request.headers.get(GUEST_HEADER_NAME)
    if header_token:
        guest_id = decode_guest_token(header_token.strip())
        if guest_id:
            return guest_id
    cookie_token = request.cookies.get(GUEST_COOKIE_NAME) if hasattr(request, "cookies") else None
    if cookie_token:
        guest_id = decode_guest_token(cookie_token.strip())
        if guest_id:
            return guest_id
    return None


def get_actor_identity_from_request(request) -> dict:
    """Resolve verified request owner identity across authenticated users and signed guests.

    Never trusts unverified body fields such as student_email.
    """
    student = get_student_identity_from_request(request)
    if student["email"]:
        return {
            "owner_id": f"user:{student['email']}",
            "email": student["email"],
            "name": student["name"],
            "is_authenticated": True,
            "guest_owner_id": get_guest_owner_from_request(request),
        }
    guest_owner_id = get_guest_owner_from_request(request)
    return {
        "owner_id": guest_owner_id,
        "email": None,
        "name": None,
        "is_authenticated": False,
        "guest_owner_id": guest_owner_id,
    }

