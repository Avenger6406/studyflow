"""Learning insights (SRS UC08, UC11, UC13): statistics come from finished sessions only."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from studyflow import models as m
from studyflow import schemas as s
from studyflow.domain.types import ChapterStatus
from studyflow.services.context import AppContext
from studyflow.services.planning import pace_estimates, session_out


def insights(
    ctx: AppContext, db: Session, user: m.User, semester: m.Semester, days: int = 28
) -> s.InsightsOut:
    today = ctx.today_in(semester.timezone)
    sessions = list(
        db.scalars(
            select(m.StudySession)
            .where(m.StudySession.user_id == user.id, m.StudySession.ended_at.is_not(None))
            .order_by(m.StudySession.started_at.desc())
        )
    )
    snapshots = {
        snap.day: snap for snap in db.scalars(select(m.PlanSnapshot).where(m.PlanSnapshot.user_id == user.id))
    }
    by_day: dict[date, float] = {}
    for x in sessions:
        by_day[x.local_date] = by_day.get(x.local_date, 0.0) + (x.actual_minutes or 0.0)

    start = today - timedelta(days=days - 1)
    daily = [
        s.DailyMinutes(
            day=d,
            minutes=round(by_day.get(d, 0.0), 1),
            planned=snapshots[d].required_minutes if d in snapshots else 0,
        )
        for d in (start + timedelta(days=i) for i in range(days))
    ]
    week_start = today - timedelta(days=today.weekday())
    this_week = sum(v for d, v in by_day.items() if week_start <= d <= today)

    streak = 0
    cursor = today if by_day.get(today) else today - timedelta(days=1)
    while by_day.get(cursor, 0) > 0:
        streak += 1
        cursor -= timedelta(days=1)

    # Adherence: share of the required minutes asked for on past days that were actually studied.
    past = [d for d in snapshots if d < today and snapshots[d].required_minutes > 0]
    adherence = None
    if past:
        asked = sum(snapshots[d].required_minutes for d in past)
        done = sum(min(by_day.get(d, 0.0), snapshots[d].required_minutes) for d in past)
        adherence = round(done / asked, 3) if asked else None

    chapters = [ch for c in semester.courses for ch in c.chapters if ch.status != ChapterStatus.SKIPPED.value]
    done_chapters = sum(1 for ch in chapters if ch.status == ChapterStatus.COMPLETED.value)
    estimates = pace_estimates(db, user.id, [c.id for c in semester.courses])
    per_course = []
    for c in semester.courses:
        mine = [ch for ch in c.chapters if ch.status != ChapterStatus.SKIPPED.value]
        est = estimates[c.id]
        per_course.append(
            s.CourseInsight(
                course_id=c.id,
                code=c.code,
                color=c.color,
                minutes=round(sum(x.actual_minutes or 0.0 for x in sessions if x.course_id == c.id), 1),
                chapters_done=sum(1 for ch in mine if ch.status == ChapterStatus.COMPLETED.value),
                chapters_total=len(mine),
                pace_factor=round(est.factor, 3),
                pace_low=round(est.low, 3),
                pace_high=round(est.high, 3),
                pace_samples=est.samples,
            )
        )
    study_days = len([d for d, v in by_day.items() if v > 0])
    total = sum(by_day.values())
    return s.InsightsOut(
        total_minutes=round(total, 1),
        minutes_this_week=round(this_week, 1),
        sessions=len(sessions),
        chapters_done=done_chapters,
        chapters_total=len(chapters),
        completion_rate=round(done_chapters / len(chapters), 3) if chapters else 0.0,
        average_per_study_day=round(total / study_days, 1) if study_days else 0.0,
        streak_days=streak,
        adherence=adherence,
        daily=daily,
        courses=per_course,
        history=[session_out(x) for x in sessions[:200]],
    )


def studied_by_day(ctx: AppContext, db: Session, user: m.User, semester: m.Semester) -> list[s.StudiedDayOut]:
    """What the student actually studied, per course and day, from the first day of the semester to today.

    The pace strip draws this behind the plan, so the past shows real work and the future the plan."""
    today = ctx.today_in(semester.timezone)
    rows = db.execute(
        select(m.StudySession.local_date, m.StudySession.course_id, func.sum(m.StudySession.actual_minutes))
        .where(
            m.StudySession.user_id == user.id,
            m.StudySession.ended_at.is_not(None),
            m.StudySession.local_date >= semester.start_date,
            m.StudySession.local_date <= today,
        )
        .group_by(m.StudySession.local_date, m.StudySession.course_id)
        .order_by(m.StudySession.local_date)
    ).all()
    days: dict[date, dict[str, float]] = {}
    for day, course_id, minutes in rows:
        if minutes:
            days.setdefault(day, {})[course_id] = round(float(minutes), 1)
    return [s.StudiedDayOut(day=d, by_course=v) for d, v in days.items()]
