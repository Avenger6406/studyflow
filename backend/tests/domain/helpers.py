from __future__ import annotations

from datetime import date

from studyflow.domain.planner import SemesterWindow
from studyflow.domain.types import Capacity, Chapter, Course, Event, EventKind

SEMESTER = SemesterWindow(start=date(2026, 9, 7), end=date(2026, 11, 29))
EVERY_DAY_120 = Capacity((120, 120, 120, 120, 120, 120, 120))


def course(cid: str = "c1", code: str | None = None) -> Course:
    return Course(id=cid, code=code or cid.upper(), name=f"Course {cid}")


def chapters(cid: str, minutes: list[float]) -> list[Chapter]:
    return [
        Chapter(
            id=f"{cid}-ch{i + 1}",
            course_id=cid,
            order=i + 1,
            title=f"{cid} chapter {i + 1}",
            baseline_minutes=m,
            remaining_baseline=m,
        )
        for i, m in enumerate(minutes)
    ]


def event(
    cid: str,
    kind: EventKind,
    due: date,
    covers: int | None = None,
    eid: str | None = None,
) -> Event:
    return Event(
        id=eid or f"{cid}-{kind.value}-{due.isoformat()}",
        course_id=cid,
        kind=kind,
        title=f"{cid} {kind.value}",
        due=due,
        covers_through_order=covers,
    )
