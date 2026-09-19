#!/usr/bin/env python3
"""
Ragas Evaluation Suite for the MITS AI Chatbot.
Evaluates the LangGraph RAG pipeline on standard metrics:
- Faithfulness (Hallucination detection)
- Answer Relevance (Does it answer the question?)
- Context Precision (Did we retrieve the right chunks?)
"""

import os
import sys
import asyncio
import json
import logging
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from app.models.database import async_session
from app.services.rag_pipeline import process_chat
from app.config import get_settings

try:
    from ragas import evaluate
    from ragas.metrics import faithfulness, answer_relevancy, context_precision
    from datasets import Dataset
except ImportError:
    print("Please install ragas and datasets: pip install ragas datasets")
    sys.exit(1)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Ground truth test dataset
EVALUATION_DATA = [
    {
        "question": "What is the highest placement package in CSE branch?",
        "ground_truth": "The highest placement package for CSE branch in 2024 was 24 LPA offered by Amazon.",
    },
    {
        "question": "How do I apply for the NOC certificate?",
        "ground_truth": "You can apply for the NOC certificate through the MITS One Desk portal under the student section.",
    },
    {
        "question": "What are the core subjects in the first year for IT?",
        "ground_truth": "Core subjects include Engineering Mathematics, Physics, Basic Civil Engineering, and Engineering Graphics.",
    }
]

async def generate_evaluation_dataset():
    """Run the pipeline to generate answers and contexts for the evaluation."""
    logger.info("Generating answers for evaluation dataset...")
    
    data = {
        "question": [],
        "answer": [],
        "contexts": [],
        "ground_truth": []
    }

    async with async_session() as db:
        for item in EVALUATION_DATA:
            question = item["question"]
            logger.info(f"Evaluating: {question}")
            
            # Run our pipeline
            response = await process_chat(question, db=db, debug=True)
            
            data["question"].append(question)
            data["answer"].append(response.answer)
            # Extracted retrieved chunks from debug info if available
            contexts = response.prompt_debug.get("retrieved_chunks", []) if response.prompt_debug else []
            data["contexts"].append(contexts)
            data["ground_truth"].append(item["ground_truth"])

    return Dataset.from_dict(data)

async def run_evaluation():
    """Run Ragas evaluation on the generated dataset."""
    dataset = await generate_evaluation_dataset()
    
    logger.info("Running Ragas metrics (Faithfulness, Answer Relevancy, Context Precision)...")
    # This requires an OpenAI API key by default for the judge LLM, 
    # but can be configured to use local Ollama models in advanced Ragas setups.
    
    if not os.environ.get("OPENAI_API_KEY"):
        logger.warning("OPENAI_API_KEY is not set. Ragas uses OpenAI by default to judge the answers.")
        logger.warning("You may need to configure Ragas to use your local Ollama models if you want fully local evaluation.")
    
    try:
        result = evaluate(
            dataset=dataset,
            metrics=[
                faithfulness,
                answer_relevancy,
                context_precision,
            ],
        )
        
        logger.info("\n=== Evaluation Results ===")
        print(result)
        
        # Save to file
        output_path = Path("ragas_eval_results.json")
        with open(output_path, "w") as f:
            json.dump(result, f, indent=2)
        logger.info(f"Saved detailed results to {output_path}")
        
    except Exception as e:
        logger.error(f"Evaluation failed: {e}")

if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run_evaluation())
