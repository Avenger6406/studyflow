from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest

from studyflow.domain.reminders import Urgency, sort_key, urgency
from studyflow.domain.task_state import Action, InvalidTransition, allowed_actions, next_status
from studyflow.domain.types import Capacity, ChapterStatus, Event, EventKind
from studyflow.domain.workload import baseline_scale, chapter_baselines

TODAY = date(2026, 11, 2)


@pytest.mark.parametrize(
    ("status", "action", "expected"),
    [
        (ChapterStatus.PENDING, Action.START, ChapterStatus.IN_PROGRESS),
        (ChapterStatus.IN_PROGRESS, Action.FINISH_CHAPTER, ChapterStatus.COMPLETED),
        (ChapterStatus.IN_PROGRESS, Action.FINISH_PART, ChapterStatus.PENDING),
        (ChapterStatus.IN_PROGRESS, Action.STOP, ChapterStatus.PENDING),
        (ChapterStatus.PENDING, Action.POSTPONE, ChapterStatus.PENDING),
        (ChapterStatus.PENDING, Action.SKIP, ChapterStatus.SKIPPED),
        (ChapterStatus.SKIPPED, Action.RESTORE, ChapterStatus.PENDING),
        (ChapterStatus.COMPLETED, Action.REOPEN, ChapterStatus.PENDING),
    ],
)
def test_allowed_transitions(status: ChapterStatus, action: Action, expected: ChapterStatus) -> None:
    assert next_status(status, action) is expected


@pytest.mark.parametrize(
    ("status", "action"),
    [
        (ChapterStatus.COMPLETED, Action.START),
        (ChapterStatus.COMPLETED, Action.POSTPONE),
        (ChapterStatus.SKIPPED, Action.START),
        (ChapterStatus.PENDING, Action.FINISH_CHAPTER),
        (ChapterStatus.IN_PROGRESS, Action.SKIP),
    ],
)
def test_forbidden_transitions_raise(status: ChapterStatus, action: Action) -> None:
    with pytest.raises(InvalidTransition):
        next_status(status, action)


def test_completed_chapter_can_only_be_reopened() -> None:
    assert allowed_actions(ChapterStatus.COMPLETED) == [Action.REOPEN]


def _ev(days: int, done: bool = False) -> Event:
    return Event("e", "c1", EventKind.PROJECT, "Group project", TODAY + timedelta(days=days), done=done)


@pytest.mark.parametrize(
    ("days", "expected"),
    [
        (30, Urgency.QUIET),
        (14, Urgency.NOTICE),
        (8, Urgency.NOTICE),
        (7, Urgency.WARNING),
        (3, Urgency.URGENT),
        (0, Urgency.URGENT),
        (-1, Urgency.OVERDUE),
    ],
)
def test_reminders_get_louder_as_the_deadline_approaches(days: int, expected: Urgency) -> None:
    assert urgency(_ev(days), TODAY) is expected


def test_done_reminders_go_quiet_and_sort_last() -> None:
    done = replace(_ev(1), done=True)
    assert urgency(done, TODAY) is Urgency.DONE
    assert sorted([done, _ev(20), _ev(-2)], key=lambda e: sort_key(e, TODAY))[0].due < TODAY


def test_baseline_scale_fits_the_semester_into_available_time() -> None:
    # Five courses x 100 h of syllabus self-study vs 2 h/day for 70 days.
    scale = baseline_scale(5 * 100 * 60, 120 * 70)
    assert scale == pytest.approx(0.8 * 120 * 70 / 30000)
    assert baseline_scale(1000, 100_000) == 1.0  # never inflate a light semester
    assert baseline_scale(0, 1000) == 1.0


def test_chapter_baselines_follow_weights_and_sum_to_the_course() -> None:
    parts = chapter_baselines(600, [1, 2, 1, 0])
    assert sum(parts) == pytest.approx(600)
    assert parts[1] == pytest.approx(2 * parts[0])
    assert chapter_baselines(600, []) == []


def test_capacity_between_matches_day_by_day_sum() -> None:
    cap = Capacity((60, 90, 0, 120, 30, 200, 0), overrides={date(2026, 11, 5): 0, date(2026, 11, 8): 45})
    start, end = date(2026, 11, 1), date(2026, 12, 3)
    naive = sum(cap.on(start + timedelta(days=i)) for i in range((end - start).days + 1))
    assert cap.between(start, end) == naive
    assert cap.between(end, start) == 0
