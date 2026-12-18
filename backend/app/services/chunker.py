"""Text cleaning and sentence/section-aware chunking with question & marks metadata."""

from dataclasses import dataclass
import re

from .extractors.base import ExtractedSegment

QUESTION_RE = re.compile(
    r"(?:^|\n|\s)(?:Q\.?\s*(\d+[a-zA-Z]?)|Question\s+(\d+[a-zA-Z]?))\b[.:)]?",
    re.IGNORECASE,
)
MARKS_RE = re.compile(
    r"[\(\[]?\s*(\d{1,3})\s*(?:marks?|pts|points)\s*[\)\]]?",
    re.IGNORECASE,
)


@dataclass
class ChunkItem:
    chunk_code: str
    page_number: int | None
    question_number: str | None
    marks: int | None
    chunk_order: int
    content: str


_BOILERPLATE_LINE_RE = re.compile(
    r"^(?:"
    r"copyright\s*(?:©|\(c\))?.*|"
    r"all rights reserved\.?|"
    r"isbn[-\s:]*[0-9xX-]+.*|"
    r"(?:about the author|author bio)\s*:.*|"
    r"(?:follow|subscribe|like and share)\s+(?:us|me|for more).*|"
    r"printed in .+"
    r")$",
    re.IGNORECASE,
)


def clean_text(raw: str) -> str:
    """Normalize whitespace, line breaks, and strip control/boilerplate lines."""
    if not raw:
        return ""
    text = raw.replace("(cid:10)", "\n").replace("(cid:13)", "\n")
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    # Collapse spaces/tabs per line while keeping paragraph breaks
    lines = []
    for ln in text.split("\n"):
        norm = re.sub(r"[ \t]+", " ", ln).strip()
        if norm and _BOILERPLATE_LINE_RE.match(norm):
            continue
        lines.append(norm)
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _detect_question_and_marks(text: str) -> tuple[str | None, int | None]:
    q_match = QUESTION_RE.search(text)
    question_number = None
    if q_match:
        q_num = q_match.group(1) or q_match.group(2)
        if q_num:
            question_number = f"Q{q_num}"

    m_match = MARKS_RE.search(text)
    marks = int(m_match.group(1)) if m_match else None
    return question_number, marks


def _split_into_units(text: str, max_len: int) -> list[str]:
    """Split text along paragraph and sentence boundaries before hard fallback."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    units: list[str] = []

    for para in paragraphs:
        if len(para) <= max_len:
            units.append(para)
            continue

        # Split long paragraphs on sentence boundaries
        sentences = re.split(r"(?<=[.!?])\s+|\n", para)
        for sent in sentences:
            sent = sent.strip()
            if not sent:
                continue
            if len(sent) <= max_len:
                units.append(sent)
            else:
                # Word-boundary fallback for giant single lines
                words = sent.split(" ")
                buf = ""
                for w in words:
                    candidate = f"{buf} {w}".strip() if buf else w
                    if len(candidate) <= max_len:
                        buf = candidate
                    else:
                        if buf:
                            units.append(buf)
                        buf = w
                if buf:
                    units.append(buf)
    return units


def _build_doc_prefix(kind: str, title: str, paper_year: int | None) -> str:
    if kind == "syllabus":
        return "SYL"
    if kind == "paper" and paper_year:
        return f"P{paper_year}"
    if kind == "web":
        return "WEB"
    slug = re.sub(r"[^A-Za-z0-9]+", "", title.upper())[:6]
    return slug or "DOC"


def chunk_segments(
    *,
    segments: list[ExtractedSegment],
    kind: str,
    title: str,
    paper_year: int | None,
    chunk_size: int = 900,
    chunk_overlap: int = 150,
) -> list[ChunkItem]:
    """Clean extracted segments and split them into overlapping, metadata-rich chunks."""
    chunk_size = max(100, chunk_size)
    chunk_overlap = max(0, min(chunk_overlap, chunk_size // 2))
    prefix = _build_doc_prefix(kind, title, paper_year)

    chunks: list[ChunkItem] = []
    global_order = 0

    for seg in segments:
        cleaned = clean_text(seg.text)
        if not cleaned:
            continue

        page_num = seg.page_number or 1
        units = _split_into_units(cleaned, chunk_size)
        page_chunk_idx = 0
        current = ""

        for unit in units:
            separator = "\n" if current else ""
            if len(current) + len(separator) + len(unit) <= chunk_size:
                current = f"{current}{separator}{unit}"
                continue

            if current:
                page_chunk_idx += 1
                global_order += 1
                q_num, marks = _detect_question_and_marks(current)
                chunks.append(
                    ChunkItem(
                        chunk_code=f"{prefix}-p{page_num}-c{page_chunk_idx}",
                        page_number=page_num,
                        question_number=q_num,
                        marks=marks,
                        chunk_order=global_order,
                        content=current,
                    )
                )

                # Carry tail overlap on sentence/word boundary
                if chunk_overlap > 0:
                    tail = current[-chunk_overlap:].lstrip()
                    space_idx = tail.find(" ")
                    if space_idx > 0 and len(tail) - space_idx > 20:
                        tail = tail[space_idx + 1 :]
                    current = f"{tail}\n{unit}".strip() if tail else unit
                else:
                    current = unit
            else:
                current = unit

        if current:
            page_chunk_idx += 1
            global_order += 1
            q_num, marks = _detect_question_and_marks(current)
            chunks.append(
                ChunkItem(
                    chunk_code=f"{prefix}-p{page_num}-c{page_chunk_idx}",
                    page_number=page_num,
                    question_number=q_num,
                    marks=marks,
                    chunk_order=global_order,
                    content=current,
                )
            )

    return chunks
