from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from studyflow.domain.forecast import forecast
from studyflow.domain.planner import (
    ItemKind,
    PaceStatus,
    PlannerConfig,
    SemesterWindow,
    course_targets,
    default_coverage,
    plan_day,
)
from studyflow.domain.types import Capacity, ChapterStatus, Event, EventKind

from .helpers import EVERY_DAY_120, SEMESTER, chapters, course, event

TODAY = SEMESTER.start


def test_single_course_gets_its_proportional_share_and_the_rest_is_optional() -> None:
    chs = chapters("c1", [300.0] * 10)  # 3000 baseline minutes
    plan = plan_day(
        today=TODAY,
        semester=SEMESTER,
        courses=[course("c1")],
        chapters=chs,
        events=[],
        capacity=EVERY_DAY_120,
    )
    # Target: end of semester minus the 3 review days -> 81 days of 120 minutes.
    expected_share = 3000 / (120 * ((SEMESTER.end - timedelta(days=3) - TODAY).days + 1))
    assert plan.load == pytest.approx(expected_share)
    assert plan.required_minutes == pytest.approx(expected_share * 120, abs=5)
    assert plan.required_minutes + plan.ahead_minutes <= 120 + 5
    assert {i.kind for i in plan.items} == {ItemKind.REQUIRED, ItemKind.AHEAD}
    assert plan.overload is None


def test_items_follow_syllabus_order_and_continue_a_started_chapter() -> None:
    chs = chapters("c1", [60.0, 60.0, 60.0])
    chs[0] = replace(chs[0], remaining_baseline=25.0)  # chapter 1 is a quarter left
    plan = plan_day(
        today=SEMESTER.end - timedelta(days=5),
        semester=SEMESTER,
        courses=[course("c1")],
        chapters=chs,
        events=[],
        capacity=EVERY_DAY_120,
    )
    orders = [int(i.chapter_id.rsplit("ch", 1)[1]) for i in plan.items]
    assert orders == sorted(orders)
    assert plan.items[0].chapter_id == "c1-ch1"
    assert plan.items[0].finishes_chapter


def test_nearer_deadline_raises_the_share_of_its_course() -> None:
    chs = chapters("a", [120.0] * 6) + chapters("b", [120.0] * 6)
    events = [event("a", EventKind.PROGRESS_TEST, TODAY + timedelta(days=10), covers=3)]
    plan = plan_day(
        today=TODAY,
        semester=SEMESTER,
        courses=[course("a"), course("b")],
        chapters=chs,
        events=events,
        capacity=EVERY_DAY_120,
    )
    paces = {p.course_id: p for p in plan.paces}
    assert paces["a"].share > paces["b"].share
    assert paces["a"].binding is not None and paces["a"].binding.event_id == events[0].id
    minutes = {
        cid: sum(i.minutes for i in plan.items if i.course_id == cid and i.kind is ItemKind.REQUIRED)
        for cid in ("a", "b")
    }
    assert minutes["a"] > minutes["b"]


def test_overload_is_reported_with_numbers() -> None:
    chs = chapters("c1", [600.0] * 10)  # 6000 minutes
    events = [event("c1", EventKind.FINAL_EXAM, TODAY + timedelta(days=20))]
    plan = plan_day(
        today=TODAY,
        semester=SEMESTER,
        courses=[course("c1")],
        chapters=chs,
        events=events,
        capacity=EVERY_DAY_120,
    )
    assert plan.load > 1
    assert plan.overload is not None
    assert plan.overload.needed_per_day > plan.overload.available_per_day
    assert plan.paces[0].status is PaceStatus.AT_RISK
    # In overload the whole day goes to required work, nothing is "optional".
    assert plan.ahead_minutes == 0
    assert plan.required_minutes == pytest.approx(120, abs=5)


def test_postponed_head_chapter_rests_the_course_today() -> None:
    chs = chapters("a", [90.0] * 4) + chapters("b", [90.0] * 4)
    chs[0] = replace(chs[0], postponed_until=TODAY + timedelta(days=1), delay_count=1)
    plan = plan_day(
        today=TODAY,
        semester=SEMESTER,
        courses=[course("a"), course("b")],
        chapters=chs,
        events=[],
        capacity=EVERY_DAY_120,
    )
    assert all(i.course_id == "b" for i in plan.items)


def test_studied_minutes_reduce_what_is_left_today() -> None:
    chs = chapters("c1", [300.0] * 10)
    kwargs = {
        "today": TODAY,
        "semester": SEMESTER,
        "courses": [course("c1")],
        "chapters": chs,
        "events": [],
        "capacity": EVERY_DAY_120,
    }
    assert plan_day(**kwargs, studied_today=0).available == 120  # type: ignore[arg-type]
    assert plan_day(**kwargs, studied_today=90).available == 30  # type: ignore[arg-type]
    assert plan_day(**kwargs, studied_today=200).items == ()  # type: ignore[arg-type]


def test_rest_day_has_no_items() -> None:
    capacity = Capacity((120, 120, 120, 120, 120, 0, 0))
    sunday = date(2026, 9, 13)
    plan = plan_day(
        today=sunday,
        semester=SEMESTER,
        courses=[course("c1")],
        chapters=chapters("c1", [60.0] * 5),
        events=[],
        capacity=capacity,
    )
    assert plan.capacity == 0 and plan.items == ()


def test_slow_pace_increases_the_minutes_planned() -> None:
    chs = chapters("c1", [300.0] * 10)
    common = {
        "today": TODAY,
        "semester": SEMESTER,
        "courses": [course("c1")],
        "chapters": chs,
        "events": [],
        "capacity": EVERY_DAY_120,
        "config": PlannerConfig(offer_ahead=False),
    }
    normal = plan_day(**common, pace={"c1": 1.0})  # type: ignore[arg-type]
    slow = plan_day(**common, pace={"c1": 1.5})  # type: ignore[arg-type]
    assert slow.load == pytest.approx(normal.load * 1.5)
    assert slow.required_minutes > normal.required_minutes


def test_small_shares_are_batched_into_real_sessions() -> None:
    # Five courses needing ~3 min/day each: instead of five 3-minute slivers
    # (or nothing at all), the day gets whole 20-minute chunks.
    cids = [f"c{k}" for k in range(5)]
    chs = [ch for cid in cids for ch in chapters(cid, [60.0, 60.0, 60.0])]
    plan = plan_day(
        today=TODAY,
        semester=SEMESTER,
        courses=[course(c) for c in cids],
        chapters=chs,
        events=[],
        capacity=EVERY_DAY_120,
        config=PlannerConfig(offer_ahead=False),
    )
    ideal = plan.load * 120
    assert ideal < 5 * 20
    assert plan.required_minutes >= ideal  # pooled and rounded up, never silently dropped
    assert all(i.minutes >= 20 or i.finishes_chapter for i in plan.items)
    # The courses furthest behind get the chunks.
    planned = {i.course_id for i in plan.items}
    assert 1 <= len(planned) < 5


def test_default_coverage_follows_the_calendar() -> None:
    mid = SEMESTER.start + (SEMESTER.end - SEMESTER.start) / 2
    pt = Event("e", "c1", EventKind.PROGRESS_TEST, "PT", mid)
    assert default_coverage(pt, 10, SEMESTER) == 5
    fe = Event("f", "c1", EventKind.FINAL_EXAM, "FE", SEMESTER.start + timedelta(days=3))
    assert default_coverage(fe, 10, SEMESTER) == 10
    explicit = replace(pt, covers_through_order=3)
    assert default_coverage(explicit, 10, SEMESTER) == 3


def test_targets_include_an_implicit_end_of_semester_target() -> None:
    chs = chapters("c1", [60.0] * 4)
    events = [event("c1", EventKind.PROGRESS_TEST, TODAY + timedelta(days=20), covers=2)]
    targets = course_targets("c1", chs, events, TODAY, SEMESTER, PlannerConfig())
    assert [t.event_id for t in targets] == [events[0].id, None]
    assert targets[0].target == events[0].due - timedelta(days=1)


def test_past_and_done_events_are_ignored() -> None:
    chs = chapters("c1", [60.0] * 4)
    events = [
        event("c1", EventKind.QUIZ, TODAY - timedelta(days=1), covers=1, eid="past"),
        replace(
            event("c1", EventKind.PROGRESS_TEST, TODAY + timedelta(days=9), covers=2, eid="done"), done=True
        ),
    ]
    targets = course_targets("c1", chs, events, TODAY, SEMESTER, PlannerConfig())
    assert [t.event_id for t in targets] == [None]


def test_completed_and_skipped_chapters_are_never_planned() -> None:
    chs = chapters("c1", [60.0] * 4)
    chs[0] = replace(chs[0], status=ChapterStatus.COMPLETED, remaining_baseline=0.0)
    chs[1] = replace(chs[1], status=ChapterStatus.SKIPPED)
    plan = plan_day(
        today=SEMESTER.end - timedelta(days=4),
        semester=SEMESTER,
        courses=[course("c1")],
        chapters=chs,
        events=[],
        capacity=EVERY_DAY_120,
    )
    planned = {i.chapter_id for i in plan.items}
    assert planned and planned <= {"c1-ch3", "c1-ch4"}


def test_plan_is_deterministic() -> None:
    chs = chapters("a", [90.0] * 5) + chapters("b", [45.0] * 9)
    kwargs = {
        "today": TODAY,
        "semester": SEMESTER,
        "courses": [course("a"), course("b")],
        "chapters": chs,
        "events": [event("b", EventKind.PROGRESS_TEST, TODAY + timedelta(days=12))],
        "capacity": EVERY_DAY_120,
    }
    assert plan_day(**kwargs) == plan_day(**kwargs)  # type: ignore[arg-type]


# ----------------------------------------------------------------------------- properties


@st.composite
def semesters(draw: st.DrawFn) -> dict[str, object]:
    length = draw(st.integers(min_value=60, max_value=100))
    window = SemesterWindow(SEMESTER.start, SEMESTER.start + timedelta(days=length))
    weekday = tuple(draw(st.lists(st.sampled_from([0, 60, 90, 120, 180, 240]), min_size=7, max_size=7)))
    assume(sum(weekday) >= 300)
    capacity = Capacity(weekday)  # type: ignore[arg-type]
    n_courses = draw(st.integers(min_value=1, max_value=5))
    courses, chs, events = [], [], []
    for k in range(n_courses):
        cid = f"c{k}"
        minutes = draw(st.lists(st.integers(min_value=20, max_value=240), min_size=2, max_size=12))
        courses.append(course(cid))
        chs.extend(chapters(cid, [float(m) for m in minutes]))
        if draw(st.booleans()):
            due = window.start + timedelta(days=draw(st.integers(min_value=10, max_value=length - 15)))
            events.append(
                event(
                    cid,
                    EventKind.PROGRESS_TEST,
                    due,
                    covers=draw(st.integers(min_value=1, max_value=len(minutes))),
                )
            )
        final = window.end - timedelta(days=draw(st.integers(min_value=0, max_value=7)))
        events.append(event(cid, EventKind.FINAL_EXAM, final))
    return {"semester": window, "capacity": capacity, "courses": courses, "chapters": chs, "events": events}


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(semesters())
def test_following_the_required_plan_meets_every_deadline_when_load_fits(case: dict[str, object]) -> None:
    """The core guarantee: if the semester fits, doing only the required items meets all deadlines."""
    semester = case["semester"]
    assert isinstance(semester, SemesterWindow)
    first = plan_day(today=semester.start, **case)  # type: ignore[arg-type]
    assume(first.load <= 0.95)
    days = forecast(today=semester.start, **case)  # type: ignore[arg-type]

    # Rebuild the remaining work after each day to check every deadline.
    from studyflow.domain.forecast import apply_items  # local: only needed here

    state = list(case["chapters"])  # type: ignore[call-overload]
    remaining_at: dict[date, dict[str, float]] = {}
    for d in days:
        plan = plan_day(today=d.day, chapters=state, **{k: v for k, v in case.items() if k != "chapters"})  # type: ignore[arg-type]
        done: dict[str, float] = {}
        for item in plan.items:
            if item.kind is ItemKind.REQUIRED:
                done[item.chapter_id] = done.get(item.chapter_id, 0.0) + item.baseline_minutes
        state = apply_items(state, done)
        remaining_at[d.day] = {c.id: c.remaining_baseline for c in state}

    for ev in case["events"]:  # type: ignore[attr-defined]
        assert isinstance(ev, Event)
        covers = ev.covers_through_order or max(
            c.order for c in case["chapters"] if c.course_id == ev.course_id
        )  # type: ignore[attr-defined]
        left = sum(
            remaining_at[ev.due][c.id]
            for c in case["chapters"]  # type: ignore[attr-defined]
            if c.course_id == ev.course_id and c.order <= covers
        )
        assert left <= 1.0, f"{ev.title} due {ev.due}: {left:.1f} baseline minutes still open"


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(semesters(), st.integers(min_value=0, max_value=59), st.integers(min_value=0, max_value=300))
def test_plan_respects_today_capacity_and_order(case: dict[str, object], offset: int, studied: int) -> None:
    semester = case["semester"]
    assert isinstance(semester, SemesterWindow)
    day = semester.start + timedelta(days=offset)
    plan = plan_day(today=day, studied_today=studied, **case)  # type: ignore[arg-type]
    granularity = PlannerConfig().granularity
    assert plan.required_minutes + plan.ahead_minutes <= plan.available + granularity + 1
    seen: dict[str, int] = {}
    for item in plan.items:
        order = int(item.chapter_id.rsplit("ch", 1)[1])
        assert order >= seen.get(item.course_id, 0), "chapters must stay in syllabus order"
        seen[item.course_id] = order
        assert item.minutes > 0
        assert item.baseline_minutes > 0
