"""Real learning progress analytics computed strictly from persisted student activity."""

from datetime import date, timedelta
from sqlalchemy.orm import Session

from ..models import (
    LearningProgress,
    QuizAttempt,
    ResearchReport,
    StudyPlan,
    StudySession,
    VivaAnswer,
    VivaSession,
)
from .planner_service import compute_readiness

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def compute_session_progress(db: Session, session: StudySession, period: str = "4w") -> dict:
    """Aggregate topic mastery, mistakes, quiz trends, study time, and confidence calibration."""
    progress_rows = (
        db.query(LearningProgress)
        .filter(LearningProgress.session_id == session.id)
        .order_by(LearningProgress.mastery_score.desc())
        .all()
    )
    quiz_rows = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.session_id == session.id)
        .order_by(QuizAttempt.created_at.asc())
        .all()
    )
    viva_answers = (
        db.query(VivaAnswer)
        .join(VivaSession, VivaAnswer.viva_session_id == VivaSession.id)
        .filter(VivaSession.session_id == session.id)
        .order_by(VivaAnswer.created_at.asc())
        .all()
    )
    plan = (
        db.query(StudyPlan)
        .filter(StudyPlan.session_id == session.id)
        .order_by(StudyPlan.created_at.desc())
        .first()
    )
    latest_report = (
        db.query(ResearchReport)
        .filter(ResearchReport.session_id == session.id)
        .order_by(ResearchReport.created_at.desc())
        .first()
    )

    readiness = compute_readiness(db, session, plan)
    has_data = bool(progress_rows or quiz_rows or viva_answers or (plan and any(t.done for t in plan.tasks)))

    # 1. Topics mastered
    total_topics_count = (
        len(latest_report.heatmap_json)
        if latest_report and latest_report.heatmap_json
        else len(progress_rows)
    )
    topics_mastered = [
        {"topic": r.topic, "score": r.mastery_score}
        for r in progress_rows
        if r.mastery_score >= 85
    ]

    # 2. Concepts repeatedly forgotten
    forgotten_rows = [r for r in progress_rows if (r.forgotten_count or 0) > 0]
    forgotten_rows.sort(key=lambda r: -r.forgotten_count)
    repeatedly_forgotten = []
    today = date.today()
    for r in forgotten_rows[:5]:
        if r.last_missed_at:
            days_ago = max(0, (today - r.last_missed_at.date()).days)
            last_str = "today" if days_ago == 0 else f"{days_ago} day{'s' if days_ago != 1 else ''} ago"
        else:
            last_str = "recently"
        repeatedly_forgotten.append(
            {
                "concept": r.topic,
                "lastMissed": last_str,
                "times": r.forgotten_count,
            }
        )

    # 3. Mistakes by type (from QuizAttempt + VivaAnswer)
    error_counts: dict[str, int] = {}
    concept_errors: dict[str, int] = {}
    for q in quiz_rows:
        if not q.is_correct and q.error_type:
            error_counts[q.error_type] = error_counts.get(q.error_type, 0) + 1
            concept_errors[q.concept] = concept_errors.get(q.concept, 0) + 1
    for va in viva_answers:
        if va.error_type:
            error_counts[va.error_type] = error_counts.get(va.error_type, 0) + 1
            concept_errors[va.topic] = concept_errors.get(va.topic, 0) + 1

    by_type = [
        {"type": k, "count": v}
        for k, v in sorted(error_counts.items(), key=lambda kv: -kv[1])
    ]
    most_repeated_concept = (
        max(concept_errors.items(), key=lambda kv: kv[1])[0]
        if concept_errors
        else "None recorded yet"
    )

    # 4. Quiz performance over time
    quiz_perf = [
        {"label": f"Q{idx}", "score": 100 if q.is_correct else 0}
        for idx, q in enumerate(quiz_rows[-10:], start=1)
    ]

    # 5. Time spent per weekday
    hours_by_weekday = {name: 0.0 for name in WEEKDAY_NAMES}
    cutoff = today - timedelta(days=7 if period == "7d" else 28)
    for r in progress_rows:
        rec_date = r.recorded_date or today
        if period != "all" and rec_date < cutoff:
            continue
        day_name = WEEKDAY_NAMES[rec_date.weekday()]
        hours_by_weekday[day_name] = round(
            hours_by_weekday[day_name] + (r.study_minutes or 0) / 60.0, 2
        )
    if plan:
        for t in plan.tasks:
            if t.done:
                day_name = WEEKDAY_NAMES[today.weekday()]
                hours_by_weekday[day_name] = round(hours_by_weekday[day_name] + t.hours, 2)

    total_hours = round(sum(hours_by_weekday.values()), 1)
    best_day = (
        max(hours_by_weekday.items(), key=lambda kv: kv[1])[0]
        if total_hours > 0
        else "None yet"
    )
    time_days = [
        {
            "day": name,
            "hours": hours_by_weekday[name],
            "isBest": total_hours > 0 and name == best_day,
        }
        for name in WEEKDAY_NAMES
    ]

    # 6. Confidence vs actual performance per topic
    conf_topics = []
    for r in progress_rows:
        if r.confidence_pct is not None and r.actual_score_pct is not None:
            conf_topics.append(
                {
                    "topic": r.topic[:18],
                    "confidence": r.confidence_pct,
                    "actual": r.actual_score_pct,
                }
            )
    conf_topics = conf_topics[:5]

    callout = "Complete a check or viva question to measure confidence calibration."
    if conf_topics:
        biggest_gap = max(conf_topics, key=lambda c: c["confidence"] - c["actual"])
        gap = biggest_gap["confidence"] - biggest_gap["actual"]
        if gap >= 15:
            callout = (
                f"Overconfident on {biggest_gap['topic']}: "
                f"{biggest_gap['confidence']}% sure, {biggest_gap['actual']}% actual."
            )
        else:
            callout = "Confidence is well calibrated with actual scores."

    # 7. Actionable recommendations grounded in real data
    recommendations: list[str] = []
    focus_next: list[str] = []
    if not has_data:
        recommendations.append(
            "Start with Learn checks, Study Plan tasks, or Voice Viva to build real mastery tracking."
        )
    else:
        if forgotten_rows:
            top_f = forgotten_rows[0].topic
            focus_next.append(top_f)
            recommendations.append(
                f"Review '{top_f}' today (missed {forgotten_rows[0].forgotten_count} time(s))."
            )
        if conf_topics:
            gap_item = max(conf_topics, key=lambda c: c["confidence"] - c["actual"])
            if gap_item["confidence"] - gap_item["actual"] >= 15 and gap_item["topic"] not in focus_next:
                focus_next.append(gap_item["topic"])
                recommendations.append(
                    f"Practice '{gap_item['topic']}' under timed conditions to close the confidence gap."
                )
        if plan and readiness["planCompletionPct"] < 50:
            recommendations.append("Complete today's scheduled study tasks to raise your readiness score.")

    return {
        "session_id": session.id,
        "has_sufficient_data": has_data,
        "readiness": readiness,
        "topicsMastered": topics_mastered,
        "totalTopicsCount": total_topics_count,
        "repeatedlyForgotten": repeatedly_forgotten,
        "mistakes": {
            "total": sum(error_counts.values()),
            "mostRepeated": most_repeated_concept,
            "byType": by_type,
        },
        "quizPerformance": quiz_perf,
        "timeSpent": {
            "totalHours": total_hours,
            "bestDay": best_day,
            "days": time_days,
        },
        "confidenceVsPerformance": {
            "callout": callout,
            "topics": conf_topics,
        },
        "recommendations": recommendations,
        "focusNext": focus_next,
    }
