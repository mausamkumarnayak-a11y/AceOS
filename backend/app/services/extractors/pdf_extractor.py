"""PDF extraction service with multi-page metadata, year detection, and OCR fallback."""

import re
from pathlib import Path
import pdfplumber

from ...config import Settings
from .base import ExtractedSegment, ExtractionError, ExtractionResult
from .image_extractor import ocr_pil_image


def _detect_paper_year(filename: str, sample_text: str) -> int | None:
    match = re.search(r"(?:^|[^0-9])(20[0-3][0-9])(?:[^0-9]|$)", f"{filename} {sample_text[:1500]}")
    if match:
        return int(match.group(1))
    return None


def extract_pdf(file_path: Path, original_name: str, settings: Settings) -> ExtractionResult:
    """Extract text per page from a PDF; detect encrypted, empty, or scanned PDFs."""
    try:
        pdf = pdfplumber.open(str(file_path))
    except Exception as exc:
        msg = str(exc).lower()
        if "password" in msg or "encrypt" in msg:
            raise ExtractionError("Encrypted or password-protected PDFs are not supported.") from exc
        raise ExtractionError("Corrupted or unreadable PDF file.") from exc

    segments: list[ExtractedSegment] = []
    ocr_pages = 0
    ocr_notes: list[str] = []

    try:
        total_pages = len(pdf.pages)
        if total_pages == 0:
            raise ExtractionError("PDF contains zero pages.")
        if total_pages > settings.max_pdf_pages:
            raise ExtractionError(
                f"PDF has {total_pages} pages, exceeding limit of {settings.max_pdf_pages} pages."
            )

        for idx, page in enumerate(pdf.pages, start=1):
            text = (page.extract_text() or "").strip()
            is_ocr = False
            if not text and settings.ocr_enabled:
                try:
                    page_img = page.to_image(resolution=150).original
                    ocr_text, note = ocr_pil_image(page_img, settings)
                    if ocr_text:
                        text = ocr_text
                        is_ocr = True
                        ocr_pages += 1
                    elif note and note not in ocr_notes:
                        ocr_notes.append(note)
                except Exception:
                    pass

            if text:
                segments.append(
                    ExtractedSegment(
                        text=text,
                        page_number=idx,
                        unit_label=f"Page {idx}",
                        is_ocr=is_ocr,
                    )
                )
    finally:
        pdf.close()

    if not segments:
        reason = ocr_notes[0] if ocr_notes else "No extractable text found (likely a scanned PDF without OCR)."
        raise ExtractionError(f"PDF appears empty or scanned: {reason}")

    combined_sample = "\n".join(seg.text for seg in segments[:2])
    paper_year = _detect_paper_year(original_name, combined_sample)

    note = None
    if ocr_pages > 0:
        note = f"OCR applied to {ocr_pages} scanned page(s)."
    elif ocr_notes:
        note = ocr_notes[0]

    return ExtractionResult(
        segments=segments,
        page_count=total_pages,
        meta_label=f"PDF, {total_pages} page{'s' if total_pages != 1 else ''}",
        paper_year=paper_year,
        extraction_status="completed",
        extraction_note=note,
    )
