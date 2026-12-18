"""Plain text (.txt) extraction service with multi-encoding support."""

from pathlib import Path

from .base import ExtractedSegment, ExtractionError, ExtractionResult

CANDIDATE_ENCODINGS = ("utf-8-sig", "utf-8", "utf-16", "cp1252", "latin-1")


def extract_txt(file_path: Path) -> ExtractionResult:
    """Decode a TXT file safely across common text encodings."""
    raw = file_path.read_bytes()
    if not raw or not raw.strip():
        raise ExtractionError("TXT file is empty.")

    decoded: str | None = None
    used_encoding = "utf-8"

    for enc in CANDIDATE_ENCODINGS:
        try:
            text = raw.decode(enc)
            if "\x00" in text:
                continue
            decoded = text
            used_encoding = enc
            break
        except UnicodeDecodeError:
            continue

    if decoded is None or not decoded.strip():
        raise ExtractionError("TXT file is unreadable or contains no valid text.")

    line_count = len([ln for ln in decoded.splitlines() if ln.strip()])
    return ExtractionResult(
        segments=[
            ExtractedSegment(
                text=decoded.strip(),
                page_number=1,
                unit_label="Text",
            )
        ],
        page_count=1,
        meta_label=f"TXT, {line_count} lines",
        extraction_status="completed",
        extraction_note=f"Decoded as {used_encoding}.",
    )
