"""Initial workload: turning syllabus self-study hours into baseline minutes per chapter.

FPT syllabi list around 100 self-study hours per 3-credit course, so five
courses in a ten-week term add up to seven hours a day. Nobody studies that
much, and a planner that believes it reports "overloaded" on day one. v2 keeps
the syllabus hours as a *relative* signal (a heavier course gets more time) but
scales the total so the first plan uses a fixed share of the student's time,
measured with the real planner and the real deadlines (exams, review days).
The pace calibration then corrects each course from real sessions.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import TYPE_CHECKING

from studyflow.domain.types import Capacity, Chapter, Course, Event

if TYPE_CHECKING:
    from studyflow.domain.planner import SemesterWindow

DEFAULT_HEADROOM = 0.8
"""Plan to use at most 80 % of the available time, leaving room for slow weeks."""

TARGET_LOAD = 0.7
"""The first plan should need 70 % of the student's time. Students do roughly 80-90 % of
what they plan and some will be slower than the baseline; 30 % slack absorbs both."""

FALLBACK_SELF_STUDY_HOURS = 60.0
"""Used when a syllabus does not state self-study hours."""


def baseline_scale(
    syllabus_minutes: float, capacity_minutes: float, headroom: float = DEFAULT_HEADROOM
) -> float:
    """Factor applied to every syllabus minute so the semester fits the student's time."""
    if syllabus_minutes <= 0 or capacity_minutes <= 0:
        return 1.0
    return min(1.0, headroom * capacity_minutes / syllabus_minutes)


def chapter_baselines(course_minutes: float, weights: Sequence[float]) -> list[float]:
    """Split a course's (scaled) minutes across its chapters by relative weight."""
    if not weights:
        return []
    clean = [w if w > 0 else 1.0 for w in weights]
    total = sum(clean)
    return [course_minutes * w / total for w in clean]


def fit_scale(
    *,
    today: date,
    semester: SemesterWindow,
    courses: Sequence[Course],
    chapters: Sequence[Chapter],
    events: Sequence[Event],
    capacity: Capacity,
    target_load: float = TARGET_LOAD,
) -> float:
    """Scale for syllabus minutes so the planner's load on ``today`` equals ``target_load``.

    ``chapters`` carry unscaled syllabus minutes. Load is linear in work, so one
    planner evaluation at scale 1 gives the answer. Never scales up (a light
    semester stays light).
    """
    from studyflow.domain.planner import PlannerConfig, compute_paces

    _, load = compute_paces(
        today=today,
        semester=semester,
        courses=courses,
        chapters=chapters,
        events=events,
        capacity=capacity,
        pace={},
        config=PlannerConfig(),
    )
    if not load or load <= 0 or load == float("inf"):
        return 1.0
    return min(1.0, target_load / load)
