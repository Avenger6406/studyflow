"""Bridges the database and the pure planning domain."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from studyflow import models as m
from studyflow import schemas as s
from studyflow.domain import reminders
from studyflow.domain.calibration import BayesianPace, PaceEstimate, PaceSample
from studyflow.domain.forecast import forecast
from studyflow.domain.planner import DayPlan, SemesterWindow, Target, plan_day
from studyflow.domain.types import Capacity, Chapter, ChapterStatus, Course, Event, EventKind
from studyflow.services.context import AppContext

# Course colours: eight hues in a fixed order, checked for colour-blind separation
# between neighbouring lanes (worst adjacent CVD delta E 9.3 light, 10.3 dark). The
# web client swaps each for a lighter step in dark mode. Every lane and chip also
# carries the course code, so colour is never the only cue.
PALETTE = [
    "#02948C",  # teal
    "#DA7134",  # orange
    "#7D5ABC",  # violet
    "#669014",  # olive
    "#C95A8C",  # pink
    "#058AC2",  # sky
    "#C89509",  # gold
    "#8C3F91",  # plum
]

ESTIMATOR = BayesianPace()


def window(semester: m.Semester) -> SemesterWindow:
    return SemesterWindow(semester.start_date, semester.end_date)


def capacity_of(semester: m.Semester) -> Capacity:
    overrides = {date.fromisoformat(k): int(v) for k, v in (semester.capacity_overrides or {}).items()}
    return Capacity(tuple(semester.weekday_minutes), overrides)  # type: ignore[arg-type]


def to_domain(semester: m.Semester) -> tuple[list[Course], list[Chapter], list[Event]]:
    courses = [Course(c.id, c.code, c.name) for c in semester.courses]
    chapters = [
        Chapter(
            id=ch.id,
            course_id=c.id,
            order=ch.order,
            title=ch.title,
            baseline_minutes=ch.baseline_minutes,
            remaining_baseline=ch.remaining_baseline,
            status=ChapterStatus(ch.status),
            delay_count=ch.delay_count,
            postponed_until=ch.postponed_until,
        )
        for c in semester.courses
        for ch in c.chapters
    ]
    events = [
        Event(
            id=e.id,
            course_id=e.course_id,
            kind=EventKind(e.kind),
            title=e.title,
            due=e.due_date,
            covers_through_order=e.covers_through_order,
            weight_percent=e.weight_percent,
            done=e.done,
        )
        for e in semester.events
    ]
    return courses, chapters, events


def pace_samples(db: Session, user_id: str) -> list[PaceSample]:
    rows = db.execute(
        select(m.StudySession.course_id, m.StudySession.pace_ratio, m.StudySession.baseline_credit)
        .where(m.StudySession.user_id == user_id, m.StudySession.pace_ratio.is_not(None))
        .order_by(m.StudySession.ended_at)
    ).all()
    return [
        PaceSample(cid, float(ratio or 1.0), float(credit), i) for i, (cid, ratio, credit) in enumerate(rows)
    ]


def pace_estimates(db: Session, user_id: str, course_ids: Sequence[str]) -> dict[str, PaceEstimate]:
    samples = pace_samples(db, user_id)
    return {cid: ESTIMATOR.estimate(cid, samples) for cid in course_ids}


def sessions_on(db: Session, user_id: str, day: date) -> list[m.StudySession]:
    return list(
        db.scalars(
            select(m.StudySession)
            .where(m.StudySession.user_id == user_id, m.StudySession.local_date == day)
            .order_by(m.StudySession.started_at)
        )
    )


def compute_plan(
    ctx: AppContext, db: Session, user: m.User, semester: m.Semester, today: date | None = None
) -> tuple[DayPlan, dict[str, PaceEstimate], list[m.StudySession]]:
    today = today or ctx.today_in(semester.timezone)
    courses, chapters, events = to_domain(semester)
    estimates = pace_estimates(db, user.id, [c.id for c in courses])
    pace = {cid: est.factor for cid, est in estimates.items()}
    todays = sessions_on(db, user.id, today)
    finished = [x for x in todays if x.ended_at is not None]
    studied = round(sum(x.actual_minutes or 0.0 for x in finished))
    done_today: dict[str, float] = {}
    for x in finished:
        done_today[x.course_id] = done_today.get(x.course_id, 0.0) + (x.actual_minutes or 0.0)
    plan = plan_day(
        today=today,
        semester=window(semester),
        courses=courses,
        chapters=chapters,
        events=events,
        capacity=capacity_of(semester),
        pace=pace,
        studied_today=studied,
        done_today=done_today,
    )
    return plan, estimates, todays


def close_past_days(db: Session, user: m.User, today: date) -> None:
    """SRS 4.2 step 6: required items left untouched at the end of a day count as delayed."""
    open_snapshots = db.scalars(
        select(m.PlanSnapshot).where(
            m.PlanSnapshot.user_id == user.id, m.PlanSnapshot.closed.is_(False), m.PlanSnapshot.day < today
        )
    ).all()
    for snap in open_snapshots:
        worked = {x.chapter_id for x in sessions_on(db, user.id, snap.day)}
        for item in snap.items:
            if item.get("kind") != "required" or item["chapter_id"] in worked:
                continue
            chapter = db.get(m.Chapter, item["chapter_id"])
            if chapter is None or chapter.status != ChapterStatus.PENDING.value:
                continue
            if chapter.postponed_until is not None and chapter.postponed_until > snap.day:
                continue  # postponed explicitly that day: already counted
            chapter.delay_count += 1
        snap.closed = True
    if open_snapshots:
        db.commit()


def remember_plan(db: Session, user: m.User, plan: DayPlan) -> None:
    snap = db.scalar(
        select(m.PlanSnapshot).where(m.PlanSnapshot.user_id == user.id, m.PlanSnapshot.day == plan.day)
    )
    items = [
        {"chapter_id": i.chapter_id, "course_id": i.course_id, "minutes": i.minutes, "kind": i.kind.value}
        for i in plan.items
    ]
    if snap is None:
        db.add(
            m.PlanSnapshot(user_id=user.id, day=plan.day, required_minutes=plan.required_minutes, items=items)
        )
        db.commit()


def target_out(target: Target | None) -> s.TargetOut | None:
    if target is None:
        return None
    return s.TargetOut(event_id=target.event_id, title=target.title, due=target.due, target=target.target)


def event_out(event: m.Event, today: date) -> s.EventOut:
    domain_event = Event(
        event.id,
        event.course_id,
        EventKind(event.kind),
        event.title,
        event.due_date,
        event.covers_through_order,
        event.weight_percent,
        event.done,
    )
    return s.EventOut(
        id=event.id,
        course_id=event.course_id,
        kind=EventKind(event.kind),
        title=event.title,
        due_date=event.due_date,
        covers_through_order=event.covers_through_order,
        weight_percent=event.weight_percent,
        done=event.done,
        is_milestone=domain_event.is_milestone,
        urgency=reminders.urgency(domain_event, today).value,
        days_left=(event.due_date - today).days,
    )


def session_out(x: m.StudySession) -> s.SessionOut:
    return s.SessionOut.model_validate(x)


def today_view(ctx: AppContext, db: Session, user: m.User, semester: m.Semester) -> s.TodayOut:
    today = ctx.today_in(semester.timezone)
    close_past_days(db, user, today)
    plan, _, todays = compute_plan(ctx, db, user, semester, today)
    remember_plan(db, user, plan)

    chapters = {ch.id: ch for c in semester.courses for ch in c.chapters}
    courses = {c.id: c for c in semester.courses}
    items = []
    for item in plan.items:
        ch = chapters[item.chapter_id]
        course = courses[item.course_id]
        items.append(
            s.PlanItemOut(
                chapter_id=ch.id,
                chapter_title=ch.title,
                chapter_order=ch.order,
                chapter_progress=_progress(ch),
                course_id=course.id,
                course_code=course.code,
                course_color=course.color,
                minutes=item.minutes,
                finishes_chapter=item.finishes_chapter,
                kind=item.kind.value,
                reason=item.reason,
                target_event_id=item.target_event_id,
                delay_count=ch.delay_count,
            )
        )
    paces = [
        s.CoursePaceOut(
            course_id=p.course_id,
            course_code=courses[p.course_id].code,
            remaining_minutes=round(p.remaining_minutes, 1),
            share=round(p.share, 4) if p.share != float("inf") else 99.0,
            minutes_per_day=round(p.minutes_per_day, 1),
            status=p.status.value,
            binding=target_out(p.binding),
        )
        for p in plan.paces
    ]
    overload = None
    if plan.overload is not None:
        overload = s.OverloadOut(
            needed_per_day=round(plan.overload.needed_per_day, 1),
            available_per_day=round(plan.overload.available_per_day, 1),
            course_code=courses[plan.overload.course_id].code if plan.overload.course_id else None,
            target=target_out(plan.overload.target),
        )
    events = sorted(semester.events, key=lambda e: e.due_date)
    reminder_events = [
        event_out(e, today)
        for e in events
        if not e.done and EventKind(e.kind) not in _MILESTONES and e.due_date >= today - timedelta(days=7)
    ]
    upcoming = [event_out(e, today) for e in events if not e.done and e.due_date >= today][:8]
    active = next((x for x in todays if x.ended_at is None), None)
    if active is None:
        active = db.scalar(
            select(m.StudySession).where(m.StudySession.user_id == user.id, m.StudySession.ended_at.is_(None))
        )
    total_days = max(1, (semester.end_date - semester.start_date).days)
    elapsed = min(total_days, max(0, (today - semester.start_date).days))
    return s.TodayOut(
        day=today,
        capacity=plan.capacity,
        available=plan.available,
        studied_minutes=round(sum(x.actual_minutes or 0 for x in todays if x.ended_at is not None)),
        load=round(plan.load, 4) if plan.load != float("inf") else 99.0,
        items=items,
        paces=paces,
        overload=overload,
        reminders=sorted(reminder_events, key=lambda e: e.days_left),
        upcoming=upcoming,
        active_session=session_out(active) if active else None,
        completed_today=[session_out(x) for x in todays if x.ended_at is not None],
        semester_progress=round(elapsed / total_days, 4),
        week_of_semester=min(elapsed // 7 + 1, total_days // 7 + 1),
        weeks_in_semester=total_days // 7 + 1,
    )


_MILESTONES = {EventKind.QUIZ, EventKind.PROGRESS_TEST, EventKind.PRACTICAL_EXAM, EventKind.FINAL_EXAM}


def _progress(ch: m.Chapter) -> float:
    if ch.status == ChapterStatus.COMPLETED.value:
        return 1.0
    if ch.baseline_minutes <= 0:
        return 0.0
    return round(max(0.0, min(1.0, 1 - ch.remaining_baseline / ch.baseline_minutes)), 3)


def chapter_progress(ch: m.Chapter) -> float:
    return _progress(ch)


def forecast_view(ctx: AppContext, db: Session, user: m.User, semester: m.Semester) -> list[s.ForecastDayOut]:
    today = ctx.today_in(semester.timezone)
    courses, chapters, events = to_domain(semester)
    estimates = pace_estimates(db, user.id, [c.id for c in courses])
    days = forecast(
        today=today,
        semester=window(semester),
        courses=courses,
        chapters=chapters,
        events=events,
        capacity=capacity_of(semester),
        pace={cid: e.factor for cid, e in estimates.items()},
    )
    return [
        s.ForecastDayOut(
            day=d.day,
            capacity=d.capacity,
            required=d.required,
            ahead=d.ahead,
            load=round(min(d.load, 99.0), 4),
            by_course=dict(d.by_course),
        )
        for d in days
    ]
