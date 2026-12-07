# RAGAS Evaluation & Quality Gate Architecture Guide — MITS AI Platform

## 1. Executive Summary

This document describes the upgraded **RAGAS (Retrieval-Augmented Generation Assessment)** evaluation system for the MITS Gwalior AI Assistant.

The system evaluates the platform's retrieval and synthesis pipeline across 5 key dimensions:
1. **Faithfulness** (Hallucination detection)
2. **Answer Relevancy** (Question directness and conciseness)
3. **Context Precision** (Ranked accuracy of pgvector / hybrid retrieval)
4. **Context Recall** (Coverage of verified institutional reference facts)
5. **Answer Correctness** (Semantic and factual agreement with ground truth)

---

## 2. Architecture & Design Principles

```
┌────────────────────────────────────────────────────────┐
│             Offline Evaluation Workflow                │
└────────────────────────────────────────────────────────┘
          │
          ▼
 [Benchmark Dataset]  ──► (Admissions, Academics, Exam, Placements, Certificates, Fees, Spelling)
          │
          ▼
 [Production Pipeline] ──► process_chat(question, db, debug=True)
          │
          ├──► Synthesized LLM Answer
          └──► Exact Retrieved Chunks (pgvector + BM25 + KG)
          │
          ▼
 [RAGAS Scoring Engine] ──► (Faithfulness, Relevancy, Precision, Recall, Correctness)
          │
          ├──► Check Configurable Quality Gates & Regression Thresholds
          ├──► Persist Run & Item Records to PostgreSQL (ragas_eval_runs / items)
          ├──► Export JSON Report (ragas_eval_results.json)
          └──► Return Exit Code (0 = Pass, 1 = Fail for CI/CD Gates)
```

### Zero-Latency Constraint
* **Strictly Offline / Background Execution**: Evaluations are executed via CLI, CI pipelines, or asynchronous admin triggers (`BackgroundTasks`).
* Under no circumstances is RAGAS evaluated synchronously during student chat requests. Production response times (~300–800ms) remain completely unaffected.

---

## 3. Verified Benchmark Dataset (`data/ragas_benchmark_dataset.json`)

The benchmark dataset covers **7 authoritative domains** extracted from verified MITS golden knowledge:

| Domain | Description & Key Topics |
| :--- | :--- |
| **Admissions** | B.Tech admission through JEE Main & MP DTE, Ph.D. under QIP & AICTE ADF. |
| **Academics** | NAAC A++ accreditation, Autonomous Deemed University status (March 2024), NPTEL chapter, Drone School. |
| **Examination** | Autonomous examination cell, 10-point SGPA/CGPA grading, 75% attendance rule, revaluation scrutiny. |
| **Placements** | 2021–2025 placement statistics (650+ to 900+ offers), Amazon, Google, TCS, T&P contact portal. |
| **Certificates** | Online application for NOC (No Objection Certificate) and No-Dues clearance across departments. |
| **Fees** | Online semester fee payment methods, late policies, MPTAASC Post-Matric & Gaon Ki Beti scholarships. |
| **Spelling-Error** | Real-world student colloquial queries and typos testing NLP preprocessor & fuzzy retrieval. |

---

## 4. PostgreSQL Database Schema

### `ragas_eval_runs` Table
Persists aggregate evaluation run metadata and provenance:
* `id` (UUID string primary key)
* `model_version`, `prompt_version`, `embedding_model`
* `retrieval_config` (JSON: top_k, rerank_top_k, rrf_k, graph_enabled)
* `dataset_version`, `total_samples`
* Metric aggregates: `faithfulness_score`, `answer_relevancy_score`, `context_precision_score`, `context_recall_score`, `answer_correctness_score`, `overall_score`
* `thresholds` (JSON configured gates)
* `passed_quality_gate` (Boolean flag)
* `duration_seconds`, `triggered_by` (`cli`, `ci`, `admin_dashboard`)
* `created_at`

### `ragas_eval_items` Table
Stores granular audit records for each test question:
* `id` (UUID string primary key)
* `run_id` (Foreign Key -> `ragas_eval_runs.id`)
* `question`, `category`, `ground_truth`, `generated_answer`
* `retrieved_contexts` (JSON array of exact retrieved chunks)
* Metric scores (`faithfulness`, `answer_relevancy`, `context_precision`, `context_recall`, `answer_correctness`)
* `passed_gate` (Boolean)
* `created_at`

---

## 5. How to Run Evaluations

### A. Run Locally via Command Line

```bash
# In backend directory:
cd backend

# Full evaluation run (all 17 verified benchmark questions)
python scripts/evaluate.py

# Fast smoke-test (first 5 questions)
python scripts/evaluate.py --limit 5

# Domain-specific evaluation (e.g., Placements or Certificates only)
python scripts/evaluate.py --category Placements

# Custom regression thresholds
python scripts/evaluate.py --min-faithfulness 0.80 --min-correctness 0.75
```

### B. Run in CI/CD Pipeline (Quality Gate Mode)

```bash
# Uses --ci flag. Exits with code 1 if any metric is below threshold:
python scripts/evaluate.py --ci --limit 10
```

### C. Trigger from Admin Dashboard
1. Log in to the Admin Dashboard at `http://localhost:3000/admin`.
2. Navigate to **AI Management → RAGAS Analytics**.
3. Click **"Run Evaluation Suite"** to launch an asynchronous background evaluation.
4. View aggregate metric cards, historical score trends, and inspect failed questions.
5. Export detailed audit reports as JSON or CSV.

---

## 6. Admin RBAC & Security Protection
* All Ragas Admin endpoints (`/api/admin/ragas/*`) require JWT bearer authorization via `get_current_admin`.
* Only authenticated administrators have access to benchmark scores, system prompts, and configuration parameters.
