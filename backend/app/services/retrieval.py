"""Modular document retrieval and source citation verification service."""

from dataclasses import dataclass
import re
from typing import Protocol
from sqlalchemy.orm import Session

from ..models import Document, DocumentChunk

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how",
    "in", "into", "is", "it", "of", "on", "or", "that", "the", "this", "to",
    "was", "what", "when", "where", "which", "who", "why", "will", "with",
}


def tokenize_keywords(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [t for t in tokens if len(t) > 1 and t not in STOPWORDS]


# Score given to chunks that share NO keyword with the query but are returned anyway
# when allow_broad=True. Callers that need genuine matches must drop these.
BROAD_FALLBACK_SCORE = 0.1


def keyword_variants(keyword: str) -> list[str]:
    """The keyword plus simple singular forms, so 'oceans' also finds 'ocean'."""
    variants = [keyword]
    if len(keyword) > 4 and keyword.endswith("ies"):
        variants.append(keyword[:-3] + "y")
    elif len(keyword) > 4 and keyword.endswith("es"):
        variants.append(keyword[:-2])
        variants.append(keyword[:-1])
    elif len(keyword) > 3 and keyword.endswith("s") and not keyword.endswith("ss"):
        variants.append(keyword[:-1])
    return variants


def keyword_coverage(query: str, *texts: str | None) -> float:
    """Fraction (0..1) of the query's keywords that appear in the given texts."""
    keywords = tokenize_keywords(query)
    if not keywords:
        return 1.0
    haystack = " ".join(t.lower() for t in texts if t)
    matched = sum(
        1 for kw in keywords if any(variant in haystack for variant in keyword_variants(kw))
    )
    return matched / len(keywords)


@dataclass
class RetrievalFilters:
    session_id: str
    document_ids: list[str] | None = None
    kinds: list[str] | None = None
    page_number: int | None = None
    paper_year: int | None = None


@dataclass
class RetrievedEvidence:
    document_id: str
    chunk_id: str
    chunk_code: str
    source_title: str
    source_kind: str
    page_number: int | None
    question_number: str | None
    marks: int | None
    paper_year: int | None
    url: str | None
    accessed_at: str | None
    snippet: str
    score: float


class BaseRetriever(Protocol):
    """Modular interface supporting keyword retrieval and future vector/semantic retrievers."""

    def retrieve(
        self,
        db: Session,
        query: str,
        filters: RetrievalFilters,
        top_k: int = 8,
        allow_broad: bool = False,
    ) -> list[RetrievedEvidence]: ...


class KeywordRetriever:
    """Keyword-based relevance ranker over stored DocumentChunk rows with metadata filters."""

    def retrieve(
        self,
        db: Session,
        query: str,
        filters: RetrievalFilters,
        top_k: int = 8,
        allow_broad: bool = False,
    ) -> list[RetrievedEvidence]:
        q = (
            db.query(DocumentChunk, Document)
            .join(Document, DocumentChunk.document_id == Document.id)
            .filter(Document.session_id == filters.session_id)
        )

        if filters.document_ids:
            q = q.filter(Document.id.in_(filters.document_ids))
        if filters.kinds:
            q = q.filter(Document.kind.in_(filters.kinds))
        if filters.page_number is not None:
            q = q.filter(DocumentChunk.page_number == filters.page_number)
        if filters.paper_year is not None:
            q = q.filter(Document.paper_year == filters.paper_year)

        rows = q.order_by(Document.created_at.asc(), DocumentChunk.chunk_order.asc()).all()
        if not rows:
            return []

        keywords = tokenize_keywords(query)
        phrase = (query or "").strip().lower()

        scored: list[tuple[float, DocumentChunk, Document]] = []
        for chunk, doc in rows:
            content_lower = chunk.content.lower()
            title_lower = doc.title.lower()

            if not keywords:
                if allow_broad:
                    scored.append((1.0, chunk, doc))
                continue

            matched_terms = 0
            term_freq = 0.0
            for kw in keywords:
                variants = keyword_variants(kw)
                occurrences = max(content_lower.count(v) for v in variants)
                title_hits = max(title_lower.count(v) for v in variants)
                if occurrences > 0 or title_hits > 0:
                    matched_terms += 1
                    term_freq += min(occurrences, 5) * 1.0 + min(title_hits, 2) * 1.5

            if matched_terms == 0:
                if allow_broad:
                    scored.append((BROAD_FALLBACK_SCORE, chunk, doc))
                continue

            coverage_ratio = matched_terms / len(keywords)
            score = term_freq + coverage_ratio * 3.0
            if len(phrase) >= 4 and phrase in content_lower:
                score += 4.0
            if chunk.question_number:
                score += 0.5
            if chunk.marks:
                score += 0.25

            scored.append((round(score, 4), chunk, doc))

        scored.sort(key=lambda item: (-item[0], item[1].chunk_order))

        results: list[RetrievedEvidence] = []
        for score, chunk, doc in scored[:top_k]:
            accessed_str = (
                doc.accessed_at.strftime("%b %d, %Y") if doc.accessed_at else None
            )
            results.append(
                RetrievedEvidence(
                    document_id=doc.id,
                    chunk_id=chunk.id,
                    chunk_code=chunk.chunk_code,
                    source_title=doc.title,
                    source_kind=doc.kind,
                    page_number=chunk.page_number,
                    question_number=chunk.question_number,
                    marks=chunk.marks,
                    paper_year=doc.paper_year,
                    url=doc.url,
                    accessed_at=accessed_str,
                    snippet=chunk.content,
                    score=score,
                )
            )
        return results


def verify_citation_against_db(
    db: Session,
    session_id: str,
    chunk_id: str | None,
    proposed_snippet: str | None = None,
) -> RetrievedEvidence | None:
    """
    Verify that a cited chunk exists in the session and return verbatim stored evidence.
    Returns None if the chunk does not exist or belongs to a different session.
    """
    if not chunk_id:
        return None

    row = (
        db.query(DocumentChunk, Document)
        .join(Document, DocumentChunk.document_id == Document.id)
        .filter(
            DocumentChunk.id == chunk_id,
            Document.session_id == session_id,
        )
        .first()
    )
    if not row:
        return None

    chunk, doc = row
    stored_text = chunk.content

    # If a proposed snippet was provided, verify grounding; otherwise use verbatim stored text
    verified_snippet = stored_text
    if proposed_snippet:
        norm_prop = re.sub(r"\s+", " ", proposed_snippet).strip().lower()
        norm_stored = re.sub(r"\s+", " ", stored_text).strip().lower()
        if norm_prop and norm_prop in norm_stored:
            verified_snippet = proposed_snippet.strip()
        else:
            # Check lexical overlap; if completely unrelated, reject citation
            prop_tokens = set(tokenize_keywords(norm_prop))
            stored_tokens = set(tokenize_keywords(norm_stored))
            if prop_tokens and len(prop_tokens & stored_tokens) / len(prop_tokens) < 0.35:
                return None
            verified_snippet = stored_text[:400]

    accessed_str = doc.accessed_at.strftime("%b %d, %Y") if doc.accessed_at else None
    return RetrievedEvidence(
        document_id=doc.id,
        chunk_id=chunk.id,
        chunk_code=chunk.chunk_code,
        source_title=doc.title,
        source_kind=doc.kind,
        page_number=chunk.page_number,
        question_number=chunk.question_number,
        marks=chunk.marks,
        paper_year=doc.paper_year,
        url=doc.url,
        accessed_at=accessed_str,
        snippet=verified_snippet,
        score=1.0,
    )


def verify_citations_batch(
    db: Session,
    session_id: str,
    chunk_ids: list[str],
) -> dict[str, RetrievedEvidence]:
    """Verify multiple cited chunks in a single SQL IN query."""
    unique_ids = [cid for cid in dict.fromkeys(chunk_ids) if cid]
    if not unique_ids:
        return {}

    rows = (
        db.query(DocumentChunk, Document)
        .join(Document, DocumentChunk.document_id == Document.id)
        .filter(
            DocumentChunk.id.in_(unique_ids),
            Document.session_id == session_id,
        )
        .all()
    )
    verified: dict[str, RetrievedEvidence] = {}
    for chunk, doc in rows:
        accessed_str = doc.accessed_at.strftime("%b %d, %Y") if doc.accessed_at else None
        verified[chunk.id] = RetrievedEvidence(
            document_id=doc.id,
            chunk_id=chunk.id,
            chunk_code=chunk.chunk_code,
            source_title=doc.title,
            source_kind=doc.kind,
            page_number=chunk.page_number,
            question_number=chunk.question_number,
            marks=chunk.marks,
            paper_year=doc.paper_year,
            url=doc.url,
            accessed_at=accessed_str,
            snippet=chunk.content,
            score=1.0,
        )
    return verified
