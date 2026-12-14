"""
Pydantic schemas for API request/response validation.
Updated for structured outputs with confidence, intent, and model tracking.
"""

from pydantic import BaseModel, Field, field_validator
from typing import Dict, List, Optional
from datetime import datetime
import re


# ── Content Safety ───────────────────────────────────────

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?previous\s+(instructions?|prompts?)",
    r"you\s+are\s+now\s+",
    r"(reveal|show|print)\s+(your|the)\s+(system\s+)?prompt",
    r"act\s+as\s+(a|an)\s+",
    r"pretend\s+(to\s+be|you\s+are)",
    r"forget\s+(all\s+)?(previous|everything)",
    r"override\s+(your|all)\s+(instructions?|rules?)",
    r"<\|.*?\|>",
    r"\[INST\]",
]


# ── Chat ─────────────────────────────────────────────────

class ChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000, description="User question about MITS")
    session_id: Optional[str] = Field(None, description="Conversation/Session ID for continuity")
    conversation_id: Optional[str] = Field(None, description="Alias for persistent conversation ID")
    debug: bool = Field(False, description="Return the internal prompt for transparency/debugging")
    student_email: Optional[str] = Field(None, description="Optional student email hint (never authoritative)")


    @field_validator("question")
    @classmethod
    def sanitize_question(cls, v: str) -> str:
        # Strip excessive whitespace
        v = re.sub(r'\s+', ' ', v).strip()
        # Block prompt injection attempts
        for pattern in INJECTION_PATTERNS:
            if re.search(pattern, v, re.IGNORECASE):
                raise ValueError("Please rephrase your question about MITS.")
        return v


class Citation(BaseModel):
    title: str
    url: Optional[str] = None
    relevance_score: Optional[float] = None
    chunk_id: Optional[str] = None
    filename: Optional[str] = None
    chunk_text: Optional[str] = None
    category: Optional[str] = None
    source_type: Optional[str] = None
    trust_score: Optional[float] = None
    chunk_index: Optional[int] = None



class ChatResponse(BaseModel):
    """Structured response with confidence and model tracking."""
    answer: str
    citations: List[Citation] = []
    session_id: str
    conversation_id: Optional[str] = None
    guest_token: Optional[str] = None
    chat_id: Optional[str] = None
    cached: bool = False
    auth_url: Optional[str] = None
    response_time_ms: int
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    model_used: str = ""
    intent: str = ""
    reasoning_chain: Optional[List[Dict]] = Field(
        None,
        description="Knowledge-graph relationship steps that grounded the answer "
                    "(source → relation → target), for explainable responses.",
    )
    prompt_debug: Optional[Dict] = Field(None, description="Expert prompt transparency data if requested")


# ── Feedback ─────────────────────────────────────────────

class FeedbackRequest(BaseModel):
    rating: int = Field(..., ge=1, le=5, description="1=terrible, 5=excellent")
    feedback_text: Optional[str] = Field(None, max_length=1000)
    was_solved: Optional[bool] = Field(None, description="Whether the answer resolved the user's problem")
    category: Optional[str] = Field(None, description="Feedback category: wrong_info, incomplete, good, excellent")


class FeedbackResponse(BaseModel):
    status: str
    message: str
    suggestions_enabled: bool = False  # True when low rating triggers auto-improvement hint


# ── Documents ────────────────────────────────────────────

class DocumentUploadResponse(BaseModel):
    id: str
    filename: str
    status: str
    chunk_count: int
    message: str


class DocumentInfo(BaseModel):
    id: str
    filename: str
    file_type: str
    file_size: int
    chunk_count: int
    category: Optional[str]
    source_url: Optional[str]
    status: str
    uploaded_at: datetime
    indexed_at: Optional[datetime]


class DocumentListResponse(BaseModel):
    documents: List[DocumentInfo]
    total: int


# ── Admin ────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class GoogleVerifyRequest(BaseModel):
    credential: str


class GoogleAuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: Optional[Dict] = None



class ReindexRequest(BaseModel):
    document_ids: Optional[List[str]] = None  # None = reindex all


class ReindexResponse(BaseModel):
    status: str
    documents_processed: int
    message: str


# ── FAQ ──────────────────────────────────────────────────

class FAQCreate(BaseModel):
    question: str = Field(..., min_length=5, max_length=1000)
    answer: str = Field(..., min_length=10, max_length=5000)
    category: Optional[str] = None
    priority: int = Field(default=0, ge=0, le=100)


class FAQUpdate(BaseModel):
    question: Optional[str] = Field(None, min_length=5, max_length=1000)
    answer: Optional[str] = Field(None, min_length=10, max_length=5000)
    category: Optional[str] = None
    priority: Optional[int] = Field(None, ge=0, le=100)
    is_active: Optional[bool] = None


class FAQResponse(BaseModel):
    id: str
    question: str
    answer: str
    category: Optional[str]
    priority: int
    is_active: bool


# ── Analytics ────────────────────────────────────────────

class ChatLogInfo(BaseModel):
    id: str
    question: str
    answer: str
    intent: Optional[str] = "general"
    confidence: Optional[float] = 0.0
    response_time_ms: Optional[int] = 0
    was_helpful: Optional[bool] = None
    created_at: datetime


class AnalyticsOverview(BaseModel):
    total_chats: int
    total_documents: int
    avg_response_time_ms: float
    top_categories: List[Dict]
    daily_chat_counts: List[Dict]
    helpful_percentage: float
    avg_confidence: float
    hallucination_rate: float
    recent_chats: List[ChatLogInfo]
    system_health: Dict


# ── Health ───────────────────────────────────────────────

class HealthResponse(BaseModel):
    status: str
    version: str
    ollama: str
    embedding_model: str
    pgvector: str
    database: str
    redis: str
    uptime_seconds: float


# ── Persistent Conversations & Long-Term Memory ──────────

class ConversationCreate(BaseModel):
    title: Optional[str] = Field(default="New Conversation", max_length=255)


class ConversationUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)


class ChatMessageItem(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    metadata: Optional[Dict] = None
    token_count: int = 0
    sequence_num: int = 0
    created_at: datetime


class ConversationSummaryItem(BaseModel):
    id: str
    title: str
    summary: Optional[str] = None
    message_count: int = 0
    created_at: datetime
    updated_at: datetime
    last_message_at: Optional[datetime] = None


class ConversationListResponse(BaseModel):
    conversations: List[ConversationSummaryItem]
    total: int
    guest_token: Optional[str] = None


class ConversationDetailResponse(BaseModel):
    conversation: ConversationSummaryItem
    messages: List[ChatMessageItem]
    guest_token: Optional[str] = None


class UserMemoryItem(BaseModel):
    id: str
    memory_type: str
    content: str
    canonical_key: Optional[str] = None
    importance_score: float = 0.6
    source_conversation_id: Optional[str] = None
    expires_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class UserMemoryListResponse(BaseModel):
    memories: List[UserMemoryItem]
    total: int
