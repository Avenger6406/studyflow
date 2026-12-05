"""Persistent reminders for open-ended deliverables (projects, presentations, reports).

SRS 2.5: these are not turned into study minutes, because their effort cannot
be estimated from a syllabus. Instead they stay visible and get louder as the
deadline approaches.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from studyflow.domain.types import Event


class Urgency(StrEnum):
    DONE = "done"
    QUIET = "quiet"  # more than two weeks away
    NOTICE = "notice"  # 8-14 days
    WARNING = "warning"  # 4-7 days
    URGENT = "urgent"  # 0-3 days
    OVERDUE = "overdue"


def urgency(event: Event, today: date) -> Urgency:
    if event.done:
        return Urgency.DONE
    days = (event.due - today).days
    if days < 0:
        return Urgency.OVERDUE
    if days <= 3:
        return Urgency.URGENT
    if days <= 7:
        return Urgency.WARNING
    if days <= 14:
        return Urgency.NOTICE
    return Urgency.QUIET


_ORDER = [Urgency.OVERDUE, Urgency.URGENT, Urgency.WARNING, Urgency.NOTICE, Urgency.QUIET, Urgency.DONE]


def sort_key(event: Event, today: date) -> tuple[int, date]:
    return _ORDER.index(urgency(event, today)), event.due
