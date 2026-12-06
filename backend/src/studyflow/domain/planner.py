"""StudyFlow v2 planner: pace-based, deadline-aware daily planning.

The idea in one paragraph
-------------------------
For every course we know how much work is left (open chapters x the student's
pace factor) and which deadlines that work must meet (progress tests, practical
and final exams, each with a few review days before it). The *required share*
of a course is the smallest constant fraction of the student's study time that
finishes every deadline's chapters in time::

    share(course) = max over its targets t of  work_needed_by(t) / study_minutes_until(t)

Summing the shares gives the *load* of the semester. A load of 0.6 means the
student needs 60 % of their available time to stay on track; above 1.0 the
semester does not fit and the planner says so, with numbers, weeks before the
crunch. Today's plan gives every course its share of today's time (rounded to
study-sized chunks, chapters kept in syllabus order) and offers the spare time
as optional "get ahead" items. Because the plan is recomputed from the current
state every time, a missed day or a slow chapter is absorbed automatically:
the remaining work is spread over the remaining days.

Compared with the v1 spec (sum of "pressures"), every quantity here has a unit
(minutes, or a fraction of available minutes), so the result can be explained
to the student and checked by tests and simulations.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum

from studyflow.domain.types import (
    DEFAULT_BUFFER_DAYS,
    Capacity,
    Chapter,
    Course,
    Event,
    EventKind,
)


class ItemKind(StrEnum):
    REQUIRED = "required"
    AHEAD = "ahead"


class PaceStatus(StrEnum):
    DONE = "done"
    ON_TRACK = "on_track"
    TIGHT = "tight"
    AT_RISK = "at_risk"


@dataclass(frozen=True, slots=True)
class SemesterWindow:
    start: date
    end: date


@dataclass(frozen=True)
class PlannerConfig:
    min_chunk: int = 20
    """Smallest slice worth scheduling, in minutes (a short focused block)."""
    granularity: int = 5
    """Slices are rounded to this many minutes."""
    urgent_days: int = 7
    """A course whose target is this close always gets at least one chunk."""
    tight_load: float = 0.85
    """Above this load the semester is shown as tight."""
    buffer_days: Mapping[EventKind, int] = field(default_factory=lambda: dict(DEFAULT_BUFFER_DAYS))
    offer_ahead: bool = True
    max_ahead_minutes: int | None = None


@dataclass(frozen=True, slots=True)
class Target:
    """A point in time by which a course's chapters up to ``covers_through_order`` must be learned."""

    event_id: str | None
    title: str
    due: date
    target: date
    covers_through_order: int


@dataclass(frozen=True, slots=True)
class CoursePace:
    course_id: str
    remaining_minutes: float
    share: float
    minutes_per_day: float
    binding: Target | None
    status: PaceStatus


@dataclass(frozen=True, slots=True)
class PlanItem:
    chapter_id: str
    course_id: str
    minutes: int
    baseline_minutes: float
    finishes_chapter: bool
    kind: ItemKind
    reason: str
    target_event_id: str | None = None


@dataclass(frozen=True, slots=True)
class Overload:
    needed_per_day: float
    available_per_day: float
    course_id: str | None
    target: Target | None


@dataclass(frozen=True)
class DayPlan:
    day: date
    capacity: int
    available: int
    items: tuple[PlanItem, ...]
    paces: tuple[CoursePace, ...]
    load: float
    overload: Overload | None

    @property
    def required_minutes(self) -> int:
        return sum(i.minutes for i in self.items if i.kind is ItemKind.REQUIRED)

    @property
    def ahead_minutes(self) -> int:
        return sum(i.minutes for i in self.items if i.kind is ItemKind.AHEAD)


# --------------------------------------------------------------------------- targets


def default_coverage(event: Event, chapter_count: int, semester: SemesterWindow) -> int:
    """Chapters an event covers when the syllabus does not say.

    Final exams cover everything. Other tests cover the chapters taught before
    them, assuming chapters are taught evenly across the semester.
    """
    if chapter_count <= 0:
        return 0
    if event.covers_through_order is not None:
        return max(0, min(event.covers_through_order, chapter_count))
    if event.kind is EventKind.FINAL_EXAM:
        return chapter_count
    span = max(1, (semester.end - semester.start).days)
    elapsed = min(span, max(0, (event.due - semester.start).days))
    return max(1, min(chapter_count, math.ceil(chapter_count * elapsed / span)))


def course_targets(
    course_id: str,
    chapters: Sequence[Chapter],
    events: Sequence[Event],
    today: date,
    semester: SemesterWindow,
    config: PlannerConfig,
) -> list[Target]:
    course_chapters = [c for c in chapters if c.course_id == course_id]
    if not course_chapters:
        return []
    last_order = max(c.order for c in course_chapters)
    final_buffer = config.buffer_days.get(EventKind.FINAL_EXAM, 3)
    targets: list[Target] = []
    for event in events:
        if event.course_id != course_id or event.done or not event.is_milestone or event.due < today:
            continue
        covers = default_coverage(event, last_order, semester)
        buffer = config.buffer_days.get(event.kind, 1)
        target_day = max(today, event.due - timedelta(days=buffer))
        targets.append(Target(event.id, event.title, event.due, target_day, covers))
    if not any(t.covers_through_order >= last_order for t in targets):
        end_target = max(today, semester.end - timedelta(days=final_buffer))
        targets.append(Target(None, "end of semester", semester.end, end_target, last_order))
    targets.sort(key=lambda t: (t.target, t.covers_through_order))
    return targets


# --------------------------------------------------------------------------- pace


def _open_by_course(chapters: Sequence[Chapter]) -> dict[str, list[Chapter]]:
    grouped: dict[str, list[Chapter]] = {}
    for chapter in chapters:
        if chapter.is_open:
            grouped.setdefault(chapter.course_id, []).append(chapter)
    for items in grouped.values():
        items.sort(key=lambda c: c.order)
    return grouped


def compute_paces(
    *,
    today: date,
    semester: SemesterWindow,
    courses: Sequence[Course],
    chapters: Sequence[Chapter],
    events: Sequence[Event],
    capacity: Capacity,
    pace: Mapping[str, float],
    config: PlannerConfig,
    done_today: Mapping[str, float] | None = None,
) -> tuple[list[CoursePace], float]:
    """Required share per course, as of the *start* of ``today``.

    ``done_today`` (effective minutes per course already studied today) is added
    back to the remaining work and today's full capacity is used, so studying
    during the day never makes new required work appear (no moving goalposts).
    """
    done_today = done_today or {}
    open_chapters = _open_by_course(chapters)
    today_capacity = capacity.on(today)
    paces: list[CoursePace] = []
    for course in courses:
        factor = pace.get(course.id, 1.0)
        mine = open_chapters.get(course.id, [])
        done = max(0.0, done_today.get(course.id, 0.0))
        remaining = sum(c.remaining_baseline for c in mine) * factor
        if not mine:
            paces.append(CoursePace(course.id, 0.0, 0.0, 0.0, None, PaceStatus.DONE))
            continue
        best_share, binding, binding_work = 0.0, None, 0.0
        for target in course_targets(course.id, chapters, events, today, semester, config):
            work = (
                done
                + sum(c.remaining_baseline for c in mine if c.order <= target.covers_through_order) * factor
            )
            if work <= 0:
                continue
            minutes = today_capacity + capacity.between(today + timedelta(days=1), target.target)
            share = work / minutes if minutes > 0 else math.inf
            if binding is None or share > best_share:
                best_share, binding, binding_work = share, target, work
        days = (binding.target - today).days + 1 if binding else 1
        paces.append(
            CoursePace(
                course_id=course.id,
                remaining_minutes=remaining,
                share=best_share,
                minutes_per_day=binding_work / max(1, days),
                binding=binding,
                status=PaceStatus.ON_TRACK,  # finalised below once the total load is known
            )
        )
    load = sum(p.share for p in paces if math.isfinite(p.share)) + (
        math.inf if any(not math.isfinite(p.share) for p in paces) else 0.0
    )
    finalised: list[CoursePace] = []
    for p in paces:
        if p.status is PaceStatus.DONE:
            finalised.append(p)
            continue
        near = p.binding is not None and (p.binding.target - today).days <= 14
        if p.share > 1.0 or (load > 1.0 and near):
            status = PaceStatus.AT_RISK
        elif load > config.tight_load:
            status = PaceStatus.TIGHT
        else:
            status = PaceStatus.ON_TRACK
        finalised.append(
            CoursePace(p.course_id, p.remaining_minutes, p.share, p.minutes_per_day, p.binding, status)
        )
    return finalised, load


# --------------------------------------------------------------------------- slicing


def _round(minutes: float, granularity: int) -> int:
    return int(granularity * round(minutes / granularity))


def _slice_course(
    queue: list[tuple[Chapter, float]],
    factor: float,
    minutes: float,
    config: PlannerConfig,
    kind: ItemKind,
    reason: str,
    target_event_id: str | None,
    overshoot: float = 0.0,
) -> list[PlanItem]:
    """Turn ``minutes`` of study time into chapter slices, in syllabus order.

    ``queue`` holds (chapter, baseline minutes still unplanned) and is updated in
    place, so required and ahead slices of the same course continue each other.
    A chapter may be finished if that needs at most ``overshoot`` extra minutes;
    a split never leaves a sliver shorter than half a chunk for another day.
    """
    items: list[PlanItem] = []
    left = minutes
    g = config.granularity
    while queue and left >= 1:
        chapter, baseline_left = queue[0]
        effective = baseline_left * factor
        if effective <= left + overshoot:
            items.append(
                PlanItem(
                    chapter.id,
                    chapter.course_id,
                    max(1, math.ceil(effective)),
                    baseline_left,
                    True,
                    kind,
                    reason,
                    target_event_id,
                )
            )
            queue.pop(0)
            left -= math.ceil(effective)
            if left < config.min_chunk:
                break
            continue
        take = max(g, g * math.floor(left / g))
        if effective - take < config.min_chunk / 2:
            # Do not leave a sliver: stop earlier so a proper chunk remains for another day.
            shorter = g * math.floor((effective - config.min_chunk) / g)
            if shorter >= min(config.min_chunk, take):
                take = shorter
        baseline = take / factor
        items.append(
            PlanItem(chapter.id, chapter.course_id, take, baseline, False, kind, reason, target_event_id)
        )
        queue[0] = (chapter, baseline_left - baseline)
        break
    return items


def _describe_target(target: Target | None) -> str:
    """'its Final Exam on Fri 11 Dec', or the end of the semester when no test is dated yet."""
    if target is None:
        return "the end of the semester"
    day = f"{target.due:%a} {target.due.day} {target.due:%b}"
    if target.event_id is None:  # no dated test yet: the implicit end-of-semester target
        return f"the end of the semester on {day}"
    return f"its {target.title} on {day}"


def _per_day(minutes_per_day: float) -> str:
    return f"About {minutes_per_day:.0f} min a day" if minutes_per_day >= 5 else "A few minutes a day"


# --------------------------------------------------------------------------- plan


def plan_day(
    *,
    today: date,
    semester: SemesterWindow,
    courses: Sequence[Course],
    chapters: Sequence[Chapter],
    events: Sequence[Event],
    capacity: Capacity,
    pace: Mapping[str, float] | None = None,
    studied_today: int = 0,
    done_today: Mapping[str, float] | None = None,
    config: PlannerConfig | None = None,
) -> DayPlan:
    """Plan one day. Pure function: same inputs, same plan.

    ``studied_today`` is the total minutes already studied today and
    ``done_today`` the same split per course. Required work already done
    today is subtracted per course; nothing new becomes required.
    """
    config = config or PlannerConfig()
    pace = pace or {}
    done_today = done_today or {}
    day_capacity = capacity.on(today)
    available = max(0, day_capacity - max(0, studied_today))
    paces, load = compute_paces(
        today=today,
        semester=semester,
        courses=courses,
        chapters=chapters,
        events=events,
        capacity=capacity,
        pace=pace,
        config=config,
        done_today=done_today,
    )
    overload = _overload(paces, load, capacity, today)
    if available <= 0:
        return DayPlan(today, day_capacity, 0, (), tuple(paces), load, overload)

    codes = {c.id: c.code for c in courses}
    open_chapters = _open_by_course(chapters)
    queues: dict[str, list[tuple[Chapter, float]]] = {}
    for course_id, open_list in open_chapters.items():
        if open_list and open_list[0].postponed_until is not None and open_list[0].postponed_until > today:
            continue  # the next chapter was postponed: the course rests today (syllabus order is kept)
        queues[course_id] = [(c, c.remaining_baseline) for c in open_list]

    active = [p for p in paces if p.course_id in queues and p.status is not PaceStatus.DONE and p.share > 0]
    # Earliest target first: in an overloaded semester the nearest deadline is protected.
    active.sort(key=lambda p: (p.binding.target if p.binding else date.max, -p.share))

    allocations = _required_allocations(
        active, queues, pace, day_capacity, available, done_today, today, config
    )

    plan: list[PlanItem] = []
    budget = float(available)
    for p, wanted in allocations:
        wanted = min(wanted, budget)
        if wanted < 1:
            continue
        reason = (
            f"{_per_day(p.minutes_per_day)} keeps {codes.get(p.course_id, 'this course')} "
            f"on pace for {_describe_target(p.binding)}."
        )
        items = _slice_course(
            queues[p.course_id],
            pace.get(p.course_id, 1.0),
            wanted,
            config,
            ItemKind.REQUIRED,
            reason,
            p.binding.event_id if p.binding else None,
            overshoot=config.granularity,
        )
        budget -= sum(i.minutes for i in items)
        plan.extend(items)

    if config.offer_ahead and budget >= config.min_chunk:
        plan.extend(_plan_ahead(active, queues, pace, budget, config, codes))

    return DayPlan(today, day_capacity, available, tuple(plan), tuple(paces), load, overload)


def _required_allocations(
    active: Sequence[CoursePace],
    queues: Mapping[str, list[tuple[Chapter, float]]],
    pace: Mapping[str, float],
    day_capacity: int,
    available: int,
    done_today: Mapping[str, float],
    today: date,
    config: PlannerConfig,
) -> list[tuple[CoursePace, float]]:
    """Minutes of required study per course today.

    Each course's ideal is its share of today's time. Ideals below one study
    chunk are not dropped (that would quietly push work toward the exams):
    they are pooled, and the pool is handed out as whole chunks to the courses
    that are furthest behind (largest share). Tomorrow their shares have dropped
    and other courses get the chunks, a stateless round robin. The pool is
    rounded *up* to whole chunks, so the day never plans less than the load.
    """
    ideals: list[tuple[CoursePace, float]] = []
    wants = {
        p.course_id: max(
            0.0,
            (p.share if math.isfinite(p.share) else 1.0) * day_capacity - done_today.get(p.course_id, 0.0),
        )
        for p in active
    }
    if sum(wants.values()) <= available:
        ideals = [(p, wants[p.course_id]) for p in active]
    else:
        # Overloaded day. Deadlines within ``urgent_days`` get their full need first (earliest
        # first); every other course gets the same fraction of what it needs. Starving far
        # deadlines entirely (plain EDF) only moves the pile-up to the final exams.
        budget = float(available)
        urgent_courses = [
            p
            for p in active
            if p.binding is not None and (p.binding.target - today).days <= config.urgent_days
        ]
        for p in urgent_courses:
            give = min(budget, wants[p.course_id])
            budget -= give
            ideals.append((p, give))
        rest = [p for p in active if p not in urgent_courses]
        need = sum(wants[p.course_id] for p in rest)
        ratio = min(1.0, budget / need) if need > 0 else 0.0
        ideals.extend((p, wants[p.course_id] * ratio) for p in rest)

    chosen: list[tuple[CoursePace, float]] = []
    small: list[tuple[CoursePace, float]] = []
    for p, wanted in ideals:
        if wanted <= 0:
            continue
        head_left = queues[p.course_id][0][1] * pace.get(p.course_id, 1.0)
        urgent = p.binding is not None and (p.binding.target - today).days <= config.urgent_days
        if wanted >= config.min_chunk:
            chosen.append((p, wanted))
        elif head_left <= wanted + config.granularity:
            chosen.append((p, head_left))  # finishes a nearly done chapter
        elif urgent:
            chosen.append((p, float(config.min_chunk)))
        else:
            small.append((p, wanted))

    pool = sum(w for _, w in small)
    if pool >= 1:
        small.sort(key=lambda pw: -pw[0].share)
        chunks = math.ceil(pool / config.min_chunk - 1e-9)
        for p, _ in small[:chunks]:
            chosen.append((p, float(config.min_chunk)))
    return chosen


def _plan_ahead(
    active: Sequence[CoursePace],
    queues: dict[str, list[tuple[Chapter, float]]],
    pace: Mapping[str, float],
    budget: float,
    config: PlannerConfig,
    codes: Mapping[str, str],
) -> list[PlanItem]:
    if config.max_ahead_minutes is not None:
        budget = min(budget, config.max_ahead_minutes)
    candidates = [p for p in active if queues.get(p.course_id)]
    if not candidates:
        return []
    # Most demanding course first: getting ahead there lowers the future load the most.
    candidates.sort(key=lambda p: -(p.share if math.isfinite(p.share) else 1e9))
    total_share = sum(min(p.share, 10.0) for p in candidates) or 1.0
    shares = {p.course_id: budget * min(p.share, 10.0) / total_share for p in candidates}
    # Slices smaller than a chunk are folded into the most demanding course.
    small = [cid for cid, m in shares.items() if m < config.min_chunk]
    folded = sum(shares.pop(cid) for cid in small)
    if not shares:
        shares = {candidates[0].course_id: budget}
    else:
        shares[next(iter(shares))] += folded
    items: list[PlanItem] = []
    left = budget
    for p in candidates:
        minutes = min(left, shares.get(p.course_id, 0.0))
        if minutes < config.min_chunk:
            continue
        reason = (
            f"Spare time today. Getting ahead on {codes.get(p.course_id, 'this course')} now "
            f"lightens the weeks before {_describe_target(p.binding)}."
        )
        new = _slice_course(
            queues[p.course_id],
            pace.get(p.course_id, 1.0),
            minutes,
            config,
            ItemKind.AHEAD,
            reason,
            p.binding.event_id if p.binding else None,
        )
        left -= sum(i.minutes for i in new)
        items.extend(new)
        if left < config.min_chunk:
            break
    return items


def _overload(paces: Sequence[CoursePace], load: float, capacity: Capacity, today: date) -> Overload | None:
    if load <= 1.0:
        return None
    available = capacity.average_per_day(today, 14)
    finite_load = load if math.isfinite(load) else 9.99
    worst = max(
        (p for p in paces if p.status is not PaceStatus.DONE),
        key=lambda p: p.share if math.isfinite(p.share) else 1e9,
        default=None,
    )
    return Overload(
        needed_per_day=finite_load * available,
        available_per_day=available,
        course_id=worst.course_id if worst else None,
        target=worst.binding if worst else None,
    )
