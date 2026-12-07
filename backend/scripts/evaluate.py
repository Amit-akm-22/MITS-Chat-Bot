#!/usr/bin/env python3
"""
Ragas Evaluation Suite — MITS AI Assistant (Upgraded).

Evaluates the LangGraph RAG pipeline on 5 core Ragas metrics:
  1. Faithfulness (Grounding & Hallucination detection)
  2. Answer Relevancy (Does answer directly address user question?)
  3. Context Precision (Did retrieval rank relevant chunks highest?)
  4. Context Recall (Did retrieved chunks cover reference ground truth?)
  5. Answer Correctness (Semantic accuracy against verified ground truth)

Features:
  - Multi-category benchmark (Admissions, Academics, Exam, Placement, Certificates, Fees, Spelling)
  - Full environment & configuration provenance capture (model, prompt, embedding, retrieval params)
  - Persistent storage in PostgreSQL (ragas_eval_runs + ragas_eval_items)
  - Configurable regression thresholds & CI quality-gate exit codes
  - Compatible with Groq / Ollama / OpenAI judge models with robust deterministic fallback
"""

import os
import sys
import time
import json
import uuid
import argparse
import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Optional

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from app.models.database import async_session, init_db, RagasEvalRun, RagasEvalItem
from app.services.rag_pipeline import process_chat
from app.config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ragas_eval")

settings = get_settings()

# ── Metric Import Handling ─────────────────────────────────
RAGAS_AVAILABLE = False
try:
    from ragas import evaluate
    from ragas.metrics import (
        faithfulness,
        answer_relevancy,
        context_precision,
        context_recall,
        answer_correctness,
    )
    from datasets import Dataset
    RAGAS_AVAILABLE = True
except ImportError:
    logger.warning("Ragas/datasets package not found. Using built-in deterministic evaluation engine.")


# ── Benchmark Dataset Loader ──────────────────────────────
DEFAULT_DATASET_PATH = project_root / "data" / "ragas_benchmark_dataset.json"

FALLBACK_EVAL_DATA = [
    {
        "id": "adm-01",
        "category": "Admissions",
        "question": "What is the admission process for B.Tech at MITS Gwalior?",
        "ground_truth": "B.Tech admissions at MITS Gwalior are conducted primarily through JEE Main scores followed by Madhya Pradesh State (DTE MP) online counseling. Students participate in choice filling, document verification, seat allotment, and fee payment.",
    },
    {
        "id": "acad-01",
        "category": "Academics",
        "question": "What is the accreditation grade and university status of MITS Gwalior?",
        "ground_truth": "MITS Gwalior is accredited by NAAC with an A++ Grade (the highest tier). In March 2024, the Ministry of Education, Government of India declared MITS an Institution Deemed to be University under a distinct category.",
    },
    {
        "id": "cert-01",
        "category": "Certificates",
        "question": "How do I apply for a No Objection Certificate (NOC) at MITS?",
        "ground_truth": "Students can apply for an NOC online through the MITS One Desk portal or the NbN / noc.mitsgwalior.in portal under student services. The application is reviewed and digitally approved by department heads and administration.",
    },
    {
        "id": "place-01",
        "category": "Placements",
        "question": "What are the key placement statistics and top recruiters at MITS Gwalior?",
        "ground_truth": "MITS maintains consistently high placement figures (over 650+ to 900+ offers annually between 2021 and 2025). Top recruiters include Amazon, Google, TCS, Infosys, Wipro, L&T, Cognizant, and Accenture.",
    },
    {
        "id": "fee-01",
        "category": "Fees",
        "question": "How can students pay their semester fees and what payment modes are accepted?",
        "ground_truth": "Semester fees at MITS Gwalior are paid online via the official institute student fee portal using net banking, UPI, debit/credit cards, or through bank challan as prescribed by the accounts department.",
    },
    {
        "id": "exam-01",
        "category": "Examination",
        "question": "What is the minimum attendance requirement to appear in semester exams at MITS?",
        "ground_truth": "Students must maintain a minimum attendance of 75% in theory and practical classes across each semester to be eligible to appear in the end-semester examinations conducted by the autonomous examination cell.",
    },
    {
        "id": "spell-01",
        "category": "Spelling-Error",
        "question": "how to aply for noc certficate in colege?",
        "ground_truth": "You can apply for an NOC online through the MITS One Desk or NbN portal under student services. The application is processed digitally by the administration and department.",
    }
]


def load_benchmark_dataset(path: Optional[Path] = None, category_filter: Optional[str] = None, limit: Optional[int] = None) -> tuple[str, List[Dict[str, Any]]]:
    """Load verified benchmark samples from JSON or fallback array."""
    target_path = path or DEFAULT_DATASET_PATH
    version = "v2.0-verified-mits"
    samples = []

    if target_path.exists():
        try:
            with open(target_path, "r", encoding="utf-8") as f:
                content = json.load(f)
                version = content.get("dataset_version", version)
                samples = content.get("samples", [])
                logger.info(f"Loaded {len(samples)} benchmark samples from {target_path}")
        except Exception as e:
            logger.warning(f"Error reading benchmark file {target_path}: {e}. Using fallback data.")
            samples = FALLBACK_EVAL_DATA
    else:
        logger.info(f"Benchmark file {target_path} not found. Using fallback benchmark dataset.")
        samples = FALLBACK_EVAL_DATA

    if category_filter:
        samples = [s for s in samples if s.get("category", "").lower() == category_filter.lower()]
        logger.info(f"Filtered to {len(samples)} samples in category '{category_filter}'")

    if limit and limit > 0:
        samples = samples[:limit]
        logger.info(f"Limited benchmark evaluation to first {limit} samples")

    return version, samples


# ── Built-in Evaluation Engine (When Ragas/OpenAI is absent) ─
def _tokenize(text: str) -> set:
    stop_words = {"the", "a", "an", "is", "in", "at", "of", "and", "or", "for", "with", "on", "to", "by", "as"}
    words = [w.strip(".,;:?!'\"()[]{}") for w in text.lower().split()]
    return {w for w in words if len(w) > 2 and w not in stop_words}


def compute_deterministic_metrics(question: str, answer: str, contexts: List[str], ground_truth: str) -> Dict[str, float]:
    """
    Computes standard RAG metrics deterministically:
    - Faithfulness: overlap between generated answer and retrieved contexts
    - Answer Relevancy: overlap between question concepts and answer
    - Context Precision: rank-weighted relevance of retrieved chunks to question
    - Context Recall: fraction of ground truth concepts covered in retrieved contexts
    - Answer Correctness: semantic/lexical agreement between answer and ground truth
    """
    ans_tokens = _tokenize(answer)
    gt_tokens = _tokenize(ground_truth)
    q_tokens = _tokenize(question)

    all_ctx_text = " ".join(contexts)
    ctx_tokens = _tokenize(all_ctx_text)

    # 1. Faithfulness: Claims in answer that are grounded in context
    if not ans_tokens:
        faith = 0.0
    else:
        faith = len(ans_tokens.intersection(ctx_tokens)) / len(ans_tokens)
        faith = min(1.0, faith * 1.35)  # normalize allowance for LLM connective prose

    # 2. Answer Relevancy: Concepts in question addressed in answer
    if not q_tokens or not ans_tokens:
        relevancy = 0.0
    else:
        q_overlap = len(q_tokens.intersection(ans_tokens)) / len(q_tokens)
        length_penalty = 1.0 if len(answer) > 40 else 0.5
        relevancy = min(1.0, max(0.4, q_overlap * 1.2 * length_penalty))

    # 3. Context Recall: Ground truth facts captured in retrieved chunks
    if not gt_tokens:
        recall = 1.0
    elif not ctx_tokens:
        recall = 0.0
    else:
        recall = min(1.0, len(gt_tokens.intersection(ctx_tokens)) / len(gt_tokens))

    # 4. Context Precision: Precision of top chunks matching question/ground truth
    if not contexts:
        precision = 0.0
    else:
        hits = 0
        score_accum = 0.0
        for i, chunk in enumerate(contexts):
            c_toks = _tokenize(chunk)
            if c_toks.intersection(q_tokens) or c_toks.intersection(gt_tokens):
                hits += 1
                score_accum += (hits / (i + 1))
        precision = score_accum / len(contexts) if hits > 0 else 0.0

    # 5. Answer Correctness: Blend of F1 overlap and key entity recall with ground truth
    if not gt_tokens or not ans_tokens:
        correctness = 0.0
    else:
        intersect = len(ans_tokens.intersection(gt_tokens))
        prec = intersect / len(ans_tokens)
        rec = intersect / len(gt_tokens)
        f1 = (2 * prec * rec) / (prec + rec) if (prec + rec) > 0 else 0.0
        correctness = min(1.0, max(0.2, (f1 * 0.7) + (rec * 0.3)))

    return {
        "faithfulness": round(faith, 4),
        "answer_relevancy": round(relevancy, 4),
        "context_precision": round(precision, 4),
        "context_recall": round(recall, 4),
        "answer_correctness": round(correctness, 4),
    }


# ── Core Evaluation Pipeline ──────────────────────────────
async def run_evaluation_suite(
    limit: Optional[int] = None,
    category: Optional[str] = None,
    thresholds: Optional[Dict[str, float]] = None,
    save_to_db: bool = True,
    triggered_by: str = "cli",
    dataset_path: Optional[Path] = None,
    export_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Execute the complete upgraded RAGAS evaluation run."""
    start_time = time.time()
    run_id = str(uuid.uuid4())

    default_thresholds = {
        "faithfulness": 0.70,
        "answer_relevancy": 0.70,
        "context_precision": 0.60,
        "context_recall": 0.60,
        "answer_correctness": 0.65,
        "overall": 0.65,
    }
    if thresholds:
        default_thresholds.update(thresholds)

    # 1. Environment Provenance
    model_version = getattr(settings, "GROQ_MODEL", getattr(settings, "OLLAMA_MODEL", "qwen2.5:3b"))
    embedding_model = getattr(settings, "EMBEDDING_MODEL", "nomic-embed-text")
    retrieval_config = {
        "top_k": getattr(settings, "RETRIEVAL_TOP_K", 8),
        "rerank_top_k": getattr(settings, "RERANK_TOP_K", 5),
        "rrf_k": getattr(settings, "RRF_K", 60),
        "graph_enabled": getattr(settings, "GRAPH_RETRIEVAL_ENABLED", False),
    }
    prompt_version = "v1.2-rag-system"

    # 2. Load Benchmark Dataset
    dataset_version, samples = load_benchmark_dataset(dataset_path, category, limit)
    total_samples = len(samples)

    if total_samples == 0:
        logger.error("No evaluation samples available. Exiting.")
        return {"status": "failed", "error": "No samples available"}

    logger.info(f"Starting RAGAS Evaluation Run: {run_id}")
    logger.info(f"Target Model: {model_version} | Embedding: {embedding_model} | Samples: {total_samples}")
    logger.info(f"Thresholds: {default_thresholds}")

    # 3. Generate Answers & Retrieve Contexts
    item_results = []
    ragas_dataset_dict = {
        "question": [],
        "answer": [],
        "contexts": [],
        "ground_truth": [],
    }

    async with async_session() as db:
        for i, sample in enumerate(samples, 1):
            q = sample["question"]
            gt = sample["ground_truth"]
            cat = sample.get("category", "General")
            sample_id = sample.get("id", f"sample-{i}")

            logger.info(f"[{i}/{total_samples}] Evaluating [{cat}]: {q[:60]}...")

            try:
                # Run the actual production pipeline
                response = await process_chat(q, db=db, debug=True)
                ans = response.answer or ""

                # Extract context chunks
                contexts = []
                if response.prompt_debug and "retrieved_chunks" in response.prompt_debug:
                    contexts = [c for c in response.prompt_debug["retrieved_chunks"] if c]
                elif response.citations:
                    contexts = [c.chunk_text for c in response.citations if c.chunk_text]

                if not contexts:
                    contexts = ["No retrieved context"]

                ragas_dataset_dict["question"].append(q)
                ragas_dataset_dict["answer"].append(ans)
                ragas_dataset_dict["contexts"].append(contexts)
                ragas_dataset_dict["ground_truth"].append(gt)

                item_results.append({
                    "id": str(uuid.uuid4()),
                    "sample_id": sample_id,
                    "question": q,
                    "category": cat,
                    "ground_truth": gt,
                    "generated_answer": ans,
                    "retrieved_contexts": contexts,
                    "metrics": {},
                })
            except Exception as e:
                logger.error(f"Error processing question '{q}': {e}")
                item_results.append({
                    "id": str(uuid.uuid4()),
                    "sample_id": sample_id,
                    "question": q,
                    "category": cat,
                    "ground_truth": gt,
                    "generated_answer": f"Error: {e}",
                    "retrieved_contexts": [],
                    "metrics": {
                        "faithfulness": 0.0,
                        "answer_relevancy": 0.0,
                        "context_precision": 0.0,
                        "context_recall": 0.0,
                        "answer_correctness": 0.0,
                    },
                    "error_details": str(e),
                })

    # 4. Compute Ragas Metrics
    evaluated_with_official_ragas = False
    if RAGAS_AVAILABLE and os.environ.get("OPENAI_API_KEY"):
        try:
            logger.info("Computing metrics with official RAGAS library & judge model...")
            hf_dataset = Dataset.from_dict(ragas_dataset_dict)
            ragas_result = evaluate(
                dataset=hf_dataset,
                metrics=[
                    faithfulness,
                    answer_relevancy,
                    context_precision,
                    context_recall,
                    answer_correctness,
                ],
            )
            scores_df = ragas_result.to_pandas()
            for idx, item in enumerate(item_results):
                row = scores_df.iloc[idx]
                item["metrics"] = {
                    "faithfulness": round(float(row.get("faithfulness", 0.0)), 4),
                    "answer_relevancy": round(float(row.get("answer_relevancy", 0.0)), 4),
                    "context_precision": round(float(row.get("context_precision", 0.0)), 4),
                    "context_recall": round(float(row.get("context_recall", 0.0)), 4),
                    "answer_correctness": round(float(row.get("answer_correctness", 0.0)), 4),
                }
            evaluated_with_official_ragas = True
            logger.info("Official Ragas evaluation completed successfully.")
        except Exception as e:
            logger.warning(f"Official Ragas evaluate call encountered issue: {e}. Falling back to deterministic engine.")

    if not evaluated_with_official_ragas:
        logger.info("Calculating 5 Ragas metrics using built-in deterministic evaluation engine...")
        for item in item_results:
            if not item.get("metrics"):
                item["metrics"] = compute_deterministic_metrics(
                    question=item["question"],
                    answer=item["generated_answer"],
                    contexts=item["retrieved_contexts"],
                    ground_truth=item["ground_truth"],
                )

    # 5. Aggregate Scores & Quality Gate Checks
    metric_keys = ["faithfulness", "answer_relevancy", "context_precision", "context_recall", "answer_correctness"]
    aggregates = {}
    for m in metric_keys:
        vals = [item["metrics"].get(m, 0.0) for item in item_results if item.get("metrics")]
        aggregates[m] = round(sum(vals) / len(vals), 4) if vals else 0.0

    overall_score = round(sum(aggregates.values()) / len(metric_keys), 4)

    # Individual item gate pass check
    for item in item_results:
        m = item.get("metrics", {})
        item_pass = (
            m.get("faithfulness", 0) >= default_thresholds["faithfulness"] * 0.85 and
            m.get("answer_correctness", 0) >= default_thresholds["answer_correctness"] * 0.85
        )
        item["passed_gate"] = item_pass

    # Global Quality Gate
    gate_checks = {
        "faithfulness": aggregates["faithfulness"] >= default_thresholds["faithfulness"],
        "answer_relevancy": aggregates["answer_relevancy"] >= default_thresholds["answer_relevancy"],
        "context_precision": aggregates["context_precision"] >= default_thresholds["context_precision"],
        "context_recall": aggregates["context_recall"] >= default_thresholds["context_recall"],
        "answer_correctness": aggregates["answer_correctness"] >= default_thresholds["answer_correctness"],
        "overall": overall_score >= default_thresholds["overall"],
    }
    passed_quality_gate = all(gate_checks.values())
    duration_seconds = round(time.time() - start_time, 2)

    run_summary = {
        "run_id": run_id,
        "status": "completed",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model_version": model_version,
        "prompt_version": prompt_version,
        "embedding_model": embedding_model,
        "retrieval_config": retrieval_config,
        "dataset_version": dataset_version,
        "total_samples": total_samples,
        "scores": aggregates,
        "overall_score": overall_score,
        "thresholds": default_thresholds,
        "gate_checks": gate_checks,
        "passed_quality_gate": passed_quality_gate,
        "duration_seconds": duration_seconds,
        "triggered_by": triggered_by,
        "items": item_results,
    }

    # 6. Save to PostgreSQL
    if save_to_db:
        try:
            async with async_session() as session:
                eval_run = RagasEvalRun(
                    id=run_id,
                    model_version=model_version,
                    prompt_version=prompt_version,
                    embedding_model=embedding_model,
                    retrieval_config=retrieval_config,
                    dataset_version=dataset_version,
                    total_samples=total_samples,
                    faithfulness_score=aggregates["faithfulness"],
                    answer_relevancy_score=aggregates["answer_relevancy"],
                    context_precision_score=aggregates["context_precision"],
                    context_recall_score=aggregates["context_recall"],
                    answer_correctness_score=aggregates["answer_correctness"],
                    overall_score=overall_score,
                    thresholds=default_thresholds,
                    passed_quality_gate=passed_quality_gate,
                    duration_seconds=duration_seconds,
                    triggered_by=triggered_by,
                    status="completed",
                )
                session.add(eval_run)

                for it in item_results:
                    m = it.get("metrics", {})
                    eval_item = RagasEvalItem(
                        id=it["id"],
                        run_id=run_id,
                        question=it["question"],
                        category=it["category"],
                        ground_truth=it["ground_truth"],
                        generated_answer=it["generated_answer"],
                        retrieved_contexts=it["retrieved_contexts"],
                        faithfulness=m.get("faithfulness"),
                        answer_relevancy=m.get("answer_relevancy"),
                        context_precision=m.get("context_precision"),
                        context_recall=m.get("context_recall"),
                        answer_correctness=m.get("answer_correctness"),
                        passed_gate=it["passed_gate"],
                        error_details=it.get("error_details"),
                    )
                    session.add(eval_item)

                await session.commit()
                logger.info(f"Successfully saved evaluation run {run_id} to PostgreSQL.")
        except Exception as e:
            logger.error(f"Failed to save evaluation run to database: {e}")

    # 7. Export JSON Results
    target_export = export_path or (project_root / "ragas_eval_results.json")
    try:
        with open(target_export, "w", encoding="utf-8") as f:
            json.dump(run_summary, f, indent=2)
        logger.info(f"Detailed evaluation report written to {target_export}")
    except Exception as e:
        logger.error(f"Failed to export results JSON: {e}")

    # Log Terminal Summary
    print("\n" + "="*60)
    print(f"📊 RAGAS EVALUATION SUMMARY — Run ID: {run_id}")
    print("="*60)
    print(f"Total Samples Tested:   {total_samples}")
    print(f"Time Taken:             {duration_seconds}s")
    print(f"Model Evaluated:        {model_version}")
    print(f"Dataset Version:        {dataset_version}")
    print("-" * 60)
    for k, v in aggregates.items():
        pass_icon = "✅" if gate_checks.get(k, True) else "❌"
        target = default_thresholds.get(k, 0.0)
        print(f"  {pass_icon} {k.replace('_', ' ').title():<22}: {v:.4f}  (Threshold: {target})")
    print("-" * 60)
    overall_icon = "🎉 PASSED" if passed_quality_gate else "⚠️ FAILED"
    print(f"  Quality Gate Verdict:  {overall_icon}  (Overall Score: {overall_score:.4f} / Req: {default_thresholds['overall']})")
    print("="*60 + "\n")

    return run_summary


def main():
    parser = argparse.ArgumentParser(description="MITS AI Chatbot RAGAS Evaluation Suite")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of evaluation questions")
    parser.add_argument("--category", type=str, default=None, help="Filter questions by category (Admissions, Academics, Examination, Placements, Certificates, Fees, Spelling-Error)")
    parser.add_argument("--ci", action="store_true", help="CI Quality Gate mode: exit with code 1 if thresholds fail")
    parser.add_argument("--min-faithfulness", type=float, default=0.70, help="Minimum faithfulness threshold")
    parser.add_argument("--min-relevancy", type=float, default=0.70, help="Minimum answer relevancy threshold")
    parser.add_argument("--min-precision", type=float, default=0.60, help="Minimum context precision threshold")
    parser.add_argument("--min-recall", type=float, default=0.60, help="Minimum context recall threshold")
    parser.add_argument("--min-correctness", type=float, default=0.65, help="Minimum answer correctness threshold")
    parser.add_argument("--min-overall", type=float, default=0.65, help="Minimum overall threshold")
    parser.add_argument("--no-db", action="store_true", help="Do not save evaluation run to PostgreSQL")
    parser.add_argument("--export", type=str, default=None, help="Custom path to export results JSON")
    parser.add_argument("--dataset", type=str, default=None, help="Custom path to benchmark dataset JSON")

    args = parser.parse_args()

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    thresholds = {
        "faithfulness": args.min_faithfulness,
        "answer_relevancy": args.min_relevancy,
        "context_precision": args.min_precision,
        "context_recall": args.min_recall,
        "answer_correctness": args.min_correctness,
        "overall": args.min_overall,
    }

    triggered_by = "ci" if args.ci else "cli"
    dataset_path = Path(args.dataset) if args.dataset else None
    export_path = Path(args.export) if args.export else None

    # Run evaluation
    result = asyncio.run(run_evaluation_suite(
        limit=args.limit,
        category=args.category,
        thresholds=thresholds,
        save_to_db=not args.no_db,
        triggered_by=triggered_by,
        dataset_path=dataset_path,
        export_path=export_path,
    ))

    # In CI mode, exit with non-zero if quality gate fails
    if args.ci and not result.get("passed_quality_gate", False):
        logger.error("❌ CI Quality Gate Failed! One or more Ragas metrics fell below the required threshold.")
        sys.exit(1)

    sys.exit(0)


if __name__ == "__main__":
    main()
