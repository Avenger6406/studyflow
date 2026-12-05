"""The SWR302 v1 scheduling algorithm, implemented as specified, as a baseline.

Spec, Phases 4-6: every course gets a priority::

    priority = progress pressure + deadline pressure + delay pressure

courses are sorted by priority (ties: nearer deadline, then larger remaining
workload) and the daily capacity is filled with each course's next unfinished
chapter, whole if it fits, otherwise partially.

The spec leaves the pressure scales open. These are the choices made here, all
documented in ``docs/spec-v1-review.md``:

* progress pressure: 1.0 ("Normal") plus how much slower than the baseline the
  student is (adjusted vs original remaining workload, Phase 3 Step 5);
* deadline pressure: 1.0 for an assessment within a week, 0.5 at two weeks,
  0.25 at four weeks (closer = higher, Phase 4); 0 when no assessment is pending;
* delay pressure: 0.2 per postponement of the course's next chapter (Phase 2C).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

from studyflow.domain.planner import (
    CoursePace,
    DayPlan,
    ItemKind,
    PaceStatus,
    PlanItem,
    SemesterWindow,
)
from studyflow.domain.types import Capacity, Chapter, Course, Event


def _deadline_pressure(course_id: str, events: Sequence[Event], today: date) -> tuple[float, int]:
    upcoming = [e.due for e in events if e.course_id == course_id and not e.done and e.due >= today]
    if not upcoming:
        return 0.0, 10_000
    days = (min(upcoming) - today).days
    return 1.0 / max(1.0, days / 7.0), days


def plan_day_v1(
    *,
    today: date,
    semester: SemesterWindow,
    courses: Sequence[Course],
    chapters: Sequence[Chapter],
    events: Sequence[Event],
    capacity: Capacity,
    pace: Mapping[str, float] | None = None,
    studied_today: int = 0,
) -> DayPlan:
    del semester  # the v1 scheduler only looks at the nearest deadline per course
    pace = pace or {}
    day_capacity = capacity.on(today)
    budget = float(max(0, day_capacity - studied_today))
    available = int(budget)

    queues: dict[str, list[tuple[Chapter, float]]] = {}
    for chapter in sorted((c for c in chapters if c.is_open), key=lambda c: (c.course_id, c.order)):
        queues.setdefault(chapter.course_id, []).append((chapter, chapter.remaining_baseline))

    ranked: list[tuple[float, int, float, str]] = []
    for course in courses:
        queue = queues.get(course.id)
        if not queue:
            continue
        head = queue[0][0]
        if head.postponed_until is not None and head.postponed_until > today:
            continue
        factor = pace.get(course.id, 1.0)
        remaining = sum(baseline for _, baseline in queue)
        progress = 1.0 + max(-0.5, min(1.0, factor - 1.0))
        deadline, days = _deadline_pressure(course.id, events, today)
        delay = min(1.0, 0.2 * head.delay_count)
        ranked.append((progress + deadline + delay, -days, remaining * factor, course.id))
    ranked.sort(reverse=True)

    items: list[PlanItem] = []
    while budget >= 1 and any(queues.get(cid) for *_, cid in ranked):
        for *_, course_id in ranked:
            queue = queues.get(course_id)
            if not queue or budget < 1:
                continue
            chapter, baseline_left = queue[0]
            factor = pace.get(course_id, 1.0)
            effective = baseline_left * factor
            if budget >= effective:
                items.append(
                    PlanItem(
                        chapter.id,
                        course_id,
                        max(1, round(effective)),
                        baseline_left,
                        True,
                        ItemKind.REQUIRED,
                        "v1: highest priority first",
                    )
                )
                budget -= effective
                queue.pop(0)
            else:
                baseline = budget / factor
                items.append(
                    PlanItem(
                        chapter.id,
                        course_id,
                        int(budget),
                        baseline,
                        False,
                        ItemKind.REQUIRED,
                        "v1: highest priority first",
                    )
                )
                queue[0] = (chapter, baseline_left - baseline)
                budget = 0
                break

    paces = tuple(
        CoursePace(c.id, 0.0, 0.0, 0.0, None, PaceStatus.ON_TRACK if queues.get(c.id) else PaceStatus.DONE)
        for c in courses
    )
    return DayPlan(today, day_capacity, available, tuple(items), paces, 0.0, None)
