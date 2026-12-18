"""Image validation and configurable OCR text extraction service."""

from pathlib import Path
from PIL import Image, UnidentifiedImageError

from ...config import Settings
from .base import ExtractedSegment, ExtractionError, ExtractionResult


def ocr_pil_image(image: Image.Image, settings: Settings) -> tuple[str, str | None]:
    """
    Run OCR on a PIL image if OCR is enabled and pytesseract + Tesseract are available.
    Returns (extracted_text, note_or_none). Never crashes when OCR dependencies are absent.
    """
    if not settings.ocr_enabled:
        return "", "OCR is disabled via OCR_ENABLED=false."

    try:
        import pytesseract  # type: ignore[import-not-found]
    except ImportError:
        return "", "OCR skipped: pytesseract package is not installed."

    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

    try:
        text = pytesseract.image_to_string(image) or ""
        cleaned = text.strip()
        if not cleaned:
            return "", "OCR completed but detected no readable text."
        return cleaned, None
    except Exception as exc:
        err_name = type(exc).__name__
        if "TesseractNotFoundError" in err_name:
            return "", "OCR skipped: Tesseract binary is not installed on this system."
        return "", f"OCR unavailable ({err_name})."


def extract_image(file_path: Path, settings: Settings) -> ExtractionResult:
    """Validate an image file and extract text via OCR while preserving the image source."""
    try:
        with Image.open(file_path) as img:
            img.verify()
        with Image.open(file_path) as img:
            width, height = img.size
            fmt = img.format or file_path.suffix.lstrip(".").upper()
            rgb_img = img.convert("RGB")
            ocr_text, note = ocr_pil_image(rgb_img, settings)
    except (UnidentifiedImageError, OSError) as exc:
        raise ExtractionError(f"Corrupted or unreadable image file: {exc}") from exc

    segments: list[ExtractedSegment] = []
    status = "completed"
    if ocr_text:
        segments.append(
            ExtractedSegment(
                text=ocr_text,
                page_number=1,
                unit_label="Image 1 (OCR)",
                is_ocr=True,
            )
        )
    else:
        status = "partial"
        note = note or "Image saved as source without OCR text."

    return ExtractionResult(
        segments=segments,
        page_count=1,
        meta_label=f"{fmt}, {width}x{height}",
        extraction_status=status,
        extraction_note=note,
    )
