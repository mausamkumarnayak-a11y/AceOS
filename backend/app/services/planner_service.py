"""Personalized deterministic study plan generator, updater, and readiness calculator."""

from datetime import date, timedelta
from sqlalchemy.orm import Session

from ..models import (
    Document,
    LearningProgress,
    QuizAttempt,
    ResearchReport,
    StudyPlan,
    StudySession,
    StudyTask,
    VivaAnswer,
    VivaSession,
)
from .research.events import append_audit_log


def compute_readiness(db: Session, session: StudySession, plan: StudyPlan | None) -> dict:
    """Compute readiness score: plan completion 40%, viva avg 40%, topic coverage 20%."""
    if plan and plan.tasks:
        total_tasks = len(plan.tasks)
        done_tasks = sum(1 for t in plan.tasks if t.done)
        plan_pct = round((done_tasks / total_tasks) * 100) if total_tasks > 0 else 0
    else:
        plan_pct = 0

    viva_answers = (
        db.query(VivaAnswer)
        .join(VivaSession, VivaAnswer.viva_session_id == VivaSession.id)
        .filter(VivaSession.session_id == session.id)
        .all()
    )
    if viva_answers:
        viva_avg_pct = round(
            (sum(a.score for a in viva_answers) / (len(viva_answers) * 10.0)) * 100
        )
    else:
        viva_avg_pct = 0

    latest_report = (
        db.query(ResearchReport)
        .filter(ResearchReport.session_id == session.id)
        .order_by(ResearchReport.created_at.desc())
        .first()
    )
    if latest_report and latest_report.heatmap_json:
        covered_count = sum(
            1 for h in latest_report.heatmap_json if (h.get("papersCount") or 0) > 0 or (h.get("score") or 0) > 0
        )
        coverage_pct = round((covered_count / len(latest_report.heatmap_json)) * 100)
    else:
        docs_count = db.query(Document).filter(Document.session_id == session.id).count()
        coverage_pct = 100 if docs_count > 0 else 0

    overall = round(plan_pct * 0.4 + viva_avg_pct * 0.4 + coverage_pct * 0.2)
    return {
        "overall": min(100, max(0, overall)),
        "planCompletionPct": plan_pct,
        "vivaAvgPct": viva_avg_pct,
        "coveragePct": coverage_pct,
    }


def _build_focus_and_review(db: Session, session: StudySession) -> tuple[list[dict], list[dict]]:
    progress_rows = (
        db.query(LearningProgress)
        .filter(LearningProgress.session_id == session.id)
        .all()
    )
    quiz_rows = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.session_id == session.id)
        .all()
    )

    focus_next: list[dict] = []
    review_today: list[dict] = []

    for row in sorted(progress_rows, key=lambda r: (-(r.forgotten_count or 0), r.mastery_score)):
        if (row.forgotten_count or 0) >= 1:
            review_today.append(
                {
                    "concept": row.topic,
                    "minutes": min(25, 10 + (row.forgotten_count - 1) * 5),
                }
            )
            focus_next.append(
                {
                    "topic": row.topic,
                    "tag": f"Forgotten {row.forgotten_count} time{'s' if row.forgotten_count != 1 else ''}",
                }
            )
        elif (
            row.confidence_pct is not None
            and row.actual_score_pct is not None
            and row.confidence_pct - row.actual_score_pct >= 20
        ):
            focus_next.append({"topic": row.topic, "tag": "Overconfident"})
        elif (row.mastery_score or 0) < 65:
            focus_next.append({"topic": row.topic, "tag": "Needs practice"})

    # Surface quiz error topics if not already listed
    seen_topics = {f["topic"] for f in focus_next}
    for q in quiz_rows:
        if not q.is_correct and q.concept not in seen_topics:
            seen_topics.add(q.concept)
            focus_next.append({"topic": q.concept, "tag": q.error_type or "Misconception"})

    return focus_next[:4], review_today[:5]


def generate_study_plan(
    *,
    db: Session,
    session: StudySession,
    daily_hours: float | None = None,
    days_to_exam: int | None = None,
    approved: bool = False,
) -> StudyPlan:
    """Deterministically schedule daily tasks respecting daily_hours, priority, and mistakes."""
    existing = (
        db.query(StudyPlan)
        .filter(StudyPlan.session_id == session.id)
        .order_by(StudyPlan.created_at.desc())
        .first()
    )
    if existing:
        done_count = sum(1 for t in existing.tasks if t.done)
        if done_count > 0 and not approved:
            raise PermissionError(
                f"Plan has {done_count} completed task(s). Approval is required to regenerate."
            )
        db.delete(existing)
        db.flush()

    hours_cap = max(0.5, float(daily_hours or session.study_hours_per_day or 4.0))
    exam_days = max(1, min(30, int(days_to_exam or session.days_to_exam or 7)))

    session.study_hours_per_day = hours_cap
    session.days_to_exam = exam_days

    # Gather prioritized topic queue from ResearchReport + LearningProgress + topic_prompt
    latest_report = (
        db.query(ResearchReport)
        .filter(ResearchReport.session_id == session.id)
        .order_by(ResearchReport.created_at.desc())
        .first()
    )
    progress_map = {
        p.topic.lower(): p
        for p in db.query(LearningProgress).filter(LearningProgress.session_id == session.id).all()
    }

    topic_queue: list[dict] = []
    if latest_report and latest_report.heatmap_json:
        for item in latest_report.heatmap_json:
            name = str(item.get("topic", "")).strip()
            if not name:
                continue
            weight = int(item.get("score") or 50)
            prog = progress_map.get(name.lower())
            forgotten = prog.forgotten_count if prog else 0
            mastery = prog.mastery_score if prog else 50
            priority_score = weight + forgotten * 15 + max(0, 80 - mastery)
            priority_label = "high" if weight >= 70 or forgotten >= 2 else ("medium" if weight >= 40 else "low")
            topic_queue.append(
                {
                    "topic": name,
                    "priority_score": priority_score,
                    "priority": priority_label,
                    "task_type": "revision" if forgotten >= 2 else "study",
                }
            )

    if not topic_queue:
        docs = db.query(Document).filter(Document.session_id == session.id).all()
        if docs:
            for d in docs[:6]:
                topic_queue.append(
                    {
                        "topic": d.title.rsplit(".", 1)[0][:120],
                        "priority_score": 70,
                        "priority": "high",
                        "task_type": "study",
                    }
                )
        else:
            topic_queue.append(
                {
                    "topic": session.subject or "Core concepts",
                    "priority_score": 70,
                    "priority": "high",
                    "task_type": "study",
                }
            )

    topic_queue.sort(key=lambda t: -t["priority_score"])
    focus_next, review_today = _build_focus_and_review(db, session)

    plan = StudyPlan(
        session_id=session.id,
        days_to_exam=exam_days,
        daily_hours=hours_cap,
        readiness_score=0,
        focus_next_json=focus_next,
        review_today_json=review_today,
    )
    db.add(plan)
    db.flush()

    today = date.today()
    schedule_days = min(exam_days, max(3, len(topic_queue) + 1))
    sort_counter = 0

    for day_offset in range(schedule_days):
        day_dt = today + timedelta(days=day_offset)
        day_label = day_dt.strftime("%a, %b %d")
        day_date_iso = day_dt.isoformat()
        is_today = day_offset == 0
        is_last = day_offset == schedule_days - 1

        remaining_hours = hours_cap
        day_tasks: list[dict] = []

        if is_last:
            rev_hours = round(min(remaining_hours, max(0.5, hours_cap * 0.7)), 2)
            viva_hours = round(max(0.25, remaining_hours - rev_hours), 2)
            if rev_hours > 0:
                day_tasks.append(
                    {
                        "topic": f"{session.subject}: Full syllabus timed revision",
                        "hours": rev_hours,
                        "priority": "high",
                        "task_type": "revision",
                    }
                )
            if remaining_hours - rev_hours >= 0.25:
                day_tasks.append(
                    {
                        "topic": f"{session.subject}: Final mock voice viva",
                        "hours": viva_hours,
                        "priority": "high",
                        "task_type": "viva",
                    }
                )
            day_goal = "Full revision and final viva."
        else:
            # Allocate at most 2-3 focused blocks strictly <= hours_cap
            slots = 2 if hours_cap >= 2.0 else 1
            for slot_idx in range(slots):
                if remaining_hours < 0.5:
                    break
                topic_idx = (day_offset * slots + slot_idx) % len(topic_queue)
                chosen = topic_queue[topic_idx]
                alloc = round(
                    min(remaining_hours, max(0.5, round((hours_cap / slots) * 2) / 2)),
                    2,
                )
                remaining_hours = round(remaining_hours - alloc, 2)
                day_tasks.append(
                    {
                        "topic": f"{chosen['topic']}: core concepts & past questions",
                        "hours": alloc,
                        "priority": chosen["priority"],
                        "task_type": chosen["task_type"],
                    }
                )

            # Add forgotten review block if budget remains
            if remaining_hours >= 0.5 and review_today:
                rev_item = review_today[day_offset % len(review_today)]
                alloc = round(min(remaining_hours, 0.5), 2)
                day_tasks.append(
                    {
                        "topic": f"Spaced review: {rev_item['concept']}",
                        "hours": alloc,
                        "priority": "high",
                        "task_type": "revision",
                    }
                )

            lead_names = ", ".join(t["topic"].split(":")[0] for t in day_tasks[:2])
            day_goal = f"Focus on {lead_names}."

        for t in day_tasks:
            sort_counter += 1
            db.add(
                StudyTask(
                    study_plan_id=plan.id,
                    day_label=day_label,
                    day_date=day_date_iso,
                    day_goal=day_goal,
                    is_today=is_today,
                    topic=t["topic"],
                    hours=t["hours"],
                    priority=t["priority"],
                    task_type=t["task_type"],
                    done=False,
                    sort_order=sort_counter,
                )
            )

    db.flush()
    db.refresh(plan)
    readiness = compute_readiness(db, session, plan)
    plan.readiness_score = readiness["overall"]
    db.commit()
    db.refresh(plan)

    append_audit_log(
        db,
        session_id=session.id,
        run_id=None,
        event_type="study_plan_generated",
        detail=f"Generated {schedule_days}-day study plan ({hours_cap}h/day cap, approved={approved}).",
        actor="Planner",
    )
    return plan


def serialize_study_plan(db: Session, session: StudySession, plan: StudyPlan) -> dict:
    """Serialize StudyPlan and grouped day cards matching StudyPlanPage.jsx."""
    tasks = sorted(plan.tasks, key=lambda t: t.sort_order)
    days_map: dict[str, dict] = {}

    for t in tasks:
        key = f"{t.day_label}|{t.day_date or ''}"
        if key not in days_map:
            days_map[key] = {
                "id": f"day-{len(days_map) + 1}",
                "dateLabel": t.day_label,
                "dateIso": t.day_date,
                "isToday": t.is_today,
                "totalHours": 0.0,
                "goal": t.day_goal,
                "tasks": [],
            }
        days_map[key]["totalHours"] = round(days_map[key]["totalHours"] + t.hours, 2)
        days_map[key]["tasks"].append(
            {
                "id": t.id,
                "topic": t.topic,
                "hours": t.hours,
                "priority": t.priority,
                "task_type": t.task_type,
                "done": t.done,
            }
        )

    days_list = []
    for d in days_map.values():
        hrs_str = f"{d['totalHours']:g} h"
        d["hoursLabel"] = f"Today, {hrs_str}" if d["isToday"] else hrs_str
        days_list.append(d)

    focus_next, review_today = _build_focus_and_review(db, session)
    readiness = compute_readiness(db, session, plan)
    plan.readiness_score = readiness["overall"]
    db.commit()

    return {
        "id": plan.id,
        "session_id": session.id,
        "daysToExam": plan.days_to_exam,
        "dailyHours": plan.daily_hours,
        "totalTasksCount": len(tasks),
        "completedTasksCount": sum(1 for t in tasks if t.done),
        "readiness": readiness,
        "days": days_list,
        "focusNext": focus_next or (plan.focus_next_json or []),
        "reviewToday": review_today or (plan.review_today_json or []),
    }
