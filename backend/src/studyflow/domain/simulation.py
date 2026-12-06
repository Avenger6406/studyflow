"""A simulated student following a planner for a whole semester.

Used by the experiments in ``eval/`` (to compare planners and pace estimators
on thousands of semesters) and by the demo account (so its history is exactly
what this planner would have produced).

The student has a hidden true pace per course, day-to-day noise, sometimes
skips a day or an item, sometimes forgets to stop the timer, and may speed up
or slow down during the term. The planner only sees what a real app would
see: recorded sessions.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from studyflow.domain.calibration import PaceEstimator, PaceSample
from studyflow.domain.forecast import apply_items
from studyflow.domain.planner import DayPlan, ItemKind, SemesterWindow
from studyflow.domain.types import Capacity, Chapter, ChapterStatus, Course, Event

Planner = Callable[..., DayPlan]


@dataclass(frozen=True)
class StudentModel:
    true_pace: Mapping[str, float]
    noise_sigma: float = 0.25
    adherence: float = 0.9
    """Probability of doing a required item on a study day."""
    ahead_rate: float = 0.35
    """Probability of also doing an optional 'get ahead' item."""
    missed_day_rate: float = 0.08
    forgot_timer_rate: float = 0.02
    drift: float = 0.0
    """Relative pace change from the first to the last day (e.g. -0.2: 20 % faster by the end)."""
    overrun: float = 1.25
    """The student keeps going past their planned time up to this multiple of the day's capacity."""
    daily_effort: tuple[float, float] | None = None
    """If set, the student ignores item labels and simply works through the plan in order for a
    random share of the day's capacity (uniform in this range). Used to compare planners fairly:
    same effort, different choice of what to study."""


@dataclass(frozen=True, slots=True)
class SimSession:
    day: date
    course_id: str
    chapter_id: str
    kind: ItemKind
    planned_minutes: int
    actual_minutes: float
    recorded_minutes: float
    baseline_credit: float
    finished_chapter: bool


@dataclass
class SimResult:
    sessions: list[SimSession] = field(default_factory=list)
    plans: dict[date, DayPlan] = field(default_factory=dict)
    minutes_by_day: dict[date, float] = field(default_factory=dict)
    chapters: list[Chapter] = field(default_factory=list)
    remaining_on: dict[date, dict[str, float]] = field(default_factory=dict)
    estimates_on: dict[date, dict[str, float]] = field(default_factory=dict)


def true_pace_on(student: StudentModel, course_id: str, day: date, semester: SemesterWindow) -> float:
    span = max(1, (semester.end - semester.start).days)
    progress = min(1.0, max(0.0, (day - semester.start).days / span))
    return student.true_pace.get(course_id, 1.0) * (1.0 + student.drift * progress)


def simulate(
    *,
    semester: SemesterWindow,
    courses: Sequence[Course],
    chapters: Sequence[Chapter],
    events: Sequence[Event],
    capacity: Capacity,
    student: StudentModel,
    planner: Planner,
    estimator: PaceEstimator | None,
    rng: random.Random,
    start: date | None = None,
    end: date | None = None,
    record_state: bool = False,
) -> SimResult:
    """Run the semester from ``start`` to ``end`` (inclusive)."""
    start = start or semester.start
    end = end or semester.end
    state = [replace(c) for c in chapters]
    samples: list[PaceSample] = []
    result = SimResult()
    course_ids = [c.id for c in courses]
    day = start
    while day <= end:
        pace = {cid: estimator.estimate(cid, samples).factor for cid in course_ids} if estimator else {}
        plan = planner(
            today=day,
            semester=semester,
            courses=courses,
            chapters=state,
            events=events,
            capacity=capacity,
            pace=pace,
        )
        result.plans[day] = plan
        if record_state:
            result.estimates_on[day] = dict(pace)
        effort_mode = student.daily_effort is not None
        if effort_mode:
            low, high = student.daily_effort  # type: ignore[misc]
            budget = plan.capacity * rng.uniform(low, high)
        else:
            budget = plan.capacity * student.overrun
        spent = 0.0
        done: dict[str, float] = {}
        if plan.capacity > 0 and rng.random() >= student.missed_day_rate:
            for item in plan.items:
                if not effort_mode:
                    chance = student.adherence if item.kind is ItemKind.REQUIRED else student.ahead_rate
                    if rng.random() >= chance:
                        continue
                true_pace = true_pace_on(student, item.course_id, day, semester)
                actual = item.baseline_minutes * true_pace * rng.lognormvariate(0.0, student.noise_sigma)
                if spent + actual > budget:
                    if effort_mode and budget - spent >= 10:
                        # Work on the item until the effort runs out: partial progress.
                        fraction = (budget - spent) / actual
                        credit = item.baseline_minutes * fraction
                        part = budget - spent
                        spent = budget
                        done[item.chapter_id] = done.get(item.chapter_id, 0.0) + credit
                        result.sessions.append(
                            SimSession(
                                day,
                                item.course_id,
                                item.chapter_id,
                                item.kind,
                                item.minutes,
                                part,
                                part,
                                credit,
                                False,
                            )
                        )
                        samples.append(PaceSample(item.course_id, part / credit, credit, len(samples)))
                    break
                spent += actual
                recorded = actual * rng.uniform(4, 8) if rng.random() < student.forgot_timer_rate else actual
                done[item.chapter_id] = done.get(item.chapter_id, 0.0) + item.baseline_minutes
                result.sessions.append(
                    SimSession(
                        day,
                        item.course_id,
                        item.chapter_id,
                        item.kind,
                        item.minutes,
                        actual,
                        recorded,
                        item.baseline_minutes,
                        item.finishes_chapter,
                    )
                )
                samples.append(
                    PaceSample(
                        item.course_id, recorded / item.baseline_minutes, item.baseline_minutes, len(samples)
                    )
                )
        state = apply_items(state, done)
        result.minutes_by_day[day] = spent
        if record_state:
            result.remaining_on[day] = {c.id: c.remaining_baseline for c in state}
        day += timedelta(days=1)
    result.chapters = state
    return result


def deadline_misses(
    result: SimResult,
    chapters: Sequence[Chapter],
    events: Sequence[Event],
    semester: SemesterWindow,
    coverage: Callable[[Event, int], int],
) -> list[tuple[Event, float, float]]:
    """For each milestone: (event, baseline minutes still open on its due date, minutes required)."""
    out: list[tuple[Event, float, float]] = []
    by_course: dict[str, list[Chapter]] = {}
    for chapter in chapters:
        by_course.setdefault(chapter.course_id, []).append(chapter)
    for event in events:
        if not event.is_milestone or event.course_id is None:
            continue
        mine = sorted(by_course.get(event.course_id, []), key=lambda c: c.order)
        if not mine:
            continue
        covers = coverage(event, max(c.order for c in mine))
        required = [c for c in mine if c.order <= covers]
        before = event.due - timedelta(days=1)
        state = result.remaining_on.get(before) or result.remaining_on[max(result.remaining_on)]
        open_minutes = sum(state.get(c.id, 0.0) for c in required)
        out.append((event, open_minutes, sum(c.baseline_minutes for c in required)))
    return out


def lognormal_paces(rng: random.Random, course_ids: Sequence[str], sigma: float = 0.35) -> dict[str, float]:
    student_level = rng.lognormvariate(0.0, 0.25)
    return {cid: student_level * rng.lognormvariate(0.0, sigma) for cid in course_ids}


def completed(chapters: Sequence[Chapter]) -> int:
    return sum(1 for c in chapters if c.status is ChapterStatus.COMPLETED or c.remaining_baseline <= 0.5)
