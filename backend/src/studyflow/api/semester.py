"""Semester setup, courses, chapters, events and the shared catalog (SRS UC05, UC09, UC11, UC12)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from studyflow import models as m
from studyflow import schemas as s
from studyflow.api.deps import DB, Ctx, CurrentSemester, CurrentUser
from studyflow.domain.types import EventKind
from studyflow.services import courses as course_service
from studyflow.services import study
from studyflow.services.insights import studied_by_day
from studyflow.services.planning import event_out, forecast_view

router = APIRouter(tags=["semester"])


def semester_out(ctx: Ctx, semester: m.Semester) -> s.SemesterOut:
    return s.SemesterOut(
        id=semester.id,
        name=semester.name,
        start_date=semester.start_date,
        end_date=semester.end_date,
        timezone=semester.timezone,
        weekday_minutes=list(semester.weekday_minutes),
        capacity_overrides=dict(semester.capacity_overrides or {}),
        onboarded=semester.onboarded,
        today=ctx.today_in(semester.timezone),
    )


@router.get("/semester")
def get_semester(user: CurrentUser, ctx: Ctx, db: DB) -> s.SemesterOut | None:
    """The semester, or null before setup (a new account is not an error)."""
    semester = db.scalar(select(m.Semester).where(m.Semester.user_id == user.id))
    return semester_out(ctx, semester) if semester else None


@router.put("/semester")
def put_semester(body: s.SemesterIn, user: CurrentUser, ctx: Ctx, db: DB) -> s.SemesterOut:
    semester = db.scalar(select(m.Semester).where(m.Semester.user_id == user.id))
    if semester is None:
        semester = m.Semester(user_id=user.id, capacity_overrides={})
        db.add(semester)
    semester.name = body.name
    semester.start_date = body.start_date
    semester.end_date = body.end_date
    semester.timezone = body.timezone
    semester.weekday_minutes = list(body.weekday_minutes)
    db.commit()
    db.refresh(semester)
    return semester_out(ctx, semester)


@router.post("/semester/onboarded")
def finish_onboarding(semester: CurrentSemester, ctx: Ctx, db: DB) -> s.SemesterOut:
    if not semester.courses:
        raise HTTPException(status.HTTP_409_CONFLICT, "Add at least one course first.")
    semester.onboarded = True
    db.commit()
    return semester_out(ctx, semester)


@router.put("/semester/capacity-override")
def set_override(body: s.CapacityOverrideIn, semester: CurrentSemester, ctx: Ctx, db: DB) -> s.SemesterOut:
    overrides = dict(semester.capacity_overrides or {})
    overrides[body.day.isoformat()] = body.minutes
    semester.capacity_overrides = overrides
    db.commit()
    return semester_out(ctx, semester)


@router.delete("/semester/capacity-override/{day}")
def clear_override(day: str, semester: CurrentSemester, ctx: Ctx, db: DB) -> s.SemesterOut:
    overrides = dict(semester.capacity_overrides or {})
    overrides.pop(day, None)
    semester.capacity_overrides = overrides
    db.commit()
    return semester_out(ctx, semester)


@router.get("/semester/forecast")
def get_forecast(semester: CurrentSemester, user: CurrentUser, ctx: Ctx, db: DB) -> list[s.ForecastDayOut]:
    return forecast_view(ctx, db, user, semester)


@router.get("/semester/studied")
def get_studied(semester: CurrentSemester, user: CurrentUser, ctx: Ctx, db: DB) -> list[s.StudiedDayOut]:
    return studied_by_day(ctx, db, user, semester)


# ------------------------------------------------------------------ courses


@router.get("/courses")
def list_courses(semester: CurrentSemester, user: CurrentUser, db: DB) -> list[s.CourseOut]:
    return course_service.courses_out(db, user, semester)


@router.post("/courses", status_code=status.HTTP_201_CREATED)
def add_course(
    body: s.CourseIn, semester: CurrentSemester, user: CurrentUser, ctx: Ctx, db: DB
) -> list[s.CourseOut]:
    scale = course_service.ensure_scale(ctx, semester, [body])
    course_service.create_course(db, semester, body, scale)
    db.commit()
    return course_service.courses_out(db, user, semester)


@router.post("/courses/from-catalog/{entry_id}", status_code=status.HTTP_201_CREATED)
def add_from_catalog(
    entry_id: str, semester: CurrentSemester, user: CurrentUser, ctx: Ctx, db: DB
) -> list[s.CourseOut]:
    entry = db.get(m.CatalogEntry, entry_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Catalog entry not found.")
    data = course_service.catalog_entry_to_course(entry)
    scale = course_service.ensure_scale(ctx, semester, [data])
    course_service.create_course(db, semester, data, scale, catalog_entry_id=entry.id)
    db.commit()
    return course_service.courses_out(db, user, semester)


@router.patch("/courses/{course_id}")
def update_course(
    course_id: str, body: s.CourseUpdate, user: CurrentUser, semester: CurrentSemester, db: DB
) -> list[s.CourseOut]:
    course = course_service.owned_course(db, user, course_id)
    if body.name is not None:
        course.name = body.name.strip() or course.name
    if body.color is not None:
        course.color = body.color
    db.commit()
    return course_service.courses_out(db, user, semester)


@router.delete("/courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(course_id: str, user: CurrentUser, db: DB) -> None:
    course = course_service.owned_course(db, user, course_id)
    db.delete(course)
    db.commit()


@router.patch("/chapters/{chapter_id}")
def update_chapter(
    chapter_id: str, body: s.ChapterUpdate, user: CurrentUser, semester: CurrentSemester, db: DB
) -> list[s.CourseOut]:
    chapter = db.get(m.Chapter, chapter_id)
    if chapter is None or chapter.course.semester.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chapter not found.")
    if body.title is not None:
        chapter.title = body.title.strip() or chapter.title
    db.commit()
    return course_service.courses_out(db, user, semester)


@router.post("/chapters/{chapter_id}/{action}")
def chapter_action(
    chapter_id: str, action: str, user: CurrentUser, semester: CurrentSemester, ctx: Ctx, db: DB
) -> list[s.CourseOut]:
    match action:
        case "skip":
            study.skip(db, user, chapter_id)
        case "restore":
            study.restore(db, user, chapter_id)
        case "reopen":
            study.reopen(db, user, chapter_id)
        case "complete":
            study.complete_without_session(ctx, db, user, chapter_id)
        case _:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown action.")
    return course_service.courses_out(db, user, semester)


# ------------------------------------------------------------------ events


@router.get("/events")
def list_events(semester: CurrentSemester, ctx: Ctx) -> list[s.EventOut]:
    today = ctx.today_in(semester.timezone)
    return [event_out(e, today) for e in sorted(semester.events, key=lambda e: e.due_date)]


@router.post("/events", status_code=status.HTTP_201_CREATED)
def add_event(body: s.EventIn, user: CurrentUser, semester: CurrentSemester, ctx: Ctx, db: DB) -> s.EventOut:
    if body.course_id is not None:
        course_service.owned_course(db, user, body.course_id)
    elif body.kind in (
        EventKind.QUIZ,
        EventKind.PROGRESS_TEST,
        EventKind.PRACTICAL_EXAM,
        EventKind.FINAL_EXAM,
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Tests and exams belong to a course.")
    event = m.Event(
        course_id=body.course_id,
        kind=body.kind.value,
        title=body.title,
        due_date=body.due_date,
        covers_through_order=body.covers_through_order,
        weight_percent=body.weight_percent,
    )
    semester.events.append(event)
    db.commit()
    return event_out(event, ctx.today_in(semester.timezone))


@router.patch("/events/{event_id}")
def update_event(
    event_id: str, body: s.EventUpdate, semester: CurrentSemester, ctx: Ctx, db: DB
) -> s.EventOut:
    event = next((e for e in semester.events if e.id == event_id), None)
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found.")
    for field in ("title", "due_date", "covers_through_order", "weight_percent", "done"):
        value = getattr(body, field)
        if value is not None:
            setattr(event, field, value)
    db.commit()
    return event_out(event, ctx.today_in(semester.timezone))


@router.delete("/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: str, semester: CurrentSemester, db: DB) -> None:
    event = next((e for e in semester.events if e.id == event_id), None)
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found.")
    db.delete(event)
    db.commit()


# ------------------------------------------------------------------ catalog


@router.get("/catalog")
def search_catalog(db: DB, user: CurrentUser, q: str = "") -> list[s.CatalogEntryOut]:
    del user
    query = (
        select(m.CatalogEntry).order_by(m.CatalogEntry.code, m.CatalogEntry.confirmations.desc()).limit(50)
    )
    term = q.strip()[:16]
    if term:
        query = query.where(m.CatalogEntry.code.ilike(f"{term}%") | m.CatalogEntry.name.ilike(f"%{term}%"))
    return [s.CatalogEntryOut.model_validate(e) for e in db.scalars(query)]
