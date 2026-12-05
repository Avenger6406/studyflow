"""Study sessions: Start / End / Postpone / Skip, and the pace samples they produce."""

from __future__ import annotations

from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from studyflow import models as m
from studyflow.domain.task_state import Action, InvalidTransition, next_status
from studyflow.domain.types import ChapterStatus
from studyflow.services.context import AppContext
from studyflow.services.planning import pace_estimates
from studyflow.timeutil import aware

#: Sessions shorter than this, or covering less baseline work, say little about pace.
MIN_SAMPLE_MINUTES = 3.0
MIN_SAMPLE_BASELINE = 5.0


def _chapter_for_user(db: Session, user: m.User, chapter_id: str) -> m.Chapter:
    chapter = db.get(m.Chapter, chapter_id)
    if chapter is None or chapter.course.semester.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chapter not found.")
    return chapter


def _transition(chapter: m.Chapter, action: Action) -> None:
    try:
        chapter.status = next_status(ChapterStatus(chapter.status), action).value
    except InvalidTransition as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


def active_session(db: Session, user: m.User) -> m.StudySession | None:
    return db.scalar(
        select(m.StudySession).where(m.StudySession.user_id == user.id, m.StudySession.ended_at.is_(None))
    )


def start(
    ctx: AppContext, db: Session, user: m.User, chapter_id: str, planned_minutes: int
) -> m.StudySession:
    if active_session(db, user) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Finish or cancel the session that is running first.")
    chapter = _chapter_for_user(db, user, chapter_id)
    _transition(chapter, Action.START)
    semester = chapter.course.semester
    factor = pace_estimates(db, user.id, [chapter.course_id])[chapter.course_id].factor
    planned_baseline = min(chapter.remaining_baseline, planned_minutes / factor)
    session = m.StudySession(
        user_id=user.id,
        course_id=chapter.course_id,
        chapter_id=chapter.id,
        started_at=ctx.now(),
        local_date=ctx.today_in(semester.timezone),
        planned_minutes=planned_minutes,
        planned_baseline=planned_baseline,
    )
    chapter.postponed_until = None
    db.add(session)
    db.commit()
    return session


def _owned_session(db: Session, user: m.User, session_id: str) -> m.StudySession:
    session = db.get(m.StudySession, session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found.")
    if session.ended_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This session has already ended.")
    return session


def finish(
    ctx: AppContext, db: Session, user: m.User, session_id: str, outcome: str, actual_override: float | None
) -> m.StudySession:
    session = _owned_session(db, user, session_id)
    chapter = _chapter_for_user(db, user, session.chapter_id)
    now = ctx.now()
    elapsed = max(0.0, (now - aware(session.started_at)).total_seconds() / 60)
    # A correction can only shorten the session (forgotten timer), never inflate it.
    actual = min(elapsed, actual_override) if actual_override is not None else elapsed

    if outcome == "finish_part" and session.planned_baseline >= chapter.remaining_baseline - 0.5:
        outcome = "finish_chapter"  # today's part was the rest of the chapter

    if outcome == "finish_chapter":
        credit = chapter.remaining_baseline
        _transition(chapter, Action.FINISH_CHAPTER)
        chapter.remaining_baseline = 0.0
        chapter.completed_at = now
        ratio = actual / credit if credit >= MIN_SAMPLE_BASELINE and actual >= MIN_SAMPLE_MINUTES else None
    elif outcome == "finish_part":
        credit = min(session.planned_baseline, max(0.0, chapter.remaining_baseline - 1.0))
        _transition(chapter, Action.FINISH_PART)
        chapter.remaining_baseline -= credit
        ratio = actual / credit if credit >= MIN_SAMPLE_BASELINE and actual >= MIN_SAMPLE_MINUTES else None
    elif outcome == "stop":
        factor = pace_estimates(db, user.id, [chapter.course_id])[chapter.course_id].factor
        # Unknown progress: estimate it from the time spent, never close the chapter, no pace sample.
        credit = min(actual / factor, chapter.remaining_baseline * 0.9)
        _transition(chapter, Action.STOP)
        chapter.remaining_baseline -= credit
        ratio = None
    else:  # pragma: no cover - validated by the schema
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown outcome.")

    session.ended_at = now
    session.actual_minutes = round(actual, 2)
    session.outcome = outcome
    session.baseline_credit = round(credit, 2)
    session.pace_ratio = round(ratio, 4) if ratio is not None else None
    db.commit()
    return session


def cancel(db: Session, user: m.User, session_id: str) -> None:
    session = _owned_session(db, user, session_id)
    chapter = _chapter_for_user(db, user, session.chapter_id)
    _transition(chapter, Action.CANCEL)
    db.delete(session)
    db.commit()


def postpone(ctx: AppContext, db: Session, user: m.User, chapter_id: str, days: int) -> m.Chapter:
    chapter = _chapter_for_user(db, user, chapter_id)
    _transition(chapter, Action.POSTPONE)
    today = ctx.today_in(chapter.course.semester.timezone)
    chapter.postponed_until = today + timedelta(days=days)
    chapter.delay_count += 1
    db.commit()
    return chapter


def skip(db: Session, user: m.User, chapter_id: str) -> m.Chapter:
    chapter = _chapter_for_user(db, user, chapter_id)
    _transition(chapter, Action.SKIP)
    db.commit()
    return chapter


def restore(db: Session, user: m.User, chapter_id: str) -> m.Chapter:
    chapter = _chapter_for_user(db, user, chapter_id)
    _transition(chapter, Action.RESTORE)
    db.commit()
    return chapter


def reopen(db: Session, user: m.User, chapter_id: str) -> m.Chapter:
    chapter = _chapter_for_user(db, user, chapter_id)
    _transition(chapter, Action.REOPEN)
    chapter.remaining_baseline = max(chapter.baseline_minutes * 0.25, 5.0)
    chapter.completed_at = None
    db.commit()
    return chapter


def complete_without_session(ctx: AppContext, db: Session, user: m.User, chapter_id: str) -> m.Chapter:
    """'I already studied this' (e.g. during onboarding mid-semester). No pace sample."""
    chapter = _chapter_for_user(db, user, chapter_id)
    if chapter.status == ChapterStatus.COMPLETED.value:
        return chapter
    if chapter.status == ChapterStatus.SKIPPED.value:
        _transition(chapter, Action.RESTORE)
    _transition(chapter, Action.START)
    _transition(chapter, Action.FINISH_CHAPTER)
    chapter.remaining_baseline = 0.0
    chapter.completed_at = ctx.now()
    db.commit()
    return chapter
