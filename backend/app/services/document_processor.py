"""
Document processor — ingests PDFs, DOCX, TXT, HTML files.
Extracts text, splits into chunks, generates embeddings, and indexes in FAISS.
"""

import os
import logging
from pathlib import Path
from typing import Dict, List, Optional
import pdfplumber
from docx import Document as DocxDocument
from bs4 import BeautifulSoup
from PIL import Image
import pytesseract

from app.config import get_settings
from app.services.embeddings import generate_embeddings
from app.services.vector_store import get_vector_store
from app.utils.text_splitter import split_text_into_chunks

logger = logging.getLogger(__name__)
settings = get_settings()


def extract_text_from_pdf(file_path: str) -> str:
    """Extract all text from a PDF using pdfplumber, falling back to OCR if scanned."""
    text_parts = []
    try:
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                # If text is very short, it might be a scanned PDF
                if page_text and len(page_text.strip()) > 50:
                    text_parts.append(page_text)
                else:
                    try:
                        # Fallback: convert page to image and OCR
                        pil_image = page.to_image(resolution=200).original
                        ocr_text = pytesseract.image_to_string(pil_image)
                        if ocr_text:
                            text_parts.append(ocr_text)
                    except Exception as ocr_e:
                        logger.warning(f"OCR fallback failed on {file_path} page: {ocr_e}")
    except Exception as e:
        logger.error(f"PDF extraction error for {file_path}: {e}")
    return "\n\n".join(text_parts)


def extract_text_from_docx(file_path: str) -> str:
    """Extract all text from a DOCX file."""
    try:
        doc = DocxDocument(file_path)
        return "\n\n".join(para.text for para in doc.paragraphs if para.text.strip())
    except Exception as e:
        logger.error(f"DOCX extraction error for {file_path}: {e}")
        return ""


def extract_text_from_txt(file_path: str) -> str:
    """Read plain text / markdown files."""
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    except Exception as e:
        logger.error(f"TXT read error for {file_path}: {e}")
        return ""


def extract_text_from_html(file_path: str) -> str:
    """Extract text from HTML using BeautifulSoup."""
    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            soup = BeautifulSoup(f.read(), "html.parser")
            # Remove script and style tags
            for tag in soup(["script", "style", "nav", "footer", "header"]):
                tag.decompose()
            return soup.get_text(separator="\n", strip=True)
    except Exception as e:
        logger.error(f"HTML extraction error for {file_path}: {e}")
        return ""


def extract_text_from_image(file_path: str) -> str:
    """Extract text from an image file using Tesseract OCR."""
    try:
        image = Image.open(file_path)
        text = pytesseract.image_to_string(image)
        return text.strip()
    except Exception as e:
        logger.error(f"Image OCR error for {file_path}: {e}")
        return ""


EXTRACTORS = {
    ".pdf": extract_text_from_pdf,
    ".docx": extract_text_from_docx,
    ".txt": extract_text_from_txt,
    ".md": extract_text_from_txt,
    ".html": extract_text_from_html,
    ".png": extract_text_from_image,
    ".jpg": extract_text_from_image,
    ".jpeg": extract_text_from_image,
}


async def process_document(
    file_path: str,
    document_id: str,
    filename: str,
    category: Optional[str] = None,
    source_url: Optional[str] = None,
) -> int:
    """
    Full ingestion pipeline:
    1. Extract text from file
    2. Split into chunks
    3. Generate embeddings
    4. Store in FAISS with metadata
    
    Returns the number of chunks indexed.
    """
    ext = Path(file_path).suffix.lower()
    extractor = EXTRACTORS.get(ext)

    if not extractor:
        raise ValueError(f"Unsupported file type: {ext}")

    # ── Step 1: Extract text ─────────────────────────────
    logger.info(f"Extracting text from {filename} ({ext})")
    raw_text = extractor(file_path)

    if not raw_text or len(raw_text.strip()) < 20:
        logger.warning(f"Insufficient text extracted from {filename}")
        return 0

    # ── Step 2: Split into chunks ────────────────────────
    chunks = split_text_into_chunks(
        raw_text,
        chunk_size=settings.CHUNK_SIZE,
        overlap=settings.CHUNK_OVERLAP,
    )
    logger.info(f"Split {filename} into {len(chunks)} chunks")

    if not chunks:
        return 0

    # ── Step 3: Generate embeddings ──────────────────────
    embeddings = generate_embeddings(chunks)
    logger.info(f"Generated {len(embeddings)} embeddings for {filename}")

    # ── Step 4: Build metadata and store ─────────────────
    metadatas = [
        {
            "text": chunk,
            "document_id": document_id,
            "filename": filename,
            "chunk_index": i,
            "source_url": source_url or "",
            "category": category or "general",
        }
        for i, chunk in enumerate(chunks)
    ]

    vector_store = get_vector_store()
    vector_store.add_documents(embeddings, metadatas)

    logger.info(f"Indexed {len(chunks)} chunks from {filename}")
    return len(chunks)


async def reindex_all_documents(document_records: List[Dict]) -> int:
    """
    Clear the FAISS index and re-process all documents.
    Used when the chunking strategy or embeddings model changes.
    """
    vector_store = get_vector_store()
    vector_store.clear()

    total_chunks = 0
    for doc in document_records:
        try:
            file_path = os.path.join(settings.UPLOAD_DIR, doc["filename"])
            if os.path.exists(file_path):
                count = await process_document(
                    file_path=file_path,
                    document_id=doc["id"],
                    filename=doc["filename"],
                    category=doc.get("category"),
                    source_url=doc.get("source_url"),
                )
                total_chunks += count
        except Exception as e:
            logger.error(f"Reindex error for {doc['filename']}: {e}")

    logger.info(f"Reindex complete. Total chunks: {total_chunks}")
    return total_chunks
