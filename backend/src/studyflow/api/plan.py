"""Today's plan and study sessions (SRS UC06, UC07, UC10, UC13)."""

from __future__ import annotations

from fastapi import APIRouter, status

from studyflow import schemas as s
from studyflow.api.deps import DB, Ctx, CurrentSemester, CurrentUser
from studyflow.services import study
from studyflow.services.insights import insights
from studyflow.services.planning import session_out, today_view

router = APIRouter(tags=["plan"])


@router.get("/today")
def get_today(user: CurrentUser, semester: CurrentSemester, ctx: Ctx, db: DB) -> s.TodayOut:
    return today_view(ctx, db, user, semester)


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def start_session(
    body: s.StartSessionIn, user: CurrentUser, semester: CurrentSemester, ctx: Ctx, db: DB
) -> s.SessionOut:
    del semester
    return session_out(study.start(ctx, db, user, body.chapter_id, body.planned_minutes))


@router.post("/sessions/{session_id}/finish")
def finish_session(
    session_id: str, body: s.FinishSessionIn, user: CurrentUser, ctx: Ctx, db: DB
) -> s.SessionOut:
    return session_out(study.finish(ctx, db, user, session_id, body.outcome, body.actual_minutes))


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_session(session_id: str, user: CurrentUser, db: DB) -> None:
    study.cancel(db, user, session_id)


@router.post("/chapters/{chapter_id}/postpone")
def postpone(
    chapter_id: str, body: s.PostponeIn, user: CurrentUser, semester: CurrentSemester, ctx: Ctx, db: DB
) -> s.TodayOut:
    study.postpone(ctx, db, user, chapter_id, body.days)
    return today_view(ctx, db, user, semester)


@router.get("/insights")
def get_insights(user: CurrentUser, semester: CurrentSemester, ctx: Ctx, db: DB) -> s.InsightsOut:
    return insights(ctx, db, user, semester)
