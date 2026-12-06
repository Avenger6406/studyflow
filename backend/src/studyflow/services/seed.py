"""Seed data: the starter course catalog and the self-contained demo account.

The catalog entries are *sample* course structures written for this project
(source = "sample"), not copies of official syllabi; students confirm or
replace them with their own import.
"""

from __future__ import annotations

import json
import random
import secrets
from datetime import date, datetime, time, timedelta
from importlib import resources
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from studyflow import models as m
from studyflow import schemas as s
from studyflow.domain.types import ChapterStatus
from studyflow.security.passwords import hash_password
from studyflow.services.context import AppContext
from studyflow.services.courses import catalog_entry_to_course, content_hash, create_course, ensure_scale


def seed_catalog(db: Session) -> int:
    raw = json.loads(
        resources.files("studyflow.data").joinpath("catalog_seed.json").read_text(encoding="utf-8")
    )
    added = 0
    for item in raw:
        course = s.CourseIn.model_validate(item)
        digest = content_hash(course)
        if db.scalar(select(m.CatalogEntry).where(m.CatalogEntry.content_hash == digest)):
            continue
        db.add(
            m.CatalogEntry(
                code=course.code,
                name=course.name,
                self_study_hours=course.self_study_hours,
                chapters=[{"title": ch.title, "weight": ch.weight} for ch in course.chapters],
                assessments=[
                    {
                        "kind": a.kind.value,
                        "title": a.title,
                        "weight_percent": a.weight_percent,
                        "covers_through_chapter": a.covers_through_chapter,
                    }
                    for a in course.assessments
                ],
                content_hash=digest,
                source="sample",
                confirmations=0,
            )
        )
        added += 1
    db.commit()
    return added


# Demo semester: 14 weeks, today is in week 10. The history is produced by simulating a student
# (hidden true paces below) following this very planner since day one.
DEMO_TRUE_PACE = {"PRP201c": 0.8, "SWT301": 1.35, "WDU203c": 1.0, "SSG105": 0.75}
DEMO_WEEKDAY_MINUTES = [120, 120, 90, 120, 100, 180, 60]
# (course, kind, title, week, weekday, covers_through_chapter)
DEMO_EVENTS = [
    ("PRP201c", "progress_test", "Progress Test 1", 4, 2, 4),
    ("PRP201c", "assignment", "Assignment", 6, 4, None),
    ("PRP201c", "progress_test", "Progress Test 2", 8, 2, 7),
    ("PRP201c", "practical_exam", "Practical Exam", 12, 5, 10),
    ("PRP201c", "final_exam", "Final Exam", 14, 1, None),
    ("SWT301", "progress_test", "Progress Test 1", 5, 3, 3),
    ("SWT301", "progress_test", "Progress Test 2", 9, 3, 6),
    ("SWT301", "practical_exam", "Practical Exam", 12, 3, 8),
    ("SWT301", "final_exam", "Final Exam", 14, 3, None),
    ("WDU203c", "project", "Design project", 11, 4, None),
    ("WDU203c", "final_exam", "Final Exam", 14, 4, None),
    ("SSG105", "progress_test", "Progress Test", 6, 1, 4),
    ("SSG105", "final_exam", "Final Exam", 13, 5, None),
]


def create_demo_user(ctx: AppContext, db: Session) -> m.User:
    from studyflow.domain.calibration import BayesianPace
    from studyflow.domain.planner import plan_day
    from studyflow.domain.simulation import StudentModel, simulate
    from studyflow.services.courses import add_assessments
    from studyflow.services.planning import capacity_of, to_domain, window

    seed = ctx.settings.demo_seed if ctx.settings.demo_seed is not None else secrets.randbits(32)
    rng = random.Random(seed)  # noqa: S311 - demo data, not security
    user = m.User(
        email=f"demo-{secrets.token_hex(6)}@demo.studyflow.invalid",
        display_name="Demo Student",
        password_hash=hash_password(secrets.token_urlsafe(24)),  # nobody knows it: demo sign-in only
        is_demo=True,
    )
    db.add(user)
    db.flush()

    tz = "Asia/Ho_Chi_Minh"
    today = ctx.today_in(tz)
    start = today - timedelta(days=today.weekday() + 9 * 7)  # Monday of week 1; today is in week 10
    semester = m.Semester(
        user_id=user.id,
        name="Fall 2026 (demo)",
        start_date=start,
        end_date=start + timedelta(days=14 * 7 - 1),
        timezone=tz,
        weekday_minutes=DEMO_WEEKDAY_MINUTES,
        capacity_overrides={},
        onboarded=False,
    )
    db.add(semester)
    db.flush()

    entries = {e.code: e for e in db.scalars(select(m.CatalogEntry).where(m.CatalogEntry.source == "sample"))}
    incoming = [catalog_entry_to_course(entries[code]) for code in DEMO_TRUE_PACE if code in entries]
    dated = {
        data.code: [
            s.AssessmentIn(
                kind=kind,
                title=title,
                due_date=start + timedelta(days=(week - 1) * 7 + weekday),
                weight_percent=next((a.weight_percent for a in data.assessments if a.title == title), None),
                covers_through_chapter=covers,
            )
            for code, kind, title, week, weekday, covers in DEMO_EVENTS
            if code == data.code
        ]
        for data in incoming
    }
    # Size the semester as it was planned on day one, with every exam known.
    with_dates = [data.model_copy(update={"assessments": dated[data.code]}) for data in incoming]
    scale = ensure_scale(ctx, semester, with_dates, as_of=start)
    for data in incoming:
        course, _ = create_course(db, semester, data, scale, catalog_entry_id=entries[data.code].id)
        add_assessments(semester, course, dated[data.code])
    semester.events.append(
        m.Event(
            course_id=None,
            kind="report",
            title="SWP391 iteration 3 report",
            due_date=today + timedelta(days=2),
        )
    )
    semester.events.append(
        m.Event(
            course_id=None,
            kind="project",
            title="SWP391 final project defence",
            due_date=today + timedelta(days=9),
        )
    )
    group_talk = next(c for c in semester.courses if c.code == "SSG105")
    semester.events.append(
        m.Event(
            course_id=group_talk.id,
            kind="presentation",
            title="Group presentation",
            due_date=today + timedelta(days=3),
        )
    )
    db.flush()

    courses, chapters, events = to_domain(semester)
    result = simulate(
        semester=window(semester),
        courses=courses,
        chapters=chapters,
        events=events,
        capacity=capacity_of(semester),
        student=StudentModel(
            true_pace={c.id: DEMO_TRUE_PACE[c.code] for c in semester.courses},
            adherence=0.82,
            ahead_rate=0.15,
            missed_day_rate=0.1,
            forgot_timer_rate=0.03,
        ),
        planner=plan_day,
        estimator=BayesianPace(),
        rng=rng,
        start=start,
        end=today - timedelta(days=1),
    )
    by_id = {ch.id: ch for c in semester.courses for ch in c.chapters}
    for final in result.chapters:
        row = by_id[final.id]
        row.remaining_baseline = round(final.remaining_baseline, 2)
        if final.remaining_baseline <= 0.5:
            row.status = ChapterStatus.COMPLETED.value
            row.remaining_baseline = 0.0
    zone = ZoneInfo(tz)
    clock_by_day: dict[date, datetime] = {}
    for x in result.sessions:
        began = clock_by_day.get(x.day) or datetime.combine(x.day, time(rng.choice([8, 14, 19, 20])), zone)
        ended = began + timedelta(minutes=x.recorded_minutes)
        clock_by_day[x.day] = ended + timedelta(minutes=rng.choice([10, 20, 45, 90]))
        if x.finished_chapter:
            by_id[x.chapter_id].completed_at = ended
        db.add(
            m.StudySession(
                user_id=user.id,
                course_id=x.course_id,
                chapter_id=x.chapter_id,
                started_at=began,
                ended_at=ended,
                local_date=x.day,
                planned_minutes=x.planned_minutes,
                planned_baseline=round(x.baseline_credit, 2),
                actual_minutes=round(x.recorded_minutes, 2),
                outcome="finish_chapter" if x.finished_chapter else "finish_part",
                baseline_credit=round(x.baseline_credit, 2),
                pace_ratio=round(x.recorded_minutes / x.baseline_credit, 4)
                if x.baseline_credit >= 5
                else None,
            )
        )
    for day, plan in result.plans.items():
        db.add(
            m.PlanSnapshot(
                user_id=user.id,
                day=day,
                required_minutes=plan.required_minutes,
                closed=True,
                items=[
                    {
                        "chapter_id": i.chapter_id,
                        "course_id": i.course_id,
                        "minutes": i.minutes,
                        "kind": i.kind.value,
                    }
                    for i in plan.items
                ],
            )
        )
    for event in semester.events:
        if event.due_date < today:
            event.done = True
    semester.onboarded = True
    db.commit()
    return user
