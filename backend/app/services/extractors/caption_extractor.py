"""Caption / subtitle (.srt, .vtt) extraction.

Turns a caption file into readable transcript text: cue numbers, styling and
markup are removed, repeated lines (common in YouTube auto-captions) are
collapsed, and a [mm:ss] marker is kept roughly every 20 seconds so citations
can point back to a moment in the video.
"""

import html
import re
from pathlib import Path

from .base import ExtractedSegment, ExtractionError, ExtractionResult
from .txt_extractor import CANDIDATE_ENCODINGS

# Matches the start of a cue timing line, e.g. "00:01:02,500 --> ..." (SRT)
# or "01:02.500 --> ..." (WebVTT, hours optional).
_TIMING_RE = re.compile(r"^\s*(?:(\d{1,3}):)?(\d{1,2}):(\d{2})[.,]\d{1,3}\s*-->")
_TAG_RE = re.compile(r"<[^>]+>")
_ASS_TAG_RE = re.compile(r"\{\\[^}]*\}")
_SKIP_BLOCK_PREFIXES = ("WEBVTT", "NOTE", "STYLE", "REGION")

MARKER_INTERVAL_SECONDS = 20


def _decode(raw: bytes) -> tuple[str, str]:
    for enc in CANDIDATE_ENCODINGS:
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if "\x00" in text:
            continue
        return text, enc
    raise ExtractionError("Caption file is unreadable or contains no valid text.")


def _clean_line(line: str) -> str:
    line = _TAG_RE.sub("", line)
    line = _ASS_TAG_RE.sub("", line)
    line = html.unescape(line)
    return re.sub(r"\s+", " ", line).strip()


def _format_marker(total_seconds: int) -> str:
    return f"[{total_seconds // 60:02d}:{total_seconds % 60:02d}]"


def extract_captions(file_path: Path, extension: str = ".srt") -> ExtractionResult:
    """Parse an SRT or WebVTT file into a single transcript segment."""
    raw = file_path.read_bytes()
    if not raw or not raw.strip():
        raise ExtractionError("Caption file is empty.")

    text, used_encoding = _decode(raw)
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")

    paragraphs: list[str] = []
    current: list[str] = []
    last_marker_at = -MARKER_INTERVAL_SECONDS
    last_line = ""
    cue_count = 0

    for block in re.split(r"\n\s*\n", text):
        lines = block.split("\n")
        first = lines[0].strip() if lines else ""
        if first.upper().startswith(_SKIP_BLOCK_PREFIXES):
            continue

        timing_idx = next((i for i, ln in enumerate(lines) if _TIMING_RE.match(ln)), None)
        if timing_idx is None:
            continue

        match = _TIMING_RE.match(lines[timing_idx])
        hours = int(match.group(1) or 0)
        start_seconds = hours * 3600 + int(match.group(2)) * 60 + int(match.group(3))

        cue_lines: list[str] = []
        for raw_line in lines[timing_idx + 1 :]:
            cleaned = _clean_line(raw_line)
            if cleaned and cleaned != last_line:
                cue_lines.append(cleaned)
                last_line = cleaned
        if not cue_lines:
            continue

        cue_count += 1
        cue_text = " ".join(cue_lines)
        if start_seconds - last_marker_at >= MARKER_INTERVAL_SECONDS:
            if current:
                paragraphs.append(" ".join(current))
            current = [f"{_format_marker(start_seconds)} {cue_text}"]
            last_marker_at = start_seconds
        else:
            current.append(cue_text)

    if current:
        paragraphs.append(" ".join(current))

    if not paragraphs:
        raise ExtractionError(
            "No caption text could be found in this file. "
            "Make sure it is a valid .srt or .vtt caption file."
        )

    return ExtractionResult(
        segments=[
            ExtractedSegment(
                text="\n".join(paragraphs),
                page_number=1,
                unit_label="Captions",
            )
        ],
        page_count=1,
        meta_label=f"Captions ({extension.lstrip('.').upper()}), {cue_count} cues",
        extraction_status="completed",
        extraction_note=f"Caption timings removed; decoded as {used_encoding}.",
    )
