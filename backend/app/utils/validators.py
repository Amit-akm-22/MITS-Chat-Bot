"""
Input validation utilities.
"""

from pathlib import Path
from app.config import get_settings

settings = get_settings()


def validate_file_extension(filename: str) -> bool:
    ext = Path(filename).suffix.lower()
    return ext in settings.ALLOWED_EXTENSIONS


def validate_file_size(size_bytes: int) -> bool:
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    return size_bytes <= max_bytes


def sanitize_filename(filename: str) -> str:
    import re
    name = re.sub(r'[^\w\s\-.]', '', filename)
    name = re.sub(r'\s+', '_', name)
    return name[:200]
