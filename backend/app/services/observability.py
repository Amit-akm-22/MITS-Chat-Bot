"""
Langfuse Observability Service ΓÇö traces, metrics, and quality tracking.

Tracks:
- Every chat interaction (latency, model, intent, confidence)
- Retrieval quality (chunks retrieved, rerank scores)
- User feedback correlation
- Error rates and patterns
"""

import logging
from typing import Dict, List, Optional

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

import logging
import time
from typing import Dict, List, Optional, Any, Generator
from contextlib import contextmanager

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

class ObservabilityManager:
    """Modern singleton manager for Langfuse observability."""
    _instance = None
    _client = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(ObservabilityManager, cls).__new__(cls)
            cls._instance._initialize_client()
        return cls._instance

    def _initialize_client(self):
        if not settings.LANGFUSE_ENABLED:
            return
        try:
            from langfuse import Langfuse
            self._client = Langfuse(
                public_key=settings.LANGFUSE_PUBLIC_KEY,
                secret_key=settings.LANGFUSE_SECRET_KEY,
                host=settings.LANGFUSE_HOST,
            )
            logger.info("Langfuse observability initialized successfully.")
        except Exception as e:
            logger.warning(f"Langfuse init failed: {e}")

    @property
    def client(self):
        return self._client

    def flush(self):
        if self._client:
            try:
                self._client.flush()
            except Exception as e:
                logger.warning(f"Langfuse flush failed: {e}")

observability = ObservabilityManager()

@contextmanager
def trace_stream(name: str, session_id: str, user_input: Any) -> Generator[Any, None, None]:
    """Context manager for tracing an entire stream lifecycle."""
    client = observability.client
    if not client:
        yield None
        return

    trace = None
    try:
        trace = client.trace(
            name=name,
            session_id=session_id,
            input=user_input,
        )
        yield trace
    except Exception as e:
        logger.error(f"Trace stream failed: {e}")
        yield None
    finally:
        if client:
            client.flush()

@contextmanager
def trace_span(trace: Any, name: str, span_input: Any = None) -> Generator[Any, None, None]:
    """Context manager for tracking a sub-process span (e.g. retrieval)."""
    if not trace:
        yield None
        return

    span = None
    try:
        span = trace.span(name=name, input=span_input)
        yield span
    except Exception as e:
        logger.error(f"Span failed: {e}")
        yield None

@contextmanager
def trace_generation(trace: Any, name: str, model: str, prompt: Any, model_params: Optional[Dict] = None) -> Generator[Any, None, None]:
    """Context manager for tracking LLM generation."""
    if not trace:
        yield None
        return

    generation = None
    try:
        gen_kwargs = dict(name=name, model=model, input=prompt)
        if model_params:
            gen_kwargs["model_parameters"] = model_params
        generation = trace.generation(**gen_kwargs)
        yield generation
    except Exception as e:
        logger.error(f"Generation trace failed: {e}")
        yield None

def trace_feedback(session_id: str, chat_id: str, rating: int):
    """Record user feedback asynchronously."""
    client = observability.client
    if not client:
        return

    try:
        client.score(
            trace_id=session_id,
            name="user_feedback",
            value=rating,
            comment=f"chat_id={chat_id}",
        )
    except Exception as e:
        logger.warning(f"Langfuse feedback trace failed: {e}")
    finally:
        observability.flush()
