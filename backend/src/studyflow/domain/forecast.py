"""Workload forecast: replay the planner day by day until the end of the semester.

Assumes the student does exactly the required part of each day's plan at their
current pace. The curve answers the question the SRS cares about most: will
work pile up before the exams?
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta

from studyflow.domain.planner import ItemKind, PlannerConfig, SemesterWindow, plan_day
from studyflow.domain.types import Capacity, Chapter, ChapterStatus, Course, Event


@dataclass(frozen=True, slots=True)
class ForecastDay:
    day: date
    capacity: int
    required: int
    ahead: int
    load: float
    by_course: Mapping[str, int]


def apply_items(chapters: Sequence[Chapter], done: Mapping[str, float]) -> list[Chapter]:
    """Return chapters after ``done`` baseline minutes were completed per chapter id."""
    updated: list[Chapter] = []
    for chapter in chapters:
        if chapter.id not in done:
            updated.append(chapter)
            continue
        left = max(0.0, chapter.remaining_baseline - done[chapter.id])
        status = ChapterStatus.COMPLETED if left <= 0.5 else chapter.status
        updated.append(replace(chapter, remaining_baseline=0.0 if left <= 0.5 else left, status=status))
    return updated


def forecast(
    *,
    today: date,
    semester: SemesterWindow,
    courses: Sequence[Course],
    chapters: Sequence[Chapter],
    events: Sequence[Event],
    capacity: Capacity,
    pace: Mapping[str, float] | None = None,
    config: PlannerConfig | None = None,
    include_ahead: bool = False,
) -> list[ForecastDay]:
    config = config or PlannerConfig()
    state = [replace(c, postponed_until=None) for c in chapters]
    days: list[ForecastDay] = []
    day = today
    while day <= semester.end:
        plan = plan_day(
            today=day,
            semester=semester,
            courses=courses,
            chapters=state,
            events=events,
            capacity=capacity,
            pace=pace,
            config=config,
        )
        done: dict[str, float] = {}
        by_course: dict[str, int] = {}
        for item in plan.items:
            if item.kind is ItemKind.AHEAD and not include_ahead:
                continue
            done[item.chapter_id] = done.get(item.chapter_id, 0.0) + item.baseline_minutes
            by_course[item.course_id] = by_course.get(item.course_id, 0) + item.minutes
        state = apply_items(state, done)
        days.append(
            ForecastDay(
                day=day,
                capacity=plan.capacity,
                required=plan.required_minutes,
                ahead=plan.ahead_minutes,
                load=plan.load,
                by_course=by_course,
            )
        )
        day += timedelta(days=1)
    return days
