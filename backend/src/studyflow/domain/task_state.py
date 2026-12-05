"""Learning task (chapter) lifecycle, as an explicit transition table.

This is the v2 version of the SRS state diagram. Two changes from v1:

* "Re-Prioritizing" is an activity (the planner re-running), not a state, so it
  is not stored. Every transition below triggers a re-plan.
* A completed chapter can be reopened, to undo a mis-click. The planner still
  never schedules completed chapters (v1 BR01).
"""

from __future__ import annotations

from enum import StrEnum

from studyflow.domain.types import ChapterStatus


class Action(StrEnum):
    START = "start"
    FINISH_CHAPTER = "finish_chapter"  # "End" + the chapter is done
    FINISH_PART = "finish_part"  # "End" + today's part is done, chapter continues another day
    STOP = "stop"  # "Abandon": stopped early, progress estimated from the time spent
    CANCEL = "cancel"  # session discarded, nothing recorded
    POSTPONE = "postpone"  # "Delay": not today
    SKIP = "skip"  # removed from the plan (e.g. not in the exam scope)
    RESTORE = "restore"
    REOPEN = "reopen"


TRANSITIONS: dict[tuple[ChapterStatus, Action], ChapterStatus] = {
    (ChapterStatus.PENDING, Action.START): ChapterStatus.IN_PROGRESS,
    (ChapterStatus.PENDING, Action.POSTPONE): ChapterStatus.PENDING,
    (ChapterStatus.PENDING, Action.SKIP): ChapterStatus.SKIPPED,
    (ChapterStatus.IN_PROGRESS, Action.FINISH_CHAPTER): ChapterStatus.COMPLETED,
    (ChapterStatus.IN_PROGRESS, Action.FINISH_PART): ChapterStatus.PENDING,
    (ChapterStatus.IN_PROGRESS, Action.STOP): ChapterStatus.PENDING,
    (ChapterStatus.IN_PROGRESS, Action.CANCEL): ChapterStatus.PENDING,
    (ChapterStatus.SKIPPED, Action.RESTORE): ChapterStatus.PENDING,
    (ChapterStatus.COMPLETED, Action.REOPEN): ChapterStatus.PENDING,
}


class InvalidTransition(ValueError):
    def __init__(self, status: ChapterStatus, action: Action) -> None:
        super().__init__(
            f"Cannot {action.value.replace('_', ' ')} a chapter that is {status.value.replace('_', ' ')}"
        )
        self.status = status
        self.action = action


def next_status(status: ChapterStatus, action: Action) -> ChapterStatus:
    try:
        return TRANSITIONS[(status, action)]
    except KeyError:
        raise InvalidTransition(status, action) from None


def allowed_actions(status: ChapterStatus) -> list[Action]:
    return [action for (state, action) in TRANSITIONS if state is status]
