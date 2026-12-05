"""AI import (SRS UC04, redesigned) and the student's own AI key."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status

from studyflow import schemas as s
from studyflow.api.deps import DB, Ctx, CurrentSemester, CurrentUser
from studyflow.security.tokens import key_hint
from studyflow.services import courses as course_service
from studyflow.services.importer import extract, operator_imports_this_month

router = APIRouter(prefix="/import", tags=["import"])
settings_router = APIRouter(prefix="/settings/ai", tags=["settings"])


@router.post("/extract")
def extract_draft(
    user: CurrentUser,
    semester: CurrentSemester,
    ctx: Ctx,
    db: DB,
    images: Annotated[list[UploadFile] | None, File()] = None,
    text: Annotated[str | None, Form(max_length=60_000)] = None,
    expected_codes: Annotated[str, Form(max_length=200)] = "",
) -> s.ImportDraftOut:
    del semester
    limit = ctx.settings.max_upload_bytes
    blobs: list[bytes] = []
    for upload in images or []:
        data = upload.file.read(limit + 1)  # read at most one byte past the limit
        blobs.append(data)
    codes = [c for c in expected_codes.replace(";", ",").split(",") if c.strip()]
    return extract(ctx, db, user, blobs, text, codes)


@router.post("/commit")
def commit(
    body: s.ImportCommitIn, user: CurrentUser, semester: CurrentSemester, ctx: Ctx, db: DB
) -> s.ImportCommitOut:
    new = [c for c in body.courses if not any(x.code == c.code for x in semester.courses)]
    scale = course_service.ensure_scale(ctx, semester, new) if new else semester.baseline_scale
    created, updated, events, shared = [], [], 0, 0
    for data in body.courses:
        existing = next((x for x in semester.courses if x.code == data.code), None)
        if existing is None:
            _, n = course_service.create_course(db, semester, data, scale)
            created.append(data.code)
        else:
            n = course_service.add_assessments(semester, existing, data.assessments)
            updated.append(data.code)
        events += n
        if body.share_to_catalog and body.document_type == "syllabus" and not body.contains_personal_data:
            course_service.share_to_catalog(db, data)
            shared += 1
    db.commit()
    return s.ImportCommitOut(created=created, updated=updated, events_created=events, shared=shared)


@settings_router.get("")
def ai_status(user: CurrentUser, ctx: Ctx, db: DB) -> s.AIStatusOut:
    used, spent = operator_imports_this_month(ctx, db, user)
    settings = ctx.settings
    operator_model = {"gemini": settings.gemini_model, "openai": settings.openai_model}.get(
        settings.ai_provider, settings.ai_provider
    )
    return s.AIStatusOut(
        operator_provider=settings.ai_provider
        if settings.ai_provider != "gemini" or settings.gemini_api_key
        else "disabled",
        operator_model=operator_model,
        own_key=bool(user.ai_key_encrypted),
        own_provider=user.ai_provider,
        own_key_hint=user.ai_key_hint,
        own_model=user.ai_model,
        imports_this_month=used,
        monthly_quota=settings.import_monthly_quota,
        spent_usd_this_month=round(spent, 4),
    )


@settings_router.put("")
def set_own_key(body: s.AIKeyIn, user: CurrentUser, ctx: Ctx, db: DB) -> s.AIStatusOut:
    if user.is_demo:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Create a free account to use your own key.")
    user.ai_provider = body.provider
    user.ai_key_encrypted = ctx.keybox.seal(body.api_key)
    user.ai_key_hint = key_hint(body.api_key)
    user.ai_model = body.model
    db.commit()
    return ai_status(user, ctx, db)


@settings_router.delete("")
def delete_own_key(user: CurrentUser, ctx: Ctx, db: DB) -> s.AIStatusOut:
    user.ai_provider = user.ai_key_encrypted = user.ai_key_hint = user.ai_model = None
    db.commit()
    return ai_status(user, ctx, db)
