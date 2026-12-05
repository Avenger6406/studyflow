"""Core value types shared by the planner, the calibration and the simulations.

The domain package is pure Python: no database, no web framework, no clock.
Every function takes ``today`` explicitly, which is what makes the planner
deterministic and easy to test and simulate.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum


class ChapterStatus(StrEnum):
    """Stored status of a learning task (one chapter of a course).

    Mapping to the SRS v1 state diagram: ``pending`` = Generated / Delayed,
    ``in_progress`` = In Progress, ``completed`` = Completed and
    ``skipped`` = Abandoned (the Skip action). "Available" is not stored: a
    pending chapter is available when today's plan contains it.
    """

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    SKIPPED = "skipped"


class EventKind(StrEnum):
    QUIZ = "quiz"
    PROGRESS_TEST = "progress_test"
    PRACTICAL_EXAM = "practical_exam"
    FINAL_EXAM = "final_exam"
    ASSIGNMENT = "assignment"
    PROJECT = "project"
    PRESENTATION = "presentation"
    REPORT = "report"
    VIDEO = "video"
    OTHER = "other"


#: Events that need chapters learned before them: the planner paces toward these.
MILESTONE_KINDS: frozenset[EventKind] = frozenset(
    {EventKind.QUIZ, EventKind.PROGRESS_TEST, EventKind.PRACTICAL_EXAM, EventKind.FINAL_EXAM}
)

#: Open-ended deliverables: shown as persistent reminders, never turned into study minutes (SRS BR02).
REMINDER_KINDS: frozenset[EventKind] = frozenset(
    {
        EventKind.ASSIGNMENT,
        EventKind.PROJECT,
        EventKind.PRESENTATION,
        EventKind.REPORT,
        EventKind.VIDEO,
        EventKind.OTHER,
    }
)

#: Days of review left free before an event: chapters should be finished this early.
DEFAULT_BUFFER_DAYS: Mapping[EventKind, int] = {
    EventKind.FINAL_EXAM: 3,
    EventKind.PRACTICAL_EXAM: 2,
    EventKind.PROGRESS_TEST: 1,
    EventKind.QUIZ: 1,
}


@dataclass(frozen=True, slots=True)
class Course:
    id: str
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class Chapter:
    """One learning task. Minutes are *baseline* minutes, i.e. before the student's pace factor."""

    id: str
    course_id: str
    order: int
    title: str
    baseline_minutes: float
    remaining_baseline: float
    status: ChapterStatus = ChapterStatus.PENDING
    delay_count: int = 0
    postponed_until: date | None = None

    @property
    def is_open(self) -> bool:
        return (
            self.status in (ChapterStatus.PENDING, ChapterStatus.IN_PROGRESS)
            and self.remaining_baseline > 0.5
        )


@dataclass(frozen=True, slots=True)
class Event:
    id: str
    course_id: str | None
    kind: EventKind
    title: str
    due: date
    covers_through_order: int | None = None
    weight_percent: float | None = None
    done: bool = False

    @property
    def is_milestone(self) -> bool:
        return self.kind in MILESTONE_KINDS or (
            self.covers_through_order is not None and self.course_id is not None
        )


@dataclass(frozen=True, slots=True)
class Capacity:
    """Minutes the student can study on each weekday (Mon..Sun), plus one-off overrides."""

    weekday_minutes: tuple[int, int, int, int, int, int, int]
    overrides: Mapping[date, int] = field(default_factory=dict)

    def on(self, day: date) -> int:
        if day in self.overrides:
            return max(0, int(self.overrides[day]))
        return max(0, int(self.weekday_minutes[day.weekday()]))

    def between(self, start: date, end: date) -> int:
        """Total minutes from ``start`` to ``end``, both inclusive. Empty range gives 0."""
        if end < start:
            return 0
        days = (end - start).days + 1
        full_weeks, rest = divmod(days, 7)
        total = full_weeks * sum(max(0, m) for m in self.weekday_minutes)
        for i in range(rest):
            total += max(0, self.weekday_minutes[(start.weekday() + i) % 7])
        for day, minutes in self.overrides.items():
            if start <= day <= end:
                total += max(0, int(minutes)) - max(0, self.weekday_minutes[day.weekday()])
        return total

    def average_per_day(self, start: date, days: int) -> float:
        if days <= 0:
            return 0.0
        return self.between(start, start + timedelta(days=days - 1)) / days
