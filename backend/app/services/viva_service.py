"""Oral examination (Voice Viva) question generation, evaluation, and session summary service."""

from datetime import date, datetime, timezone
import re
import uuid
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import (
    LearningProgress,
    ResearchReport,
    StudySession,
    VivaAnswer,
    VivaSession,
)
from .ai_client import AIClientError, ask_ai_json
from .content_pipeline import extract_study_content
from .research.events import append_audit_log
from .retrieval import tokenize_keywords, verify_citation_against_db


def _generate_viva_questions(
    *,
    db: Session,
    session: StudySession,
    topic: str | None,
    difficulty: str,
    count: int,
    settings: Settings,
) -> list[dict]:
    bundle = extract_study_content(
        db,
        session,
        topic or session.subject,
        settings,
        top_k=max(6, count * 2),
        allow_broad=True,
    )
    hits = bundle.source_content
    latest_report = (
        db.query(ResearchReport)
        .filter(ResearchReport.session_id == session.id)
        .order_by(ResearchReport.created_at.desc())
        .first()
    )

    questions: list[dict] = []
    seen_prompts: set[str] = set()
    guide_mode = bundle.source_mode == "ai_guide"

    # 1. Include predicted questions from Phase 3 ResearchReport first (when relevant)
    if not guide_mode and latest_report and latest_report.predicted_questions_json:
        for pq in latest_report.predicted_questions_json:
            if len(questions) >= count:
                break
            q_text = str(pq.get("question", "")).strip()
            if not q_text or q_text.lower() in seen_prompts:
                continue
            if topic and topic.lower() not in q_text.lower() and topic.lower() not in str(pq.get("topic", "")).lower():
                continue
            seen_prompts.add(q_text.lower())
            s_ids = pq.get("sourceIds", [])
            cid = s_ids[0] if s_ids else None
            ev = verify_citation_against_db(db, session.id, cid) if cid else None
            questions.append(
                {
                    "id": f"vq-{uuid.uuid4().hex[:8]}",
                    "topic": str(pq.get("topic") or topic or session.subject),
                    "difficulty": difficulty,
                    "citation": f"Predicted: {pq.get('citationLabel', 'Report')}, {pq.get('confidence', 'Medium')}",
                    "question": q_text,
                    "modelAnswer": ev.snippet if ev else q_text,
                    "expectedKeywords": tokenize_keywords(ev.snippet if ev else q_text)[:6],
                    "chunk_id": ev.chunk_id if ev else None,
                    "source_title": ev.source_title if ev else None,
                }
            )

    # 2. Optionally ask AI for viva oral questions strictly grounded in retrieved chunks
    if len(questions) < count and settings.nvidia_api_key and hits:
        context = "\n".join(
            f"[{ev.chunk_id}] ({ev.source_title}, p.{ev.page_number}): {ev.snippet[:300]}"
            for ev in hits[:6]
        )
        needed = count - len(questions)
        sys_prompt = (
            "Act like a friendly examiner. Generate non-repeating oral viva questions that test understanding of the "
            "subject itself (definitions, why/how, examples, comparisons) using <evidence>. "
            "Each question must stand alone and make sense without the evidence: never mention 'Unit', 'the study guide' or page numbers. "
            "Never ask about authors, creators, channels, or document metadata. "
            f"Difficulty: {difficulty}. "
            "Return JSON: {questions: [{topic, question, modelAnswer, expectedKeywords: [strings], chunk_id}]}. "
            "Only cite chunk_ids from <evidence>."
        )
        user_prompt = f"Subject: {session.subject}\nTopic: {topic or 'All'}\nCount: {needed}\n<evidence>\n{context}\n</evidence>"
        try:
            res = ask_ai_json(sys_prompt, user_prompt, settings=settings)
            for item in res.get("questions", [])[:needed]:
                if not isinstance(item, dict):
                    continue
                q_text = str(item.get("question", "")).strip()
                if not q_text or q_text.lower() in seen_prompts:
                    continue
                ev = verify_citation_against_db(db, session.id, str(item.get("chunk_id", "")))
                if not ev and guide_mode:
                    ev = hits[0]  # the study guide is the only source; cite it
                if not ev:
                    continue
                seen_prompts.add(q_text.lower())
                questions.append(
                    {
                        "id": f"vq-{uuid.uuid4().hex[:8]}",
                        "topic": str(item.get("topic") or topic or session.subject),
                        "difficulty": difficulty,
                        "citation": f"{ev.source_title} p.{ev.page_number or 1}",
                        "question": q_text,
                        "modelAnswer": str(item.get("modelAnswer") or ev.snippet[:260]).strip(),
                        "expectedKeywords": [
                            str(k).lower() for k in item.get("expectedKeywords", [])[:6]
                        ]
                        or tokenize_keywords(ev.snippet)[:5],
                        "chunk_id": ev.chunk_id,
                        "source_title": ev.source_title,
                    }
                )
        except AIClientError:
            pass

    if guide_mode and len(questions) < count:
        # No template questions for AI-written study guides: better to ask the user to retry.
        raise AIClientError("unavailable", "The AI tutor could not write viva questions.")

    # 3. Deterministic chunk fallback to reach requested count without repeats
    for ev in hits:
        if len(questions) >= count:
            break
        first_line = ev.snippet.splitlines()[0].strip()
        q_text = (
            first_line
            if first_line.endswith("?")
            else f"Explain the core concept from {ev.source_title} (p.{ev.page_number or 1}): {first_line[:110]}?"
        )
        if q_text.lower() in seen_prompts:
            continue
        seen_prompts.add(q_text.lower())
        questions.append(
            {
                "id": f"vq-{uuid.uuid4().hex[:8]}",
                "topic": topic or ev.question_number or ev.source_title,
                "difficulty": difficulty,
                "citation": f"{ev.source_title} p.{ev.page_number or 1}",
                "question": q_text,
                "modelAnswer": ev.snippet[:300],
                "expectedKeywords": tokenize_keywords(ev.snippet)[:6],
                "chunk_id": ev.chunk_id,
                "source_title": ev.source_title,
            }
        )

    if not questions:
        questions.append(
            {
                "id": f"vq-{uuid.uuid4().hex[:8]}",
                "topic": topic or session.subject,
                "difficulty": difficulty,
                "citation": "Subject prompt",
                "question": f"Explain the fundamental concepts and trade-offs in {topic or session.subject}.",
                "modelAnswer": f"Cover key definitions, complexity/trade-offs, and practical examples of {topic or session.subject}.",
                "expectedKeywords": tokenize_keywords(topic or session.subject)[:5],
                "chunk_id": None,
                "source_title": None,
            }
        )

    return questions[:count]


def get_or_create_viva_session(
    *,
    db: Session,
    session: StudySession,
    topic: str | None,
    difficulty: str,
    count: int,
    reset: bool,
    settings: Settings,
) -> VivaSession:
    if not reset:
        active = (
            db.query(VivaSession)
            .filter(VivaSession.session_id == session.id, VivaSession.status == "active")
            .order_by(VivaSession.created_at.desc())
            .first()
        )
        if active and active.questions_json:
            return active

    questions = _generate_viva_questions(
        db=db,
        session=session,
        topic=topic,
        difficulty=difficulty,
        count=count,
        settings=settings,
    )
    viva = VivaSession(
        session_id=session.id,
        status="active",
        current_index=0,
        total_questions=len(questions),
        average_score=None,
        questions_json=questions,
    )
    db.add(viva)
    db.commit()
    db.refresh(viva)
    return viva


def evaluate_viva_answer(
    *,
    db: Session,
    viva: VivaSession,
    session: StudySession,
    question_index: int,
    answer_text: str,
    confidence_pct: int,
    settings: Settings,
) -> dict:
    questions = list(viva.questions_json or [])
    if question_index < 0 or question_index >= len(questions):
        raise ValueError("Invalid question_index for this viva session.")

    q_item = questions[question_index]
    expected_kws = [str(k).lower() for k in q_item.get("expectedKeywords", [])]
    model_answer = str(q_item.get("modelAnswer", ""))
    lower_ans = answer_text.lower()

    score: int | None = None
    good_pts = ""
    missing_pts = ""
    feedback = ""
    error_type: str | None = None

    if settings.nvidia_api_key:
        sys_prompt = (
            "You are an oral exam evaluator. Grade the student's answer out of 10 on conceptual correctness, "
            "completeness, relevance, and clarity. Return strict JSON: "
            "{score (int 0-10), good, missing, feedback, error_type "
            "(null if score >= 8, else one of 'Overconfidence', 'Incomplete reasoning', 'Misconception', 'Memory lapse')}."
        )
        user_prompt = (
            f"Question: {q_item['question']}\nModel answer: {model_answer}\n"
            f"Student answer: {answer_text}\nStudent confidence: {confidence_pct}%"
        )
        try:
            res = ask_ai_json(sys_prompt, user_prompt, settings=settings)
            if isinstance(res.get("score"), (int, float)):
                score = max(0, min(10, int(round(res["score"]))))
                good_pts = str(res.get("good", "")).strip()
                missing_pts = str(res.get("missing", "")).strip()
                feedback = str(res.get("feedback", "")).strip()
                raw_err = res.get("error_type")
                error_type = str(raw_err).strip() if raw_err else None
        except AIClientError:
            pass

    if score is None:
        matched = [kw for kw in expected_kws if kw in lower_ans]
        missed = [kw for kw in expected_kws if kw not in lower_ans]
        word_count = len(re.findall(r"\w+", answer_text))

        if word_count < 3:
            score = 2
        elif expected_kws:
            ratio = len(matched) / len(expected_kws)
            clarity_bonus = 1 if word_count >= 12 else 0
            score = min(10, max(3, round(3 + ratio * 6 + clarity_bonus)))
        else:
            score = min(9, max(4, 4 + min(5, word_count // 6)))

        good_pts = (
            f"You covered key concepts: {', '.join(matched[:4])}."
            if matched
            else "You provided a relevant initial explanation."
        )
        missing_pts = (
            f"Add detail on: {', '.join(missed[:3])}."
            if missed
            else "All key points covered."
        )
        feedback = (
            "Strong, well-structured answer."
            if score >= 8
            else "Expand with exact terminology and edge cases."
        )
        if score < 7 and confidence_pct >= 75:
            error_type = "Overconfidence"
        elif score < 8:
            error_type = "Incomplete reasoning"

    citations: list[dict] = []
    if q_item.get("chunk_id"):
        ev = verify_citation_against_db(db, session.id, q_item["chunk_id"])
        if ev:
            citations.append(
                {
                    "chunk_id": ev.chunk_id,
                    "source_title": ev.source_title,
                    "page_number": ev.page_number,
                    "snippet": ev.snippet[:260],
                }
            )

    # Upsert answer for this question_index
    existing_ans = (
        db.query(VivaAnswer)
        .filter(
            VivaAnswer.viva_session_id == viva.id,
            VivaAnswer.question_index == question_index,
        )
        .first()
    )
    if existing_ans:
        ans_row = existing_ans
        ans_row.transcript = answer_text
        ans_row.confidence_pct = confidence_pct
        ans_row.score = score
        ans_row.good_points = good_pts
        ans_row.missing_points = missing_pts
        ans_row.model_answer = model_answer
        ans_row.feedback = feedback
        ans_row.citations_json = citations
        ans_row.error_type = error_type
    else:
        ans_row = VivaAnswer(
            viva_session_id=viva.id,
            question_index=question_index,
            topic=str(q_item.get("topic") or session.subject),
            citation_label=str(q_item.get("citation") or "Source"),
            question_text=q_item["question"],
            transcript=answer_text,
            confidence_pct=confidence_pct,
            score=score,
            good_points=good_pts,
            missing_points=missing_pts,
            model_answer=model_answer,
            feedback=feedback,
            citations_json=citations,
            error_type=error_type,
        )
        db.add(ans_row)

    # Update LearningProgress for the viva topic
    topic_name = str(q_item.get("topic") or session.subject)
    prog = (
        db.query(LearningProgress)
        .filter(LearningProgress.session_id == session.id, LearningProgress.topic == topic_name)
        .first()
    )
    if not prog:
        prog = LearningProgress(
            session_id=session.id,
            topic=topic_name,
            mastery_score=score * 10,
            forgotten_count=0,
            study_minutes=5,
            recorded_date=date.today(),
        )
        db.add(prog)
    else:
        prog.mastery_score = round((prog.mastery_score + score * 10) / 2)
        prog.study_minutes = (prog.study_minutes or 0) + 5
        prog.recorded_date = date.today()

    prog.confidence_pct = confidence_pct
    prog.actual_score_pct = score * 10
    if score < 6:
        prog.forgotten_count = (prog.forgotten_count or 0) + 1
        prog.last_missed_at = datetime.now(timezone.utc)

    db.flush()
    all_answers = (
        db.query(VivaAnswer)
        .filter(VivaAnswer.viva_session_id == viva.id)
        .order_by(VivaAnswer.question_index.asc())
        .all()
    )
    viva.average_score = round(
        sum(a.score for a in all_answers) / max(1, len(all_answers)), 2
    )
    viva.current_index = min(viva.total_questions - 1, question_index + 1)
    if len(all_answers) >= viva.total_questions:
        viva.status = "completed"

    db.commit()
    db.refresh(viva)

    append_audit_log(
        db,
        session_id=session.id,
        run_id=None,
        event_type="viva_evaluated",
        detail=f"Viva Q{question_index + 1} ({topic_name}) scored {score}/10 (confidence {confidence_pct}%).",
        actor="VivaEvaluator",
    )
    return serialize_viva_session(viva, all_answers)


def build_viva_summary(viva: VivaSession, answers: list[VivaAnswer]) -> dict:
    total = len(answers)
    avg = round(sum(a.score for a in answers) / total, 1) if total > 0 else 0.0
    strong_topics = sorted({a.topic for a in answers if a.score >= 8})
    weak_topics = sorted({a.topic for a in answers if a.score < 7})
    err_counts: dict[str, int] = {}
    for a in answers:
        if a.error_type:
            err_counts[a.error_type] = err_counts.get(a.error_type, 0) + 1
    repeated_mistakes = [
        f"{err} ({cnt}x)"
        for err, cnt in sorted(err_counts.items(), key=lambda kv: -kv[1])
    ]
    return {
        "totalQuestions": total,
        "averageScore": avg,
        "strongTopics": strong_topics,
        "weakTopics": weak_topics,
        "repeatedMistakes": repeated_mistakes,
        "recommendedRevision": weak_topics or (["Continue periodic review"] if total > 0 else []),
    }


def serialize_viva_session(viva: VivaSession, answers: list[VivaAnswer]) -> dict:
    attempts_out = [
        {
            "questionIndex": a.question_index,
            "topic": a.topic,
            "score": a.score,
            "confidence": a.confidence_pct,
            "transcript": a.transcript,
            "good": a.good_points,
            "missing": a.missing_points,
            "modelAnswer": a.model_answer,
            "feedback": a.feedback,
            "citations": a.citations_json or [],
            "errorType": a.error_type,
        }
        for a in sorted(answers, key=lambda x: x.question_index)
    ]
    return {
        "viva_session_id": viva.id,
        "session_id": viva.session_id,
        "status": viva.status,
        "current_index": viva.current_index,
        "total_questions": viva.total_questions,
        "average_score": viva.average_score,
        "questions": viva.questions_json or [],
        "attempts": attempts_out,
        "summary": build_viva_summary(viva, answers) if viva.status == "completed" else None,
    }
