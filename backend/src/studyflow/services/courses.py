"""Creating courses (from an import, the catalog or by hand) and reading them back."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from studyflow import models as m
from studyflow import schemas as s
from studyflow.domain.calibration import PaceEstimate
from studyflow.domain.types import MILESTONE_KINDS, Chapter, ChapterStatus, Course, Event, EventKind
from studyflow.domain.workload import FALLBACK_SELF_STUDY_HOURS, chapter_baselines, fit_scale
from studyflow.services.context import AppContext
from studyflow.services.planning import PALETTE, capacity_of, chapter_progress, pace_estimates, window


def _next_color(semester: m.Semester) -> str:
    used = {c.color for c in semester.courses}
    for color in PALETTE:
        if color not in used:
            return color
    return PALETTE[len(semester.courses) % len(PALETTE)]


def ensure_scale(
    ctx: AppContext, semester: m.Semester, incoming: Sequence[s.CourseIn], as_of: date | None = None
) -> float:
    """Fit the semester's syllabus hours to the student's time (see domain/workload.py).

    While the semester is being set up, the fit is redone every time a course is
    added and existing chapters are rescaled (no study history exists yet). After
    setup the scale is frozen: a course added later makes the semester genuinely
    heavier, and earlier pace samples keep their meaning.
    """
    if semester.onboarded and semester.courses:
        return semester.baseline_scale
    today = as_of or max(semester.start_date, ctx.today_in(semester.timezone))
    courses: list[Course] = []
    chapters: list[Chapter] = []
    events: list[Event] = []
    for c in semester.courses:
        courses.append(Course(c.id, c.code, c.name))
        minutes = chapter_baselines(c.self_study_hours * 60, [ch.weight for ch in c.chapters])
        for ch, full in zip(c.chapters, minutes, strict=True):
            left = ch.remaining_baseline / ch.baseline_minutes if ch.baseline_minutes else 1.0
            chapters.append(
                Chapter(ch.id, c.id, ch.order, ch.title, full, full * left, ChapterStatus(ch.status))
            )
    for e in semester.events:
        events.append(
            Event(
                e.id,
                e.course_id,
                EventKind(e.kind),
                e.title,
                e.due_date,
                e.covers_through_order,
                e.weight_percent,
                e.done,
            )
        )
    for k, data in enumerate(incoming):
        cid = f"incoming-{k}"
        courses.append(Course(cid, data.code, data.name))
        hours = data.self_study_hours or FALLBACK_SELF_STUDY_HOURS
        minutes = chapter_baselines(hours * 60, [ch.weight for ch in data.chapters])
        chapters.extend(
            Chapter(f"{cid}-{i}", cid, i, ch.title, mn, mn)
            for i, (ch, mn) in enumerate(zip(data.chapters, minutes, strict=True), start=1)
        )
        events.extend(
            Event(f"{cid}-e{j}", cid, a.kind, a.title, a.due_date, a.covers_through_chapter)
            for j, a in enumerate(data.assessments)
            if a.due_date is not None
        )
    scale = round(
        fit_scale(
            today=today,
            semester=window(semester),
            courses=courses,
            chapters=chapters,
            events=events,
            capacity=capacity_of(semester),
        ),
        4,
    )
    if scale != semester.baseline_scale:
        for course in semester.courses:
            _rescale(course, scale)
    semester.baseline_scale = scale
    return scale


def _rescale(course: m.Course, scale: float) -> None:
    minutes = chapter_baselines(course.self_study_hours * 60 * scale, [ch.weight for ch in course.chapters])
    for chapter, baseline in zip(course.chapters, minutes, strict=True):
        left = chapter.remaining_baseline / chapter.baseline_minutes if chapter.baseline_minutes else 1.0
        chapter.baseline_minutes = round(baseline, 2)
        chapter.remaining_baseline = round(baseline * left, 2)


def create_course(
    db: Session, semester: m.Semester, data: s.CourseIn, scale: float, catalog_entry_id: str | None = None
) -> tuple[m.Course, int]:
    if any(c.code == data.code for c in semester.courses):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{data.code} is already in your semester.")
    hours = data.self_study_hours or FALLBACK_SELF_STUDY_HOURS
    course = m.Course(
        code=data.code,
        name=data.name or data.code,
        color=_next_color(semester),
        self_study_hours=hours,
        catalog_entry_id=catalog_entry_id,
        assessment_template=[],
    )
    minutes = chapter_baselines(hours * 60 * scale, [ch.weight for ch in data.chapters])
    for order, (chapter, baseline) in enumerate(zip(data.chapters, minutes, strict=True), start=1):
        course.chapters.append(
            m.Chapter(
                order=order,
                title=chapter.title,
                weight=chapter.weight,
                baseline_minutes=round(baseline, 2),
                remaining_baseline=round(baseline, 2),
                status=ChapterStatus.PENDING.value,
            )
        )
    semester.courses.append(course)
    db.flush()
    created = add_assessments(semester, course, data.assessments)
    return course, created


def add_assessments(semester: m.Semester, course: m.Course, assessments: Sequence[s.AssessmentIn]) -> int:
    """Dated assessments become events; undated ones wait in the course template for a date."""
    created = 0
    existing = {(e.kind, e.title.lower(), e.due_date) for e in semester.events if e.course_id == course.id}
    template = list(course.assessment_template or [])
    chapter_count = len(course.chapters)
    for a in assessments:
        covers = (
            a.covers_through_chapter
            if a.covers_through_chapter and a.covers_through_chapter <= max(1, chapter_count)
            else None
        )
        if a.due_date is None:
            key = (a.kind.value, a.title.lower())
            if key not in {(t["kind"], str(t["title"]).lower()) for t in template}:
                template.append(
                    {
                        "kind": a.kind.value,
                        "title": a.title,
                        "weight_percent": a.weight_percent,
                        "covers_through_chapter": covers,
                    }
                )
            continue
        if (a.kind.value, a.title.lower(), a.due_date) in existing:
            continue
        semester.events.append(
            m.Event(
                course_id=course.id,
                kind=a.kind.value,
                title=a.title,
                due_date=a.due_date,
                covers_through_order=covers,
                weight_percent=a.weight_percent,
            )
        )
        created += 1
        # A dated exam replaces its undated template entry (matched by kind).
        template = [
            t
            for t in template
            if not (
                t["kind"] == a.kind.value and a.kind in MILESTONE_KINDS and _same_slot(t["title"], a.title)
            )
        ]
    course.assessment_template = template
    return created


def _same_slot(a: str, b: str) -> bool:
    """'Final Exam' vs 'Final exam (FE)': same slot. 'Progress Test 1' vs 'Progress Test 2': not."""
    digits_a = "".join(ch for ch in a if ch.isdigit())
    digits_b = "".join(ch for ch in b if ch.isdigit())
    return digits_a == digits_b


def owned_course(db: Session, user: m.User, course_id: str) -> m.Course:
    course = db.get(m.Course, course_id)
    if course is None or course.semester.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course not found.")
    return course


def course_out(course: m.Course, estimate: PaceEstimate) -> s.CourseOut:
    chapters = [
        s.ChapterOut(
            id=ch.id,
            order=ch.order,
            title=ch.title,
            weight=ch.weight,
            baseline_minutes=round(ch.baseline_minutes, 1),
            remaining_baseline=round(ch.remaining_baseline, 1),
            status=ch.status,
            delay_count=ch.delay_count,
            postponed_until=ch.postponed_until,
            progress=chapter_progress(ch),
        )
        for ch in course.chapters
    ]
    total = (
        sum(ch.baseline_minutes for ch in course.chapters if ch.status != ChapterStatus.SKIPPED.value) or 1.0
    )
    left = sum(ch.remaining_baseline for ch in course.chapters if ch.status in ("pending", "in_progress"))
    return s.CourseOut(
        id=course.id,
        code=course.code,
        name=course.name,
        color=course.color,
        self_study_hours=course.self_study_hours,
        chapters=chapters,
        undated_assessments=list(course.assessment_template or []),
        pace_factor=round(estimate.factor, 3),
        pace_low=round(estimate.low, 3),
        pace_high=round(estimate.high, 3),
        pace_samples=estimate.samples,
        remaining_minutes=round(left * estimate.factor, 1),
        progress=round(1 - left / total, 3),
    )


def courses_out(db: Session, user: m.User, semester: m.Semester) -> list[s.CourseOut]:
    estimates = pace_estimates(db, user.id, [c.id for c in semester.courses])
    return [course_out(c, estimates[c.id]) for c in semester.courses]


# ------------------------------------------------------------------ catalog


def content_hash(data: s.CourseIn) -> str:
    payload = {
        "code": data.code,
        "chapters": [[ch.title.lower(), round(ch.weight, 2)] for ch in data.chapters],
        "assessments": sorted([a.kind.value, round(a.weight_percent or 0, 1)] for a in data.assessments),
        "hours": data.self_study_hours,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def share_to_catalog(db: Session, data: s.CourseIn) -> m.CatalogEntry:
    """Store the course structure (never dates or anything personal) for the next student."""
    digest = content_hash(data)
    entry = db.scalar(select(m.CatalogEntry).where(m.CatalogEntry.content_hash == digest))
    if entry is not None:
        entry.confirmations += 1
        return entry
    entry = m.CatalogEntry(
        code=data.code,
        name=data.name or data.code,
        self_study_hours=data.self_study_hours,
        chapters=[{"title": ch.title, "weight": ch.weight} for ch in data.chapters],
        assessments=[
            {
                "kind": a.kind.value,
                "title": a.title,
                "weight_percent": a.weight_percent,
                "covers_through_chapter": a.covers_through_chapter,
            }
            for a in data.assessments
        ],
        content_hash=digest,
        source="import",
        confirmations=1,
    )
    db.add(entry)
    return entry


def catalog_entry_to_course(entry: m.CatalogEntry) -> s.CourseIn:
    return s.CourseIn(
        code=entry.code,
        name=entry.name,
        self_study_hours=entry.self_study_hours,
        chapters=[
            s.ChapterIn(title=str(ch["title"]), weight=float(ch.get("weight", 1.0))) for ch in entry.chapters
        ],
        assessments=[
            s.AssessmentIn(
                kind=EventKind(a["kind"]),
                title=str(a["title"]),
                weight_percent=a.get("weight_percent"),
                covers_through_chapter=a.get("covers_through_chapter"),
            )
            for a in entry.assessments
        ],
    )


def find_catalog(db: Session, code: str) -> list[m.CatalogEntry]:
    return list(
        db.scalars(
            select(m.CatalogEntry)
            .where(m.CatalogEntry.code == code)
            .order_by(m.CatalogEntry.confirmations.desc())
        )
    )
