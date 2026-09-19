"""
PDF Service — PyMuPDF + OCR fallback for PDF extraction.

Replaces pdfplumber with PyMuPDF (fitz) for:
- Much faster text extraction
- Better table handling
- Cleaner output
- OCR fallback for scanned PDFs via pytesseract
"""

import logging
from pathlib import Path
from typing import Optional

import fitz  # PyMuPDF

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def extract_text_from_pdf(file_path: str) -> str:
    """
    Extract text from a PDF using PyMuPDF.
    Falls back to OCR for scanned pages.

    Args:
        file_path: Path to the PDF file

    Returns:
        Extracted text string
    """
    text_parts = []

    try:
        doc = fitz.open(file_path)

        for page_num, page in enumerate(doc):
            # Try direct text extraction first
            page_text = page.get_text("text")

            if page_text and len(page_text.strip()) > 30:
                text_parts.append(page_text.strip())
            else:
                # Scanned page — try OCR fallback
                ocr_text = _ocr_page(page, file_path, page_num)
                if ocr_text:
                    text_parts.append(ocr_text)

        doc.close()

    except Exception as e:
        logger.error(f"PDF extraction failed for {file_path}: {e}")

    return "\n\n".join(text_parts)


def _ocr_page(page, file_path: str, page_num: int) -> Optional[str]:
    """OCR a single PDF page using pytesseract."""
    try:
        import pytesseract
        from PIL import Image
        import io

        # Render page to image
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))  # 2x zoom for OCR quality
        img = Image.open(io.BytesIO(pix.tobytes("png")))

        # OCR
        text = pytesseract.image_to_string(img)
        if text and len(text.strip()) > 20:
            return text.strip()

    except ImportError:
        logger.warning("pytesseract not available for OCR fallback")
    except Exception as e:
        logger.warning(f"OCR failed on {file_path} page {page_num}: {e}")

    return None


def extract_text_from_docx(file_path: str) -> str:
    """Extract text from a DOCX file."""
    try:
        from docx import Document as DocxDocument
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
    """Extract text from HTML using Trafilatura."""
    try:
        import trafilatura
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            html = f.read()
        text = trafilatura.extract(html, include_tables=True)
        return text or ""
    except Exception as e:
        logger.error(f"HTML extraction error for {file_path}: {e}")
        return ""


# File type → extractor mapping
EXTRACTORS = {
    ".pdf": extract_text_from_pdf,
    ".docx": extract_text_from_docx,
    ".txt": extract_text_from_txt,
    ".md": extract_text_from_txt,
    ".html": extract_text_from_html,
}


def extract_text(file_path: str) -> str:
    """Auto-detect file type and extract text."""
    ext = Path(file_path).suffix.lower()
    extractor = EXTRACTORS.get(ext)
    if not extractor:
        logger.warning(f"Unsupported file type: {ext}")
        return ""
    return extractor(file_path)
