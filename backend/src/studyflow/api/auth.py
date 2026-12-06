from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import delete, select

from studyflow import models as m
from studyflow import schemas as s
from studyflow.ai.schema import clean_text
from studyflow.api.deps import DB, Ctx, CurrentUser, OptionalUser, client_ip
from studyflow.security.passwords import hash_password, needs_rehash, password_problem, verify_password
from studyflow.security.tokens import SESSION_COOKIE, hash_token, new_session_token
from studyflow.services.context import AppContext
from studyflow.services.seed import create_demo_user

router = APIRouter(prefix="/auth", tags=["auth"])


def _limit(ctx: AppContext, key: str, limit: int, window: float, message: str) -> None:
    retry = ctx.limiter.hit(key, limit, window)
    if retry is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, message, headers={"Retry-After": str(int(retry) + 1)}
        )


def _start_session(ctx: AppContext, db: DB, user: m.User, response: Response) -> None:
    token = new_session_token()
    now = ctx.now()
    db.add(
        m.AuthSession(
            user_id=user.id,
            token_hash=hash_token(token),
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(days=ctx.settings.session_days),
        )
    )
    db.commit()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=ctx.settings.session_days * 86400,
        httponly=True,
        secure=ctx.settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def user_out(user: m.User) -> s.UserOut:
    return s.UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_demo=user.is_demo,
        onboarded=bool(user.semester and user.semester.onboarded),
        has_ai_key=bool(user.ai_key_encrypted),
    )


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: s.RegisterIn, request: Request, response: Response, ctx: Ctx, db: DB) -> s.UserOut:
    _limit(
        ctx, f"register:{client_ip(request, ctx)}", 10, 3600, "Too many sign-ups from here. Try again later."
    )
    email = body.email.lower()
    problem = password_problem(body.password, email)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)
    if db.scalar(select(m.User).where(m.User.email == email)):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email already exists. Sign in instead."
        )
    user = m.User(email=email, display_name=body.display_name, password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    _start_session(ctx, db, user, response)
    return user_out(user)


@router.post("/login")
def login(body: s.LoginIn, request: Request, response: Response, ctx: Ctx, db: DB) -> s.UserOut:
    email = body.email.lower()
    _limit(
        ctx,
        f"login-ip:{client_ip(request, ctx)}",
        30,
        900,
        "Too many sign-in attempts. Try again in a few minutes.",
    )
    _limit(ctx, f"login-email:{email}", 8, 900, "Too many sign-in attempts. Try again in a few minutes.")
    user = db.scalar(select(m.User).where(m.User.email == email, m.User.is_demo.is_(False)))
    if not verify_password(user.password_hash if user else None, body.password) or user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email or password is incorrect.")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    _start_session(ctx, db, user, response)
    return user_out(user)


@router.post("/demo", status_code=status.HTTP_201_CREATED)
def demo(request: Request, response: Response, ctx: Ctx, db: DB) -> s.UserOut:
    if not ctx.settings.demo_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The demo is not available on this server.")
    _limit(
        ctx, f"demo:{client_ip(request, ctx)}", 10, 3600, "Too many demo sessions from here. Try again later."
    )
    cutoff = ctx.now() - timedelta(hours=ctx.settings.demo_ttl_hours)
    db.execute(delete(m.User).where(m.User.is_demo.is_(True), m.User.created_at < cutoff))
    user = create_demo_user(ctx, db)
    _start_session(ctx, db, user, response)
    return user_out(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: DB) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        db.execute(delete(m.AuthSession).where(m.AuthSession.token_hash == hash_token(token)))
        db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me")
def me(user: CurrentUser) -> s.UserOut:
    return user_out(user)


@router.get("/session")
def session_state(user: OptionalUser) -> s.SessionStateOut:
    """Who is signed in, if anyone. Always 200: a visitor is not an error worth logging in the browser."""
    return s.SessionStateOut(user=user_out(user) if user else None)


@router.patch("/me")
def update_profile(body: s.ProfileUpdate, user: CurrentUser, db: DB) -> s.UserOut:
    user.display_name = clean_text(body.display_name, 80) or user.display_name
    db.commit()
    return user_out(user)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: s.PasswordChange, request: Request, response: Response, user: CurrentUser, ctx: Ctx, db: DB
) -> None:
    if user.is_demo:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The demo account has no password.")
    _limit(ctx, f"password:{user.id}", 5, 900, "Too many attempts. Try again later.")
    if not verify_password(user.password_hash, body.current_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Your current password is incorrect.")
    problem = password_problem(body.new_password, user.email)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problem)
    user.password_hash = hash_password(body.new_password)
    # Sign out everywhere else: drop every session, then start a fresh one here.
    db.execute(delete(m.AuthSession).where(m.AuthSession.user_id == user.id))
    db.commit()
    _start_session(ctx, db, user, response)
    del request


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(response: Response, user: CurrentUser, db: DB) -> None:
    """Right to erasure: everything the user owns is removed by cascade."""
    db.delete(user)
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
