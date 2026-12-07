"""
MITS NbN Portal API Integration Service.
Calls student-specific NbN APIs using authenticated integration tokens.
Derives student identity strictly from the verified integration token.
Calculates remaining days using the Asia/Kolkata timezone.
Handles token refresh on 401, timeouts, and error normalization.
"""

import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.services.nbn_auth_service import get_linked_nbn_token

logger = logging.getLogger(__name__)
settings = get_settings()

KOLKATA_TZ = ZoneInfo("Asia/Kolkata")


class NbnAuthRequiredError(Exception):
    """Raised when the user has not linked their NbN account or authorization expired."""
    def __init__(self, message: str = "Please connect your MITS NbN account to access this data."):
        self.message = message
        super().__init__(self.message)


class NbnApiError(Exception):
    """Raised when the NbN API returns an error or is unreachable."""
    def __init__(self, message: str, status_code: Optional[int] = None):
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)


# ── Remaining Days Calculation (Asia/Kolkata) ────────────────

def parse_deadline_date(date_val: Any) -> Optional[datetime]:
    """Parse various date formats into an Asia/Kolkata timezone-aware datetime."""
    if not date_val:
        return None
    if isinstance(date_val, datetime):
        return date_val.astimezone(KOLKATA_TZ)

    s = str(date_val).strip()
    if not s:
        return None

    formats = [
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.replace(tzinfo=timezone.utc).astimezone(KOLKATA_TZ)
        except ValueError:
            continue
    try:
        # Fallback fromisoformat
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.astimezone(KOLKATA_TZ)
    except Exception:
        return None


def calculate_deadline_metrics(deadline_raw: Any, expected_days_raw: Optional[int] = None) -> Dict[str, Any]:
    """
    Calculate remaining days accurately using the Asia/Kolkata timezone.
    Clearly distinguishes official deadline vs expected processing time.
    """
    now_kolkata = datetime.now(KOLKATA_TZ)
    deadline_dt = parse_deadline_date(deadline_raw)

    if not deadline_dt:
        return {
            "has_official_deadline": False,
            "official_deadline_formatted": None,
            "remaining_days": None,
            "is_overdue": False,
            "status_description": "No official deadline has been specified by the MITS NbN Portal.",
            "expected_processing_days": expected_days_raw,
        }

    # Compare calendar dates
    today_date = now_kolkata.date()
    deadline_date = deadline_dt.date()
    diff_days = (deadline_date - today_date).days

    is_overdue = diff_days < 0
    formatted_str = deadline_dt.strftime("%d %B %Y")

    if diff_days == 0:
        desc = f"Official deadline is today ({formatted_str})."
    elif diff_days > 0:
        desc = f"{diff_days} day(s) remaining until the official deadline ({formatted_str})."
    else:
        desc = f"Official deadline was {abs(diff_days)} day(s) ago ({formatted_str})."

    return {
        "has_official_deadline": True,
        "official_deadline_formatted": formatted_str,
        "remaining_days": diff_days,
        "is_overdue": is_overdue,
        "status_description": desc,
        "expected_processing_days": expected_days_raw,
    }


# ── Base API Request Handler ─────────────────────────────────

async def _call_nbn_endpoint(
    endpoint: str,
    chatbot_user_id: str,
    db: AsyncSession,
) -> Dict[str, Any]:
    """
    Make an authenticated GET request to the MITS NbN API.
    Derives student identity from verified integration token.
    Handles 401 with automatic token refresh, 403, timeouts, and network issues.
    """
    token = await get_linked_nbn_token(chatbot_user_id, db)
    if not token:
        raise NbnAuthRequiredError("MITS NbN Portal account is not connected or authorization has expired.")

    base_url = settings.NBN_BASE_URL.rstrip("/")
    clean_endpoint = endpoint.lstrip("/")
    url = f"{base_url}/{clean_endpoint}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": "MITS-Chatbot-Integration/2.0",
    }

    timeout_sec = float(getattr(settings, "NBN_REQUEST_TIMEOUT", 15))

    try:
        async with httpx.AsyncClient(timeout=timeout_sec) as client:
            resp = await client.get(url, headers=headers)

            # Handle 401: try refreshing token once
            if resp.status_code == 401:
                logger.info(f"NbN returned 401 for {endpoint}, attempting token refresh...")
                # Fetch fresh token (which automatically refreshes if expired)
                fresh_token = await get_linked_nbn_token(chatbot_user_id, db)
                if fresh_token and fresh_token != token:
                    headers["Authorization"] = f"Bearer {fresh_token}"
                    resp = await client.get(url, headers=headers)
                else:
                    raise NbnAuthRequiredError("MITS NbN authorization expired. Please reconnect your account.")

            if resp.status_code == 401:
                raise NbnAuthRequiredError("MITS NbN authorization expired. Please reconnect your account.")

            if resp.status_code == 403:
                raise NbnApiError("Access forbidden: your NbN account lacks required permissions for this application.")

            if resp.status_code == 404:
                return {"found": False, "message": "No active application found."}

            if resp.status_code >= 500:
                logger.error(f"NbN API server error {resp.status_code} on {url}: {resp.text}")
                raise NbnApiError("MITS NbN Portal is temporarily unavailable. Please try again shortly.", status_code=resp.status_code)

            if resp.status_code != 200:
                logger.error(f"NbN API unexpected status {resp.status_code}: {resp.text}")
                raise NbnApiError(f"NbN returned status {resp.status_code}.", status_code=resp.status_code)

            return resp.json()

    except httpx.TimeoutException:
        logger.error(f"Timeout contacting NbN endpoint {url}")
        raise NbnApiError("Request to MITS NbN Portal timed out. Please check again in a moment.")
    except httpx.RequestError as e:
        logger.error(f"Network error contacting NbN endpoint {url}: {e}")
        raise NbnApiError(f"Could not reach MITS NbN Portal: {str(e)}")


# ── Student-Specific Endpoints ───────────────────────────────

async def get_student_profile(chatbot_user_id: str, db: AsyncSession) -> Dict[str, Any]:
    """
    Fetch verified student profile from NbN (Name, Enrollment/Student ID, Branch, Semester).
    Endpoint: GET /api/chatbot/me/profile
    """
    raw = await _call_nbn_endpoint("api/chatbot/me/profile", chatbot_user_id, db)
    if not raw or not raw.get("found", True):
        return {"status": "not_found", "message": "Student profile not found on NbN."}

    data = raw.get("student") or raw.get("profile") or raw
    return {
        "status": "success",
        "student_id": data.get("student_id") or data.get("enrollment_no") or data.get("id"),
        "name": data.get("name") or data.get("full_name"),
        "email": data.get("email"),
        "branch": data.get("branch") or data.get("department"),
        "semester": data.get("semester"),
        "batch": data.get("batch") or data.get("admission_year"),
    }


def format_datetime_ist(date_val: Any) -> Optional[str]:
    """Format any date string or object into a readable IST date string (e.g., 02 Oct 2026, 02:42 PM)."""
    dt = parse_deadline_date(date_val)
    if dt:
        return dt.strftime("%d %b %Y, %I:%M %p")
    return None


async def get_no_dues_status(chatbot_user_id: str, db: AsyncSession) -> Dict[str, Any]:
    """
    Fetch comprehensive No-Dues application status for the authenticated student.
    Endpoint: GET /api/chatbot/me/no-dues
    Extracts complete section-by-section breakdown (Library, Hostel, Lab, T&P, HOD, General Office, Accounts),
    approving authorities, dues amounts, and official deadlines.
    """
    raw = await _call_nbn_endpoint("api/chatbot/me/no-dues", chatbot_user_id, db)
    if not raw or raw.get("found") is False or (raw.get("hasApplied") is False and not raw.get("applicationId") and not raw.get("_id")):
        return {
            "status": "none",
            "has_application": False,
            "message": "You currently do not have any active No-Dues application submitted on the MITS NbN Portal.",
        }

    data = raw.get("application") or raw.get("no_dues") or raw
    app_id = data.get("applicationId") or data.get("application_id") or data.get("_id") or data.get("id")
    if not app_id:
        return {
            "status": "none",
            "has_application": False,
            "message": "No active No-Dues application record found on the MITS NbN Portal.",
        }

    deadline_metrics = calculate_deadline_metrics(
        deadline_raw=data.get("deadline_date") or data.get("official_deadline") or data.get("due_date"),
        expected_days_raw=data.get("expected_processing_days") or data.get("estimated_days"),
    )

    # 1. Coordinator Gate / Verification
    coord_gate = data.get("coordinatorGate") or {}
    coord_status_obj = data.get("coordinatorStatus") or {}
    coord_status = (
        coord_gate.get("status")
        or coord_status_obj.get("status")
        or ("Approved" if data.get("coordinatorApproved") else "Pending")
    )
    coord_remarks = coord_gate.get("remarks") or coord_status_obj.get("remarks") or ""
    coord_approved_by = coord_status_obj.get("approvedBy") or ""
    coord_dues = coord_status_obj.get("duesAmount", 0)

    # 2. Section-Wise Breakdown (Department / HOD incorporates Coordinator verification; Hostel conditional on residency)
    hostel_raw = str(data.get("hostelStatus", "")).strip().lower()
    is_hosteler = hostel_raw in ("yes", "true", "hosteler", "hostel") or bool(data.get("isHosteler"))

    dept_stages = data.get("departmentStages") or {}
    depts = data.get("departments") or {}

    dept_keys_order = [
        ("department", "Department / HOD"),
        ("library", "Central Library"),
        ("hostel", "Hostel"),
        ("laboratory", "Laboratories / Workshop"),
        ("tnp", "Training & Placement (T&P)"),
        ("general_office", "General Office"),
        ("accounts", "Accounts Section"),
    ]

    section_breakdown = []
    approved_sections = []
    pending_sections = []

    for key, default_label in dept_keys_order:
        # If student is NOT a hostel resident (Day Scholar), omit the Hostel section completely
        if key == "hostel" and not is_hosteler:
            continue

        if key == "department":
            # Department / HOD and Coordinator Verification are the same single stage in MITS NbN Portal
            stage_info = dept_stages.get("department", {})
            dept_info = depts.get("department", {})

            is_approved = (
                str(dept_info.get("status", "")).lower() == "approved"
                or str(stage_info.get("status", "")).lower() == "approved"
                or str(coord_status).lower() == "approved"
            )
            sec_status = "Approved" if is_approved else (dept_info.get("status") or stage_info.get("status") or coord_status or "Pending")
            approved_by = dept_info.get("approvedBy") or coord_approved_by or ""
            approved_at_raw = dept_info.get("approvedAt")
            approved_at = format_datetime_ist(approved_at_raw) if approved_at_raw else None
            dues_amt = dept_info.get("duesAmount") or stage_info.get("duesAmount") or coord_dues or 0
            remarks = dept_info.get("remarks") or stage_info.get("remarks") or coord_remarks or ""

            section_breakdown.append({
                "section_name": "Department / HOD",
                "status": sec_status,
                "approved_by": approved_by if approved_by else None,
                "approved_at": approved_at,
                "dues_amount": dues_amt,
                "remarks": remarks,
            })
            if is_approved:
                approved_sections.append("Department / HOD")
            else:
                pending_sections.append("Department / HOD")
            continue

        stage_info = dept_stages.get(key, {})
        dept_info = depts.get(key, {})

        sec_name = stage_info.get("departmentName") or default_label
        sec_status = dept_info.get("status") or stage_info.get("status", "Pending")
        approved_by = dept_info.get("approvedBy") or ""
        approved_at_raw = dept_info.get("approvedAt")
        approved_at = format_datetime_ist(approved_at_raw) if approved_at_raw else None
        dues_amt = dept_info.get("duesAmount") or stage_info.get("duesAmount", 0)
        remarks = dept_info.get("remarks") or stage_info.get("remarks", "")

        section_breakdown.append({
            "section_name": sec_name,
            "status": sec_status,
            "approved_by": approved_by if approved_by else None,
            "approved_at": approved_at,
            "dues_amount": dues_amt,
            "remarks": remarks,
        })

        if sec_status.lower() in ("approved", "cleared"):
            approved_sections.append(sec_name)
        else:
            pending_sections.append(sec_name)

    # Any custom department stages present
    for key, stage_info in dept_stages.items():
        if key not in [k for k, _ in dept_keys_order]:
            if "hostel" in key.lower() and not is_hosteler:
                continue
            if "coordinator" in key.lower():
                continue
            sec_name = stage_info.get("departmentName", key.title())
            dept_info = depts.get(key, {})
            sec_status = dept_info.get("status") or stage_info.get("status", "Pending")
            section_breakdown.append({
                "section_name": sec_name,
                "status": sec_status,
                "approved_by": dept_info.get("approvedBy") or None,
                "approved_at": format_datetime_ist(dept_info.get("approvedAt")),
                "dues_amount": dept_info.get("duesAmount") or stage_info.get("duesAmount", 0),
                "remarks": dept_info.get("remarks") or stage_info.get("remarks", ""),
            })
            if sec_status.lower() in ("approved", "cleared"):
                approved_sections.append(sec_name)
            else:
                pending_sections.append(sec_name)

    sub_date = data.get("submissionDate") or data.get("applicationDate") or data.get("createdAt")
    formatted_sub_date = format_datetime_ist(sub_date) if sub_date else None

    return {
        "status": "success",
        "has_application": True,
        "application_type": "No-Dues Clearance",
        "application_id": app_id,
        "overall_status": data.get("overallStatus") or data.get("status") or "In Progress",
        "submitted_on": formatted_sub_date,
        "student_info": {
            "name": data.get("fullName"),
            "roll_number": data.get("rollNumber"),
            "branch": data.get("branch"),
            "pass_out_year": data.get("passOutYear"),
            "residence_type": "Hostel Resident" if is_hosteler else "Day Scholar (Non-Hosteler)",
        },
        "dues_summary": {
            "has_dues": data.get("hasDues", False),
            "total_dues_amount": data.get("totalDuesAmount", 0),
            "fee_dues_status": data.get("feeDues", "No"),
            "is_hostel_resident": is_hosteler,
            "residence_status": "Hostel Resident" if is_hosteler else "Day Scholar (Non-Hosteler)",
            "hostel_caution_money": data.get("hostelCautionMoney", "No") if is_hosteler else "N/A (Day Scholar)",
            "caution_money_refund": data.get("cautionMoneyRefund", "Yes"),
            "project_submission": data.get("projectSubmission", "Submitted"),
        },
        "section_wise_clearance": section_breakdown,
        "approved_sections_summary": approved_sections,
        "pending_sections_summary": pending_sections,
        "remaining_days_info": deadline_metrics,
        "remarks": data.get("modificationRemarks") or data.get("remarks") or "",
    }


async def get_noc_status(chatbot_user_id: str, db: AsyncSession) -> Dict[str, Any]:
    """
    Fetch latest NOC (No Objection Certificate) application status for student.
    Endpoint: GET /api/chatbot/me/noc
    """
    raw = await _call_nbn_endpoint("api/chatbot/me/noc", chatbot_user_id, db)
    if not raw or raw.get("found") is False:
        return {
            "status": "none",
            "has_application": False,
            "message": "You currently do not have an active NOC application submitted on the MITS NbN Portal.",
        }

    apps = raw.get("applications") or []
    if not apps and not raw.get("applicationId") and not raw.get("companyName"):
        return {
            "status": "none",
            "has_application": False,
            "message": "You currently do not have an active NOC application submitted on the MITS NbN Portal.",
        }

    data = apps[0] if apps else (raw.get("application") or raw)
    deadline_metrics = calculate_deadline_metrics(
        deadline_raw=data.get("deadline_date") or data.get("official_deadline") or data.get("endDate"),
        expected_days_raw=data.get("expected_processing_days") or 5,
    )

    approval_stages = data.get("approvalStages") or {}
    stages_list = []
    if isinstance(approval_stages, dict):
        # 1. Head of Department (HOD)
        if "hod" in approval_stages:
            stages_list.append({
                "stage_name": "Head of Department (HOD)",
                "status": approval_stages.get("hod", "Pending"),
            })

        # 2. Training & Placement (T&P) Office (T&P Coordinator & Office are the same stage)
        tnp_coord = approval_stages.get("tnpCoordinator")
        tnp_office = approval_stages.get("tnpOffice")

        if str(tnp_office).lower() == "rejected" or str(tnp_coord).lower() == "rejected":
            combined_tnp_status = "Rejected"
        elif str(tnp_office).lower() == "approved" or str(tnp_coord).lower() == "approved":
            combined_tnp_status = "Approved"
        else:
            combined_tnp_status = tnp_office or tnp_coord or "Pending"

        stages_list.append({
            "stage_name": "Training & Placement (T&P) Office",
            "status": combined_tnp_status,
            "remarks": data.get("remarks") if combined_tnp_status == "Rejected" else "",
        })

    sub_date = data.get("submissionDate") or data.get("submitted_at")
    return {
        "status": "success",
        "has_application": True,
        "application_type": "NOC (No Objection Certificate)",
        "application_id": data.get("applicationId") or data.get("id") or data.get("_id"),
        "company_name": data.get("companyName") or data.get("company"),
        "company_location": data.get("companyLocation") or data.get("location"),
        "duration": f"{data.get('duration')} days" if data.get("duration") else None,
        "internship_period": f"{data.get('startDate')} to {data.get('endDate')}" if data.get("startDate") else None,
        "overall_status": data.get("overallStatus") or data.get("status") or "Under Review",
        "current_stage": data.get("currentStage") or "Review",
        "submitted_on": format_datetime_ist(sub_date) if sub_date else None,
        "stages_breakdown": stages_list,
        "remaining_days_info": deadline_metrics,
        "remarks": data.get("remarks"),
    }


async def get_bonafide_status(chatbot_user_id: str, db: AsyncSession) -> Dict[str, Any]:
    """
    Fetch latest Bonafide Certificate application status.
    Endpoint: GET /api/chatbot/me/bonafide
    """
    raw = await _call_nbn_endpoint("api/chatbot/me/bonafide", chatbot_user_id, db)
    if not raw or raw.get("found") is False:
        return {
            "status": "none",
            "has_application": False,
            "message": "You currently do not have an active Bonafide application submitted on the MITS NbN Portal.",
        }

    apps = raw.get("applications") or []
    if not apps and not raw.get("applicationId") and not raw.get("purpose"):
        return {
            "status": "none",
            "has_application": False,
            "message": raw.get("message") or "You currently do not have an active Bonafide certificate application submitted on the MITS NbN Portal.",
        }

    data = apps[0] if apps else (raw.get("application") or raw)
    deadline_metrics = calculate_deadline_metrics(
        deadline_raw=data.get("deadline_date") or data.get("official_deadline"),
        expected_days_raw=data.get("expected_processing_days") or 3,
    )

    sub_date = data.get("submissionDate") or data.get("submitted_at") or data.get("createdAt")
    return {
        "status": "success",
        "has_application": True,
        "application_type": "Bonafide Certificate",
        "application_id": data.get("applicationId") or data.get("id") or data.get("_id"),
        "application_status": data.get("status") or "Processing",
        "purpose": data.get("purpose") or "Passport / Education Loan / Scholarship",
        "submitted_on": format_datetime_ist(sub_date) if sub_date else None,
        "current_department": data.get("current_department") or data.get("pending_at") or "Student Section / Registrar",
        "pending_stage": data.get("pending_stage") or "Administrative Verification",
        "approval_history": data.get("approval_history") or data.get("stages") or [],
        "remaining_days_info": deadline_metrics,
        "remarks": data.get("remarks"),
    }


async def get_application_history(chatbot_user_id: str, db: AsyncSession) -> Dict[str, Any]:
    """
    Fetch all student applications (No-Dues, NOC, Bonafide) and historical approvals.
    Endpoint: GET /api/chatbot/me/applications
    """
    raw = await _call_nbn_endpoint("api/chatbot/me/applications", chatbot_user_id, db)
    if not raw or raw.get("found") is False:
        return {
            "status": "none",
            "has_applications": False,
            "applications": [],
            "message": "No historical or active applications found on the MITS NbN Portal.",
        }

    summary_list = []
    # 1. No-Dues
    no_dues = raw.get("noDues")
    if no_dues and no_dues.get("hasApplied"):
        summary_list.append({
            "type": "No-Dues Clearance",
            "status": no_dues.get("status", "In Progress"),
            "submitted_on": format_datetime_ist(no_dues.get("submissionDate")),
            "coordinator_status": no_dues.get("coordinatorStatus", "Pending"),
        })

    # 2. NOC
    noc_obj = raw.get("noc") or {}
    for app in noc_obj.get("applications", []):
        summary_list.append({
            "type": "NOC (No Objection Certificate)",
            "id": app.get("applicationId"),
            "company": app.get("company"),
            "status": app.get("status"),
            "submitted_on": format_datetime_ist(app.get("date")),
        })

    # 3. Bonafide
    bonafide_obj = raw.get("bonafide") or {}
    for app in bonafide_obj.get("applications", []):
        summary_list.append({
            "type": "Bonafide Certificate",
            "id": app.get("applicationId"),
            "status": app.get("status"),
            "submitted_on": format_datetime_ist(app.get("date")),
        })

    # Fallback to direct array if returned
    if not summary_list and isinstance(raw, list):
        for app in raw:
            summary_list.append({
                "type": app.get("type", "Application"),
                "id": app.get("application_id") or app.get("id"),
                "status": app.get("status", "Submitted"),
                "submitted_on": format_datetime_ist(app.get("submitted_at")),
            })

    return {
        "status": "success",
        "has_applications": len(summary_list) > 0,
        "total_applications": len(summary_list),
        "applications": summary_list,
    }

