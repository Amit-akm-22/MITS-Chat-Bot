"""
Celery application for async task processing.
Used for background document processing and batch operations.
"""

from celery import Celery
from celery.schedules import crontab
from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "mits_chatbot",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_track_started=True,
    worker_max_tasks_per_child=100,
    worker_prefetch_multiplier=1,
    # ── Fail fast when no Redis broker is present (e.g. Render free tier) ──
    # Without these settings Celery retries 20 times × 1s = 20s startup delay.
    broker_connection_retry_on_startup=False,
    broker_connection_max_retries=1,
    result_backend_transport_options={"max_retries": 0},
)

# ── Scheduled jobs (requires `celery -A app.celery_app beat`) ──────────────
# Nightly knowledge-graph maintenance at 02:30 Asia/Kolkata.
celery_app.conf.beat_schedule = {
    "nightly-web-recrawl": {
        "task": "app.celery_app.nightly_web_crawl_task",
        "schedule": crontab(hour=0, minute=0),
    },
    "nightly-graph-maintenance": {
        "task": "app.celery_app.graph_maintenance_task",
        "schedule": crontab(hour=2, minute=30),
    },
}


# NOTE: the legacy `process_document_task` was removed — it called the retired
# document_processor.py (FAISS lane), which imports a non-existent `generate_embeddings`
# and would crash. Document ingestion runs via app.services.ingestion_pipeline
# (process_document_background / ingest_document); graph extraction is below.


@celery_app.task(bind=True, max_retries=2)
def extract_graph_task(self, document_id: str, force: bool = False):
    """
    Background task: build the knowledge graph for a freshly-ingested document.

    Runs AFTER chunks/embeddings are stored, so retrieval is never blocked by the
    (slow) LLM extraction. Idempotent — already-extracted chunks are skipped.
    """
    import asyncio
    from app.models.database import async_session
    from app.services.graph_extractor import extract_and_store_for_document

    async def _run():
        async with async_session() as db:
            return await extract_and_store_for_document(db, document_id, force=force)

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result = loop.run_until_complete(_run())
        return {"status": "success", **result}
    except Exception as exc:
        self.retry(exc=exc, countdown=60)


@celery_app.task(bind=True, max_retries=1)
def nightly_web_crawl_task(self):
    """Nightly 12:00 AM recrawl of MITS website (deduplicated by content_hash)."""
    import asyncio
    from app.models.database import async_session
    from app.services.ingestion_pipeline import crawl_and_ingest

    async def _run():
        async with async_session() as db:
            return await crawl_and_ingest(db, max_pages=settings.SCRAPER_MAX_PAGES)

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return {"status": "success", **loop.run_until_complete(_run())}
    except Exception as exc:
        self.retry(exc=exc, countdown=300)


@celery_app.task(bind=True, max_retries=1)
def graph_maintenance_task(self, delete_orphan_singletons: bool = False):
    """
    Nightly knowledge-graph maintenance (dedup, cleanup, orphans, embeddings).
    Scheduled via beat_schedule; also runnable on demand from the admin API.
    """
    import asyncio
    from app.models.database import async_session
    from app.services.graph_maintenance import run_nightly_maintenance

    async def _run():
        async with async_session() as db:
            return await run_nightly_maintenance(
                db, delete_orphan_singletons=delete_orphan_singletons
            )

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return {"status": "success", **loop.run_until_complete(_run())}
    except Exception as exc:
        self.retry(exc=exc, countdown=300)


def enqueue_graph_extraction(document_id: str, force: bool = False) -> None:
    """
    Fire-and-forget graph extraction for a document.

    Tries Celery first (preferred — survives worker restarts). If no broker/worker
    is reachable, logs and skips rather than breaking the ingestion request. The
    document can always be processed later via scripts/build_graph.py.
    """
    import logging
    log = logging.getLogger(__name__)
    if not settings.GRAPH_EXTRACTION_ENABLED:
        return
    try:
        extract_graph_task.delay(document_id, force)
        log.info(f"Queued graph extraction for document {document_id}")
    except Exception as e:
        log.warning(f"Could not queue graph extraction for {document_id} ({e}); "
                    f"run scripts/build_graph.py later to backfill.")
