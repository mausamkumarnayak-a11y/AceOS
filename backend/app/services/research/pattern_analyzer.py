"""Exam Pattern Analysis Agent: deterministic frequency, marks, and year-wise trend analysis."""

import re
from sqlalchemy.orm import Session

from ...config import Settings
from ...models import Document, DocumentChunk
from .events import emit_run_event, is_run_cancelled, update_step_statuses
from .state import PatternAnalysisOutput, ResearchState, TopicFrequencyItem


def _classify_question_type(text: str) -> str:
    lower = text.lower()
    if any(k in lower for k in ("compare", "differentiate", "versus", "vs")):
        return "Comparison"
    if any(k in lower for k in ("trace", "insert", "build", "construct", "calculate", "solve")):
        return "Numerical / Trace"
    if any(k in lower for k in ("explain", "describe", "discuss", "define")):
        return "Descriptive"
    return "Short Answer"


def run_pattern_analyzer_agent(
    state: ResearchState,
    db: Session,
    _settings: Settings,
) -> dict:
    run_id = state["run_id"]
    session_id = state["session_id"]
    if is_run_cancelled(db, run_id):
        return {"cancelled": True}

    plan = list(state.get("plan") or [])
    if len(plan) > 2:
        plan = update_step_statuses(db, run_id=run_id, plan_steps=plan, step_index=2, new_status="Running")

    emit_run_event(
        db,
        run_id=run_id,
        event_type="agent_started",
        agent_name="ExamPatternAnalyzer",
        status="Running",
        description="Computing topic frequencies, year-wise occurrences, and marks distribution.",
        current_step=5,
    )

    paper_docs = (
        db.query(Document)
        .filter(Document.session_id == session_id, Document.kind == "paper")
        .all()
    )
    paper_doc_ids = [d.id for d in paper_docs]
    paper_chunks = (
        db.query(DocumentChunk, Document)
        .join(Document, DocumentChunk.document_id == Document.id)
        .filter(Document.id.in_(paper_doc_ids))
        .all()
        if paper_doc_ids
        else []
    )

    total_papers = len(paper_docs)
    questions_read = sum(1 for ch, _ in paper_chunks if ch.question_number) or len(paper_chunks)
    insufficient_history = total_papers < 2

    syllabus_topics = (state.get("syllabus_analysis") or {}).get("topics", [])
    candidate_topics: list[dict] = []
    for st in syllabus_topics:
        sub_terms: list[str] = []
        for sub in st.get("subtopics", []):
            sub_terms.extend(t for t in re.findall(r"[a-z0-9]+", str(sub).lower()) if len(t) > 2)
        topic_terms = [t for t in re.findall(r"[a-z0-9]+", st["topic"].lower()) if len(t) > 2]
        # Include singular stem for plural nouns (e.g., trees -> tree, graphs -> graph)
        stems = [t[:-1] for t in topic_terms if len(t) > 4 and t.endswith("s")]
        candidate_topics.append(
            {
                "topic": st["topic"],
                "terms": list(dict.fromkeys(topic_terms + stems + sub_terms)),
                "syllabus_covered": True,
            }
        )

    # Also add fallback topics from DocumentResearcher if syllabus list is empty
    if not candidate_topics:
        for concept in (state.get("document_findings") or {}).get("concepts", []):
            name = concept.get("topic", "").strip()
            if name:
                candidate_topics.append(
                    {
                        "topic": name,
                        "terms": [t for t in re.findall(r"[a-z0-9]+", name.lower()) if len(t) > 2],
                        "syllabus_covered": False,
                    }
                )

    topic_items: list[TopicFrequencyItem] = []
    for cand in candidate_topics:
        terms = cand["terms"] or [cand["topic"].lower()]
        matched_doc_ids: set[str] = set()
        years: set[int] = set()
        total_marks = 0
        q_types: set[str] = set()

        for ch, doc in paper_chunks:
            lower_content = ch.content.lower()
            if any(t in lower_content for t in terms):
                matched_doc_ids.add(doc.id)
                if doc.paper_year:
                    years.add(doc.paper_year)
                total_marks += ch.marks or 0
                q_types.add(_classify_question_type(ch.content))

        papers_count = len(matched_doc_ids)
        if total_papers == 0:
            score = 0
            category = "Insufficient data"
        else:
            freq_ratio = papers_count / total_papers
            marks_bonus = min(20, total_marks)
            score = min(100, round(freq_ratio * 75 + marks_bonus + (5 if cand["syllabus_covered"] else 0)))
            if total_papers < 2 and papers_count == 0:
                category = "Insufficient data"
            elif score >= 70:
                category = "High"
            elif score >= 40:
                category = "Medium"
            else:
                category = "Low"

        topic_items.append(
            TopicFrequencyItem(
                topic=cand["topic"],
                papers_count=papers_count,
                total_papers=total_papers,
                years=sorted(years),
                total_marks=total_marks,
                question_types=sorted(q_types),
                score=score,
                category=category,
                syllabus_covered=cand["syllabus_covered"],
            )
        )

    topic_items.sort(key=lambda t: (-t.score, -t.papers_count, t.topic))

    if insufficient_history:
        trend_note = (
            f"Only {total_papers} past paper uploaded; historical multi-year trend cannot be established."
        )
    else:
        trend_note = f"Analysed {total_papers} past papers ({questions_read} question chunks)."

    pattern_output = PatternAnalysisOutput(
        papers_analysed=total_papers,
        questions_read=questions_read,
        insufficient_historical_data=insufficient_history,
        trend_note=trend_note,
        topics=topic_items,
    )

    emit_run_event(
        db,
        run_id=run_id,
        event_type="analysis_completed",
        agent_name="ExamPatternAnalyzer",
        status="OK",
        description=trend_note,
        metadata={
            "papers_analysed": total_papers,
            "questions_read": questions_read,
            "insufficient_historical_data": insufficient_history,
        },
        current_step=6,
    )

    if len(plan) > 2:
        plan = update_step_statuses(db, run_id=run_id, plan_steps=plan, step_index=2, new_status="Done")
    return {
        "plan": plan,
        "pattern_analysis": pattern_output.model_dump(),
    }
