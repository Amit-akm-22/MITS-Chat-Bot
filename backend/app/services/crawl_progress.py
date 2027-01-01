"""
Live Crawl Progress Tracker for Admin Dashboard Monitoring.

Tracks real-time state of active and recently completed web crawls:
- Current phase & exact URL being crawled/ingested
- Pages done vs queue URLs & page budget remaining
- Chunks indexed, duplicates skipped, PDFs found, errors
- Rolling recent event log & graceful cancellation support
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


_MAX_LOG_EVENTS = 30


@dataclass
class CrawlProgressTracker:
    job_id: Optional[str] = None
    status: str = "idle"  # idle | discovering | crawling | ingesting | cancelling | completed | cancelled | failed
    phase: str = "Ready to start"
    target_url: str = ""
    current_url: str = ""
    max_pages: int = 300
    visited_count: int = 0
    scraped_count: int = 0
    queue_remaining: int = 0
    discovered_total: int = 0
    pages_to_ingest: int = 0
    pages_ingested: int = 0
    chunks_indexed: int = 0
    duplicates_skipped: int = 0
    pdfs_discovered: int = 0
    errors_count: int = 0
    error_message: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    _start_mono: float = 0.0
    cancel_requested: bool = False
    recent_events: List[Dict[str, str]] = field(default_factory=list)

    def is_running(self) -> bool:
        return self.status in {"discovering", "crawling", "ingesting", "cancelling"}

    def start(self, target_url: str, max_pages: int) -> str:
        job_id = str(uuid.uuid4())[:12]
        self.job_id = job_id
        self.status = "discovering"
        self.phase = "Discovering robots.txt & sitemap..."
        self.target_url = target_url
        self.current_url = target_url
        self.max_pages = max_pages
        self.visited_count = 0
        self.scraped_count = 0
        self.queue_remaining = 0
        self.discovered_total = 0
        self.pages_to_ingest = 0
        self.pages_ingested = 0
        self.chunks_indexed = 0
        self.duplicates_skipped = 0
        self.pdfs_discovered = 0
        self.errors_count = 0
        self.error_message = None
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.finished_at = None
        self._start_mono = time.monotonic()
        self.cancel_requested = False
        self.recent_events = []
        self.add_event("info", f"Started crawl from {target_url} (limit: {max_pages} pages)")
        return job_id

    def add_event(self, level: str, message: str) -> None:
        ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
        self.recent_events.append({"ts": ts, "level": level, "message": message[:220]})
        if len(self.recent_events) > _MAX_LOG_EVENTS:
            self.recent_events = self.recent_events[-_MAX_LOG_EVENTS:]

    def request_cancel(self) -> bool:
        if not self.is_running():
            return False
        self.cancel_requested = True
        self.status = "cancelling"
        self.phase = "Stopping cleanly after current page..."
        self.add_event("warn", "Stop requested by admin — finishing current operation cleanly...")
        return True

    def update(self, **kwargs: Any) -> None:
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)

    def finish(
        self,
        *,
        status: Optional[str] = None,
        phase: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> None:
        if status:
            self.status = status
        elif self.cancel_requested:
            self.status = "cancelled"
        else:
            self.status = "completed"

        if phase:
            self.phase = phase
        elif self.status == "cancelled":
            self.phase = f"Stopped — indexed {self.chunks_indexed} chunk(s) from {self.pages_ingested} page(s)"
        elif self.status == "failed":
            self.phase = f"Failed: {error_message or 'Unknown error'}"
        else:
            self.phase = f"Completed — {self.pages_ingested} new doc(s), {self.chunks_indexed} chunk(s) indexed"

        self.error_message = error_message
        self.queue_remaining = 0
        self.current_url = ""
        self.finished_at = datetime.now(timezone.utc).isoformat()
        lvl = "error" if self.status == "failed" else ("warn" if self.status == "cancelled" else "success")
        self.add_event(lvl, self.phase)

    def _compute_progress_percent(self) -> int:
        if self.status == "idle":
            return 0
        if self.status == "completed":
            return 100
        if self.status in {"failed", "cancelled"}:
            return max(5, min(99, self._estimate_active_progress()))
        return self._estimate_active_progress()

    def _estimate_active_progress(self) -> int:
        if self.status == "discovering":
            return 5
        if self.status in {"crawling", "cancelling"}:
            est_target = max(1, min(self.max_pages, max(self.scraped_count + self.queue_remaining, 1)))
            ratio = min(1.0, self.scraped_count / est_target) if est_target else 0.0
            # Streaming mode crawls and stores in DB concurrently (5% -> 96%)
            if self.pages_to_ingest == 0 and (self.pages_ingested > 0 or self.duplicates_skipped > 0):
                return max(6, min(96, int(5 + ratio * 91)))
            return max(6, min(85, int(5 + ratio * 80)))
        if self.status == "ingesting":
            total = max(1, self.pages_to_ingest or self.scraped_count or 1)
            done = self.pages_ingested + self.duplicates_skipped
            ratio = min(1.0, done / total)
            return max(66, min(98, int(65 + ratio * 33)))
        return 0

    def snapshot(self) -> Dict[str, Any]:
        elapsed = round(time.monotonic() - self._start_mono, 1) if self._start_mono else 0.0
        if self.status in {"completed", "cancelled", "failed"} and self.finished_at and self.started_at:
            try:
                t0 = datetime.fromisoformat(self.started_at)
                t1 = datetime.fromisoformat(self.finished_at)
                elapsed = round(max(0.0, (t1 - t0).total_seconds()), 1)
            except Exception:
                pass

        remaining_in_budget = max(0, self.max_pages - self.scraped_count) if self.is_running() else 0
        if self.status == "ingesting":
            done_ingest = self.pages_ingested + self.duplicates_skipped
            remaining_work = max(0, (self.pages_to_ingest or self.scraped_count) - done_ingest)
        elif self.is_running():
            remaining_work = min(self.queue_remaining, remaining_in_budget) if self.queue_remaining else remaining_in_budget
        else:
            remaining_work = 0

        return {
            "job_id": self.job_id,
            "status": self.status,
            "is_running": self.is_running(),
            "phase": self.phase,
            "target_url": self.target_url,
            "current_url": self.current_url,
            "progress_percent": self._compute_progress_percent(),
            "max_pages": self.max_pages,
            "visited_count": self.visited_count,
            "scraped_count": self.scraped_count,
            "queue_remaining": self.queue_remaining,
            "remaining_estimate": remaining_work,
            "discovered_total": self.discovered_total,
            "pages_to_ingest": self.pages_to_ingest,
            "pages_ingested": self.pages_ingested,
            "chunks_indexed": self.chunks_indexed,
            "duplicates_skipped": self.duplicates_skipped,
            "pdfs_discovered": self.pdfs_discovered,
            "errors_count": self.errors_count,
            "error_message": self.error_message,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed_seconds": elapsed,
            "cancel_requested": self.cancel_requested,
            "recent_events": list(self.recent_events),
        }


crawl_tracker = CrawlProgressTracker()
