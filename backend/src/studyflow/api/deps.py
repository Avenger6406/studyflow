from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from studyflow.models import AuthSession, Semester, User
from studyflow.security.tokens import SESSION_COOKIE, hash_token
from studyflow.services.context import AppContext
from studyflow.timeutil import aware as _aware


def get_ctx(request: Request) -> AppContext:
    ctx: AppContext = request.app.state.ctx
    return ctx


def get_db(ctx: Annotated[AppContext, Depends(get_ctx)]) -> Iterator[Session]:
    yield from ctx.db.session()


Ctx = Annotated[AppContext, Depends(get_ctx)]
DB = Annotated[Session, Depends(get_db)]


def client_ip(request: Request, ctx: AppContext) -> str:
    hops = ctx.settings.trusted_proxies
    forwarded = request.headers.get("x-forwarded-for")
    if hops > 0 and forwarded:
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if len(parts) >= hops:
            return parts[-hops]
    return request.client.host if request.client else "unknown"


def current_user(request: Request, ctx: Ctx, db: DB) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    now = ctx.now()
    if session is None or _aware(session.expires_at) <= now:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has expired. Please sign in again.")
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    # Sliding expiry, written at most once an hour.
    if now - _aware(session.last_seen_at) > timedelta(hours=1):
        session.last_seen_at = now
        session.expires_at = now + timedelta(days=ctx.settings.session_days)
        db.commit()
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def optional_user(request: Request, ctx: Ctx, db: DB) -> User | None:
    """The signed-in user, or None for a visitor (no error)."""
    try:
        return current_user(request, ctx, db)
    except HTTPException:
        return None


OptionalUser = Annotated[User | None, Depends(optional_user)]


def current_semester(user: CurrentUser, db: DB) -> Semester:
    semester = db.scalar(select(Semester).where(Semester.user_id == user.id))
    if semester is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Set up your semester first.")
    return semester


CurrentSemester = Annotated[Semester, Depends(current_semester)]
