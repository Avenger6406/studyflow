from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from studyflow.domain.planner_v1 import plan_day_v1
from studyflow.domain.types import EventKind

from .helpers import EVERY_DAY_120, SEMESTER, chapters, course, event

TODAY = SEMESTER.start


def test_v1_fills_the_whole_capacity() -> None:
    chs = chapters("a", [50.0] * 6) + chapters("b", [50.0] * 6)
    plan = plan_day_v1(
        today=TODAY,
        semester=SEMESTER,
        courses=[course("a"), course("b")],
        chapters=chs,
        events=[],
        capacity=EVERY_DAY_120,
    )
    assert sum(i.minutes for i in plan.items) == 120


def test_v1_puts_the_nearest_deadline_first() -> None:
    chs = chapters("a", [200.0] * 3) + chapters("b", [200.0] * 3)
    events = [
        event("b", EventKind.QUIZ, TODAY + timedelta(days=3)),
        event("a", EventKind.QUIZ, TODAY + timedelta(days=40)),
    ]
    plan = plan_day_v1(
        today=TODAY,
        semester=SEMESTER,
        courses=[course("a"), course("b")],
        chapters=chs,
        events=events,
        capacity=EVERY_DAY_120,
    )
    assert plan.items[0].course_id == "b"


def test_v1_delay_pressure_promotes_a_postponed_course() -> None:
    chs = chapters("a", [200.0] * 3) + chapters("b", [200.0] * 3)
    chs[3] = replace(chs[3], delay_count=4)  # b's next chapter was postponed four times
    plan = plan_day_v1(
        today=TODAY,
        semester=SEMESTER,
        courses=[course("a"), course("b")],
        chapters=chs,
        events=[],
        capacity=EVERY_DAY_120,
    )
    assert plan.items[0].course_id == "b"


def test_v1_partial_allocation_continues_next_day() -> None:
    chs = chapters("a", [300.0])
    plan = plan_day_v1(
        today=TODAY, semester=SEMESTER, courses=[course("a")], chapters=chs, events=[], capacity=EVERY_DAY_120
    )
    assert len(plan.items) == 1 and not plan.items[0].finishes_chapter
    assert plan.items[0].minutes == 120
