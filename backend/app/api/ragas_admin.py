"""
RAGAS Evaluation Admin API — MITS AI Assistant.
Provides endpoints for monitoring, triggering, inspecting, and exporting Ragas evaluations.
Guarded by admin authentication RBAC.
"""

import io
import csv
import json
import logging
from typing import List, Optional, Dict, Any
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status, Query, BackgroundTasks
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func

from app.models.database import get_db, RagasEvalRun, RagasEvalItem
from app.api.admin import get_current_admin
from app.config import get_settings
from app.services.fallback_store import is_db_connection_error

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(prefix="/api/admin/ragas", tags=["RAGAS Analytics"])


# ── Background Task Runner for Triggering Evaluations ──────
async def _execute_background_evaluation(run_params: Dict[str, Any]):
    """Background task to run offline evaluation without blocking the HTTP request."""
    from scripts.evaluate import run_evaluation_suite
    try:
        logger.info(f"Triggering background Ragas evaluation with params: {run_params}")
        await run_evaluation_suite(
            limit=run_params.get("limit"),
            category=run_params.get("category"),
            thresholds=run_params.get("thresholds"),
            save_to_db=True,
            triggered_by="admin_dashboard",
        )
        logger.info("Background Ragas evaluation completed successfully.")
    except Exception as e:
        logger.error(f"Background evaluation failed: {e}", exc_info=True)


# ── 1. List Evaluation Runs (Paginated & Filterable) ────────
@router.get("/runs")
async def list_evaluation_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    category: Optional[str] = None,
    model: Optional[str] = None,
    gate_status: Optional[str] = None,  # "passed" | "failed"
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """List historical evaluation runs with aggregate metric summaries."""
    query = select(RagasEvalRun).order_by(desc(RagasEvalRun.created_at))

    if model:
        query = query.where(RagasEvalRun.model_version.ilike(f"%{model}%"))
    if gate_status:
        if gate_status.lower() == "passed":
            query = query.where(RagasEvalRun.passed_quality_gate == True)
        elif gate_status.lower() == "failed":
            query = query.where(RagasEvalRun.passed_quality_gate == False)

    # Count total
    try:
        count_query = select(func.count(RagasEvalRun.id))
        total_count_res = await db.execute(count_query)
        total_runs = total_count_res.scalar() or 0

        # Paginate
        offset = (page - 1) * page_size
        query = query.offset(offset).limit(page_size)
        result = await db.execute(query)
        runs = result.scalars().all()
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return {
            "runs": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 1,
        }

    runs_data = []
    for r in runs:
        runs_data.append({
            "id": r.id,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "model_version": r.model_version,
            "prompt_version": r.prompt_version,
            "embedding_model": r.embedding_model,
            "dataset_version": r.dataset_version,
            "total_samples": r.total_samples,
            "faithfulness_score": r.faithfulness_score,
            "answer_relevancy_score": r.answer_relevancy_score,
            "context_precision_score": r.context_precision_score,
            "context_recall_score": r.context_recall_score,
            "answer_correctness_score": r.answer_correctness_score,
            "overall_score": r.overall_score,
            "passed_quality_gate": r.passed_quality_gate,
            "duration_seconds": r.duration_seconds,
            "triggered_by": r.triggered_by,
            "status": r.status,
            "thresholds": r.thresholds,
        })

    return {
        "runs": runs_data,
        "total": total_runs,
        "page": page,
        "page_size": page_size,
        "total_pages": (total_runs + page_size - 1) // page_size if page_size else 1,
    }


# ── 2. Get Single Run Details & Individual Question Audits ──
@router.get("/runs/{run_id}")
async def get_evaluation_run_detail(
    run_id: str,
    category_filter: Optional[str] = None,
    failed_only: bool = False,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """Retrieve in-depth details of a specific evaluation run and its test items."""
    stmt = select(RagasEvalRun).where(RagasEvalRun.id == run_id)
    res = await db.execute(stmt)
    run = res.scalar_one_or_none()

    if not run:
        raise HTTPException(status_code=404, detail="Evaluation run not found")

    # Fetch items
    item_query = select(RagasEvalItem).where(RagasEvalItem.run_id == run_id)
    if category_filter:
        item_query = item_query.where(RagasEvalItem.category.ilike(category_filter))
    if failed_only:
        item_query = item_query.where(RagasEvalItem.passed_gate == False)

    item_query = item_query.order_by(RagasEvalItem.category, RagasEvalItem.created_at)
    item_res = await db.execute(item_query)
    items = item_res.scalars().all()

    # Category breakdown
    category_stats: Dict[str, Dict[str, Any]] = {}
    for item in items:
        cat = item.category or "General"
        if cat not in category_stats:
            category_stats[cat] = {
                "count": 0,
                "passed": 0,
                "faithfulness": [],
                "answer_relevancy": [],
                "context_precision": [],
                "context_recall": [],
                "answer_correctness": [],
            }
        category_stats[cat]["count"] += 1
        if item.passed_gate:
            category_stats[cat]["passed"] += 1
        if item.faithfulness is not None: category_stats[cat]["faithfulness"].append(item.faithfulness)
        if item.answer_relevancy is not None: category_stats[cat]["answer_relevancy"].append(item.answer_relevancy)
        if item.context_precision is not None: category_stats[cat]["context_precision"].append(item.context_precision)
        if item.context_recall is not None: category_stats[cat]["context_recall"].append(item.context_recall)
        if item.answer_correctness is not None: category_stats[cat]["answer_correctness"].append(item.answer_correctness)

    category_summary = {}
    for cat, s in category_stats.items():
        category_summary[cat] = {
            "total": s["count"],
            "passed": s["passed"],
            "pass_rate": round((s["passed"] / s["count"]) * 100, 1) if s["count"] else 0.0,
            "avg_faithfulness": round(sum(s["faithfulness"]) / len(s["faithfulness"]), 3) if s["faithfulness"] else None,
            "avg_relevancy": round(sum(s["answer_relevancy"]) / len(s["answer_relevancy"]), 3) if s["answer_relevancy"] else None,
            "avg_precision": round(sum(s["context_precision"]) / len(s["context_precision"]), 3) if s["context_precision"] else None,
            "avg_recall": round(sum(s["context_recall"]) / len(s["context_recall"]), 3) if s["context_recall"] else None,
            "avg_correctness": round(sum(s["answer_correctness"]) / len(s["answer_correctness"]), 3) if s["answer_correctness"] else None,
        }

    items_data = [
        {
            "id": it.id,
            "question": it.question,
            "category": it.category,
            "ground_truth": it.ground_truth,
            "generated_answer": it.generated_answer,
            "retrieved_contexts": it.retrieved_contexts or [],
            "faithfulness": it.faithfulness,
            "answer_relevancy": it.answer_relevancy,
            "context_precision": it.context_precision,
            "context_recall": it.context_recall,
            "answer_correctness": it.answer_correctness,
            "passed_gate": it.passed_gate,
            "error_details": it.error_details,
        }
        for it in items
    ]

    return {
        "run": {
            "id": run.id,
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "model_version": run.model_version,
            "prompt_version": run.prompt_version,
            "embedding_model": run.embedding_model,
            "retrieval_config": run.retrieval_config,
            "dataset_version": run.dataset_version,
            "total_samples": run.total_samples,
            "faithfulness_score": run.faithfulness_score,
            "answer_relevancy_score": run.answer_relevancy_score,
            "context_precision_score": run.context_precision_score,
            "context_recall_score": run.context_recall_score,
            "answer_correctness_score": run.answer_correctness_score,
            "overall_score": run.overall_score,
            "passed_quality_gate": run.passed_quality_gate,
            "thresholds": run.thresholds,
            "duration_seconds": run.duration_seconds,
            "triggered_by": run.triggered_by,
            "status": run.status,
        },
        "category_summary": category_summary,
        "items": items_data,
    }


# ── 3. Score Trends Across Recent Runs ─────────────────────
@router.get("/trends")
async def get_metric_trends(
    limit: int = Query(10, ge=3, le=50),
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """Return historical score trends across the last N evaluation runs."""
    stmt = (
        select(RagasEvalRun)
        .order_by(RagasEvalRun.created_at.asc())
        .limit(limit)
    )
    try:
        result = await db.execute(stmt)
        runs = result.scalars().all()
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return {"trends": []}

    trends = [
        {
            "run_id": r.id[:8],
            "date": r.created_at.strftime("%b %d %H:%M") if r.created_at else "",
            "model": r.model_version,
            "faithfulness": r.faithfulness_score or 0.0,
            "answer_relevancy": r.answer_relevancy_score or 0.0,
            "context_precision": r.context_precision_score or 0.0,
            "context_recall": r.context_recall_score or 0.0,
            "answer_correctness": r.answer_correctness_score or 0.0,
            "overall": r.overall_score or 0.0,
            "passed": r.passed_quality_gate,
        }
        for r in runs
    ]

    return {"trends": trends}


# ── 4. Trigger Offline Evaluation Run ──────────────────────
@router.post("/trigger")
async def trigger_evaluation_run(
    background_tasks: BackgroundTasks,
    limit: Optional[int] = Query(None, ge=1, le=50),
    category: Optional[str] = None,
    min_faithfulness: float = Query(0.70),
    min_relevancy: float = Query(0.70),
    min_precision: float = Query(0.60),
    min_recall: float = Query(0.60),
    min_correctness: float = Query(0.65),
    min_overall: float = Query(0.65),
    admin: str = Depends(get_current_admin),
):
    """
    Launch an asynchronous offline Ragas evaluation job.
    Does not impact live student queries or chatbot latency.
    """
    run_params = {
        "limit": limit,
        "category": category,
        "thresholds": {
            "faithfulness": min_faithfulness,
            "answer_relevancy": min_relevancy,
            "context_precision": min_precision,
            "context_recall": min_recall,
            "answer_correctness": min_correctness,
            "overall": min_overall,
        }
    }
    background_tasks.add_task(_execute_background_evaluation, run_params)

    return {
        "message": "Offline RAGAS evaluation triggered in background.",
        "status": "queued",
        "parameters": run_params,
        "notice": "This process runs asynchronously and does not affect live student chat latency.",
    }


# ── 5. Export Evaluation Report (JSON or CSV) ──────────────
@router.get("/export/{run_id}")
async def export_evaluation_report(
    run_id: str,
    format: str = Query("json", regex="^(json|csv)$"),
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """Export complete evaluation run audit as downloadable JSON or CSV."""
    stmt = select(RagasEvalRun).where(RagasEvalRun.id == run_id)
    res = await db.execute(stmt)
    run = res.scalar_one_or_none()

    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    item_stmt = select(RagasEvalItem).where(RagasEvalItem.run_id == run_id).order_by(RagasEvalItem.category)
    item_res = await db.execute(item_stmt)
    items = item_res.scalars().all()

    if format.lower() == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Item ID", "Category", "Question", "Ground Truth", "Generated Answer",
            "Faithfulness", "Answer Relevancy", "Context Precision", "Context Recall", "Answer Correctness",
            "Passed Gate", "Error Details"
        ])
        for it in items:
            writer.writerow([
                it.id,
                it.category,
                it.question,
                it.ground_truth,
                it.generated_answer.replace("\n", " "),
                it.faithfulness,
                it.answer_relevancy,
                it.context_precision,
                it.context_recall,
                it.answer_correctness,
                "PASS" if it.passed_gate else "FAIL",
                it.error_details or "",
            ])
        output.seek(0)
        return StreamingResponse(
            io.BytesIO(output.getvalue().encode("utf-8")),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=ragas_run_{run_id[:8]}.csv"},
        )

    # Return JSON export
    payload = {
        "run_id": run.id,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "model_version": run.model_version,
        "prompt_version": run.prompt_version,
        "embedding_model": run.embedding_model,
        "retrieval_config": run.retrieval_config,
        "dataset_version": run.dataset_version,
        "overall_score": run.overall_score,
        "passed_quality_gate": run.passed_quality_gate,
        "metrics": {
            "faithfulness": run.faithfulness_score,
            "answer_relevancy": run.answer_relevancy_score,
            "context_precision": run.context_precision_score,
            "context_recall": run.context_recall_score,
            "answer_correctness": run.answer_correctness_score,
        },
        "thresholds": run.thresholds,
        "duration_seconds": run.duration_seconds,
        "items": [
            {
                "id": it.id,
                "category": it.category,
                "question": it.question,
                "ground_truth": it.ground_truth,
                "generated_answer": it.generated_answer,
                "retrieved_contexts": it.retrieved_contexts,
                "faithfulness": it.faithfulness,
                "answer_relevancy": it.answer_relevancy,
                "context_precision": it.context_precision,
                "context_recall": it.context_recall,
                "answer_correctness": it.answer_correctness,
                "passed_gate": it.passed_gate,
            }
            for it in items
        ]
    }
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f"attachment; filename=ragas_run_{run_id[:8]}.json"}
    )
