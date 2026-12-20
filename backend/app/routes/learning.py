"""Learn, cognitive error check, flashcards, quizzes, and short revision notes routes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..models import Flashcard, LearningNote, LearningProgress, StudySession
from ..schemas import (
    FlashcardGenerateRequest,
    FlashcardResponse,
    FlashcardUpdateRequest,
    LearnCheckRequest,
    LearnCheckResponse,
    LearnExplainRequest,
    LearnExplainResponse,
    LearningNoteCreateRequest,
    LearningNoteResponse,
    LearningNoteUpdateRequest,
    NotesGenerateRequest,
    QuizGenerateRequest,
    QuizQuestionItem,
)
from ..services.learning_service import (
    check_concept_answer,
    explain_concept,
    generate_flashcards,
    generate_quizzes,
    generate_short_notes,
)
from .deps import get_owned_session, require_device_id

router = APIRouter(prefix="/api", tags=["learn"])


def _serialize_card(card: Flashcard) -> FlashcardResponse:
    return FlashcardResponse(
        id=card.id,
        session_id=card.session_id,
        topic=card.topic,
        front_question=card.front_question,
        back_answer=card.back_answer,
        status=card.status,
        review_count=card.review_count,
        source_chunk_id=card.source_chunk_id,
        source_title=card.source_title,
        snippet=card.snippet,
    )


def _serialize_note(note: LearningNote) -> LearningNoteResponse:
    return LearningNoteResponse(
        id=note.id,
        session_id=note.session_id,
        topic=note.topic,
        subtopic=note.subtopic,
        title=note.title,
        summary=note.summary,
        formulas=note.formulas_json or [],
        examples=note.examples_json or [],
        citations=note.citations_json or [],
        created_at=note.created_at,
    )


@router.post("/learn/explain", response_model=LearnExplainResponse)
def explain_study_concept(
    payload: LearnExplainRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LearnExplainResponse:
    session = get_owned_session(db, payload.session_id, device_id)
    result = explain_concept(
        db=db,
        session=session,
        concept=payload.concept.strip(),
        mode=payload.mode,
        level=payload.level,
        settings=settings,
    )
    return LearnExplainResponse(**result)


@router.post("/learn/check", response_model=LearnCheckResponse)
def check_study_concept(
    payload: LearnCheckRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LearnCheckResponse:
    session = get_owned_session(db, payload.session_id, device_id)
    result = check_concept_answer(
        db=db,
        session=session,
        concept=payload.concept.strip(),
        question=payload.question.strip(),
        selected_answer=payload.selected_answer.strip(),
        correct_answer=payload.correct_answer.strip(),
        confidence_pct=payload.confidence_pct,
        explanation_hint=payload.explanation_hint,
        study_minutes=payload.study_minutes,
        settings=settings,
    )
    return LearnCheckResponse(**result)


@router.get("/sessions/{session_id}/flashcards", response_model=list[FlashcardResponse])
def list_flashcards(
    session_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> list[FlashcardResponse]:
    session = get_owned_session(db, session_id, device_id)
    cards = (
        db.query(Flashcard)
        .filter(Flashcard.session_id == session.id)
        .order_by(Flashcard.created_at.asc())
        .all()
    )
    return [_serialize_card(c) for c in cards]


@router.post("/sessions/{session_id}/flashcards/generate", response_model=list[FlashcardResponse], status_code=201)
def create_flashcards(
    session_id: str,
    payload: FlashcardGenerateRequest | None = None,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[FlashcardResponse]:
    session = get_owned_session(db, session_id, device_id)
    body = payload or FlashcardGenerateRequest()
    cards = generate_flashcards(
        db=db,
        session=session,
        topic=body.topic,
        count=body.count,
        settings=settings,
    )
    if not cards:
        raise HTTPException(
            status_code=503,
            detail="The AI tutor could not write flashcards right now. Please try again in a moment.",
        )
    return [_serialize_card(c) for c in cards]


@router.patch("/flashcards/{card_id}", response_model=FlashcardResponse)
def update_flashcard_status(
    card_id: str,
    payload: FlashcardUpdateRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> FlashcardResponse:
    card = db.get(Flashcard, card_id)
    if not card:
        raise HTTPException(status_code=404, detail="Flashcard not found.")
    session = db.get(StudySession, card.session_id)
    if not session or session.device_id != device_id:
        raise HTTPException(status_code=403, detail="Access denied for this flashcard.")

    card.status = payload.status
    card.review_count = (card.review_count or 0) + 1

    prog = (
        db.query(LearningProgress)
        .filter(LearningProgress.session_id == session.id, LearningProgress.topic == card.topic)
        .first()
    )
    if not prog:
        prog = LearningProgress(session_id=session.id, topic=card.topic, mastery_score=50)
        db.add(prog)
    if payload.status == "known":
        prog.mastery_score = min(100, (prog.mastery_score or 50) + 8)
    elif payload.status == "needs_revision":
        prog.forgotten_count = (prog.forgotten_count or 0) + 1

    db.commit()
    db.refresh(card)
    return _serialize_card(card)


@router.post("/sessions/{session_id}/quizzes/generate", response_model=list[QuizQuestionItem])
def create_quiz_questions(
    session_id: str,
    payload: QuizGenerateRequest | None = None,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[QuizQuestionItem]:
    session = get_owned_session(db, session_id, device_id)
    body = payload or QuizGenerateRequest()
    items = generate_quizzes(
        db=db,
        session=session,
        topic=body.topic,
        count=body.count,
        difficulty=body.difficulty,
        settings=settings,
    )
    if not items:
        raise HTTPException(
            status_code=503,
            detail="The AI tutor could not write quiz questions right now. Please try again in a moment.",
        )
    return [QuizQuestionItem(**item) for item in items]


@router.get("/sessions/{session_id}/notes", response_model=list[LearningNoteResponse])
def list_short_notes(
    session_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> list[LearningNoteResponse]:
    session = get_owned_session(db, session_id, device_id)
    notes = (
        db.query(LearningNote)
        .filter(LearningNote.session_id == session.id)
        .order_by(LearningNote.created_at.desc())
        .all()
    )
    return [_serialize_note(n) for n in notes]


@router.post("/sessions/{session_id}/notes", response_model=LearningNoteResponse, status_code=201)
def create_custom_note(
    session_id: str,
    payload: LearningNoteCreateRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> LearningNoteResponse:
    """Create and persist a student-authored or edited revision note."""
    session = get_owned_session(db, session_id, device_id)
    note = LearningNote(
        session_id=session.id,
        topic=payload.topic.strip(),
        subtopic=payload.subtopic.strip(),
        title=payload.title.strip(),
        summary=payload.summary.strip(),
        formulas_json=[f.strip() for f in payload.formulas if f.strip()],
        examples_json=[e.strip() for e in payload.examples if e.strip()],
        citations_json=[],
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return _serialize_note(note)


@router.patch("/notes/{note_id}", response_model=LearningNoteResponse)
def update_short_note(
    note_id: str,
    payload: LearningNoteUpdateRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> LearningNoteResponse:
    """Update an existing persisted revision note owned by the caller's device."""
    note = db.get(LearningNote, note_id)
    if not note:
        raise HTTPException(status_code=404, detail="Learning note not found.")
    session = db.get(StudySession, note.session_id)
    if not session or session.device_id != device_id:
        raise HTTPException(status_code=403, detail="Access denied for this learning note.")

    if payload.topic is not None:
        note.topic = payload.topic.strip()
    if payload.subtopic is not None:
        note.subtopic = payload.subtopic.strip()
    if payload.title is not None:
        note.title = payload.title.strip()
    if payload.summary is not None:
        note.summary = payload.summary.strip()
    if payload.formulas is not None:
        note.formulas_json = [f.strip() for f in payload.formulas if f.strip()]
    if payload.examples is not None:
        note.examples_json = [e.strip() for e in payload.examples if e.strip()]

    db.commit()
    db.refresh(note)
    return _serialize_note(note)


@router.delete("/notes/{note_id}", status_code=204)
def delete_short_note(
    note_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> None:
    """Delete a revision note owned by the caller's device."""
    note = db.get(LearningNote, note_id)
    if not note:
        raise HTTPException(status_code=404, detail="Learning note not found.")
    session = db.get(StudySession, note.session_id)
    if not session or session.device_id != device_id:
        raise HTTPException(status_code=403, detail="Access denied for this learning note.")
    db.delete(note)
    db.commit()


@router.post("/sessions/{session_id}/notes/generate", response_model=list[LearningNoteResponse], status_code=201)
def create_short_notes(
    session_id: str,
    payload: NotesGenerateRequest | None = None,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[LearningNoteResponse]:
    session = get_owned_session(db, session_id, device_id)
    body = payload or NotesGenerateRequest()
    notes = generate_short_notes(
        db=db,
        session=session,
        topic=body.topic,
        settings=settings,
    )
    if not notes:
        raise HTTPException(
            status_code=503,
            detail="The AI tutor could not write notes right now. Please try again in a moment.",
        )
    return [_serialize_note(n) for n in notes]


@router.post("/sessions/{session_id}/notes", response_model=LearningNoteResponse, status_code=201)
def create_custom_note(
    session_id: str,
    payload: LearningNoteCreateRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> LearningNoteResponse:
    """Create and persist a student-authored or edited revision note."""
    session = get_owned_session(db, session_id, device_id)
    note = LearningNote(
        session_id=session.id,
        topic=payload.topic.strip(),
        subtopic=payload.subtopic.strip(),
        title=payload.title.strip(),
        summary=payload.summary.strip(),
        formulas_json=[f.strip() for f in payload.formulas if f.strip()],
        examples_json=[e.strip() for e in payload.examples if e.strip()],
        citations_json=[],
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return _serialize_note(note)


@router.patch("/notes/{note_id}", response_model=LearningNoteResponse)
def update_short_note(
    note_id: str,
    payload: LearningNoteUpdateRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> LearningNoteResponse:
    """Update an existing persisted revision note owned by the caller's device."""
    note = db.get(LearningNote, note_id)
    if not note:
        raise HTTPException(status_code=404, detail="Learning note not found.")
    session = db.get(StudySession, note.session_id)
    if not session or session.device_id != device_id:
        raise HTTPException(status_code=403, detail="Access denied for this learning note.")

    if payload.topic is not None:
        note.topic = payload.topic.strip()
    if payload.subtopic is not None:
        note.subtopic = payload.subtopic.strip()
    if payload.title is not None:
        note.title = payload.title.strip()
    if payload.summary is not None:
        note.summary = payload.summary.strip()
    if payload.formulas is not None:
        note.formulas_json = [f.strip() for f in payload.formulas if f.strip()]
    if payload.examples is not None:
        note.examples_json = [e.strip() for e in payload.examples if e.strip()]

    db.commit()
    db.refresh(note)
    return _serialize_note(note)


@router.delete("/notes/{note_id}", status_code=204)
def delete_short_note(
    note_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> None:
    """Delete a revision note owned by the caller's device."""
    note = db.get(LearningNote, note_id)
    if not note:
        raise HTTPException(status_code=404, detail="Learning note not found.")
    session = db.get(StudySession, note.session_id)
    if not session or session.device_id != device_id:
        raise HTTPException(status_code=403, detail="Access denied for this learning note.")
    db.delete(note)
    db.commit()
