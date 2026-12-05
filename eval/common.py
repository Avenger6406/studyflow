"""Shared pieces of the experiments: realistic random semesters and baseline planners.

Run from the backend environment, e.g. ``cd backend && uv run python ../eval/run_planners.py``.
"""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from studyflow.domain.planner import (
    DayPlan,
    ItemKind,
    PlanItem,
    PlannerConfig,
    SemesterWindow,
    compute_paces,
    course_targets,
    plan_day,
)
from studyflow.domain.types import Capacity, Chapter, Course, Event, EventKind
from studyflow.domain.workload import chapter_baselines, fit_scale

START = date(2026, 9, 7)  # a Monday


@dataclass(frozen=True)
class Scenario:
    semester: SemesterWindow
    courses: list[Course]
    chapters: list[Chapter]
    events: list[Event]
    capacity: Capacity


def random_semester(rng: random.Random, weeks: int = 14) -> Scenario:
    """An FPT-like term: 4-6 courses, progress tests, practical and final exams, uneven weekly time."""
    semester = SemesterWindow(START, START + timedelta(days=weeks * 7 - 1))
    weekday = tuple(rng.choice([60, 90, 120, 150]) for _ in range(5)) + (
        rng.choice([0, 120, 180, 240]),
        rng.choice([0, 60, 120]),
    )
    capacity = Capacity(weekday)  # type: ignore[arg-type]
    courses: list[Course] = []
    raw: list[tuple[str, list[float], float]] = []
    events: list[Event] = []
    for k in range(rng.randint(4, 6)):
        cid = f"C{k}"
        courses.append(Course(cid, cid, cid))
        n = rng.randint(6, 12)
        weights = [rng.choice([0.75, 1.0, 1.0, 1.25, 1.5]) for _ in range(n)]
        raw.append((cid, weights, rng.uniform(90, 110)))

        def day(week: int, cid: str = cid) -> date:
            del cid
            return START + timedelta(days=(week - 1) * 7 + rng.randint(0, 5))

        events.append(Event(f"{cid}-pt1", cid, EventKind.PROGRESS_TEST, f"{cid} PT1", day(rng.randint(3, 5)),
                            max(1, round(n * rng.uniform(0.25, 0.4)))))
        if rng.random() < 0.7:
            events.append(Event(f"{cid}-pt2", cid, EventKind.PROGRESS_TEST, f"{cid} PT2", day(rng.randint(7, 9)),
                                max(2, round(n * rng.uniform(0.55, 0.75)))))
        if rng.random() < 0.6:
            events.append(Event(f"{cid}-pe", cid, EventKind.PRACTICAL_EXAM, f"{cid} PE", day(rng.randint(11, 12)),
                                max(3, round(n * rng.uniform(0.8, 1.0)))))
        events.append(Event(f"{cid}-fe", cid, EventKind.FINAL_EXAM, f"{cid} FE", day(rng.randint(13, weeks))))

    def build(scale: float) -> list[Chapter]:
        chapters = []
        for cid, weights, hours in raw:
            minutes = chapter_baselines(hours * 60 * scale, weights)
            chapters.extend(Chapter(f"{cid}-{i}", cid, i, f"{cid} ch{i}", m, m)
                            for i, m in enumerate(minutes, start=1))
        return chapters

    scale = fit_scale(today=START, semester=semester, courses=courses, chapters=build(1.0), events=events,
                      capacity=capacity)
    return Scenario(semester, courses, build(scale), events, capacity)


# ----------------------------------------------------------------------------- baseline planners


def _queues(chapters: Sequence[Chapter], today: date) -> dict[str, list[tuple[Chapter, float]]]:
    queues: dict[str, list[tuple[Chapter, float]]] = {}
    for c in sorted((c for c in chapters if c.is_open), key=lambda c: (c.course_id, c.order)):
        queues.setdefault(c.course_id, []).append((c, c.remaining_baseline))
    return {cid: q for cid, q in queues.items() if not (q[0][0].postponed_until and q[0][0].postponed_until > today)}


def _fill(queue: list[tuple[Chapter, float]], factor: float, minutes: float) -> list[PlanItem]:
    items = []
    while queue and minutes >= 1:
        chapter, left = queue[0]
        effective = left * factor
        if effective <= minutes:
            items.append(PlanItem(chapter.id, chapter.course_id, math.ceil(effective), left, True, ItemKind.REQUIRED, ""))
            queue.pop(0)
            minutes -= effective
        else:
            items.append(PlanItem(chapter.id, chapter.course_id, int(minutes), minutes / factor, False,
                                  ItemKind.REQUIRED, ""))
            queue[0] = (chapter, left - minutes / factor)
            minutes = 0
    return items


def plan_edf(*, today: date, semester: SemesterWindow, courses: Sequence[Course], chapters: Sequence[Chapter],
             events: Sequence[Event], capacity: Capacity, pace: Mapping[str, float] | None = None,
             **_: object) -> DayPlan:
    """Earliest deadline first: spend the whole day on the course whose next target is nearest."""
    pace = pace or {}
    config = PlannerConfig()
    queues = _queues(chapters, today)
    order = []
    for course in courses:
        if course.id not in queues:
            continue
        targets = [t for t in course_targets(course.id, chapters, events, today, semester, config)
                   if any(c.order <= t.covers_through_order for c, _ in queues[course.id])]
        order.append((targets[0].target if targets else semester.end, course.id))
    order.sort()
    budget = float(capacity.on(today))
    items: list[PlanItem] = []
    for _, cid in order:
        new = _fill(queues[cid], pace.get(cid, 1.0), budget)
        budget -= sum(i.minutes for i in new)
        items.extend(new)
    return DayPlan(today, capacity.on(today), capacity.on(today), tuple(items), (), 0.0, None)


def plan_equal(*, today: date, semester: SemesterWindow, courses: Sequence[Course], chapters: Sequence[Chapter],
               events: Sequence[Event], capacity: Capacity, pace: Mapping[str, float] | None = None,
               **_: object) -> DayPlan:
    """A fixed timetable: the day is split evenly between courses that still have work."""
    del semester, events
    pace = pace or {}
    queues = _queues(chapters, today)
    active = [c.id for c in courses if c.id in queues]
    items: list[PlanItem] = []
    if active:
        share = capacity.on(today) / len(active)
        for cid in active:
            items.extend(_fill(queues[cid], pace.get(cid, 1.0), share))
    return DayPlan(today, capacity.on(today), capacity.on(today), tuple(items), (), 0.0, None)


def initial_load(s: Scenario) -> float:
    _, load = compute_paces(today=s.semester.start, semester=s.semester, courses=s.courses, chapters=s.chapters,
                            events=s.events, capacity=s.capacity, pace={}, config=PlannerConfig())
    return load


def mean_ci(values: Sequence[float]) -> tuple[float, float]:
    """Mean and the half-width of a normal-approximation 95 % confidence interval."""
    if not values:
        return float("nan"), float("nan")
    mean = statistics.fmean(values)
    if len(values) < 2:
        return mean, 0.0
    return mean, 1.96 * statistics.stdev(values) / math.sqrt(len(values))


__all__ = ["Scenario", "initial_load", "mean_ci", "plan_day", "plan_edf", "plan_equal", "random_semester"]
