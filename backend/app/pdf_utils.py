"""Strict PDF validation and text extraction."""

from __future__ import annotations

import io
import re

from pypdf import PdfReader

from .config import settings


class PdfValidationError(ValueError):
    """Upload rejected because of extension, size, signature or empty text."""


def extract_text(filename: str, data: bytes) -> str:
    if not filename.lower().endswith(".pdf"):
        raise PdfValidationError("Only .pdf files are accepted.")
    if not data:
        raise PdfValidationError("The uploaded file is empty.")
    if len(data) > settings.max_pdf_bytes:
        limit_mb = settings.max_pdf_bytes // (1024 * 1024)
        raise PdfValidationError(f"PDF must be {limit_mb} MB or smaller.")
    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise PdfValidationError("File is not a valid PDF (missing %PDF signature).")

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            reader.decrypt("")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except PdfValidationError:
        raise
    except Exception as exc:  # pypdf raises a wide range of parser errors
        raise PdfValidationError("The PDF could not be read. Try exporting it as text-based PDF.") from exc

    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise PdfValidationError(
            "No text could be extracted from this PDF. It may be scanned or image-only; "
            "paste the report text instead."
        )
    if len(text) > settings.max_report_chars:
        raise PdfValidationError(
            f"Extracted text exceeds {settings.max_report_chars:,} characters."
        )
    return text
