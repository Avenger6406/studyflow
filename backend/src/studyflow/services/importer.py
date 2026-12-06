"""AI-assisted import: screenshot or pasted text -> reviewed draft -> courses and events.

Who pays for the tokens (docs/cost-model.md):

1. The shared catalog: a syllabus is the same for every student in a course, so
   once one student has imported and confirmed it, everyone else adds the course
   from the catalog without a model call.
2. Bring your own key: a student's own Gemini key (the free tier is enough for
   a semester) is used before the operator's, and is not counted in any quota.
3. Operator key with a monthly quota per student, or a local model (Ollama)
   that costs nothing per call.
4. Without any model, pasted text still works through the rule-based parser.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from studyflow import models as m
from studyflow import schemas as s
from studyflow.ai.images import CleanImage, ImageRejected, clean_image
from studyflow.ai.pricing import estimate_cost
from studyflow.ai.prompts import PROMPT_VERSION, SYSTEM, user_prompt
from studyflow.ai.providers import (
    ExtractionProvider,
    GeminiProvider,
    OpenAICompatibleProvider,
    ProviderError,
    ProviderResult,
    ReplayProvider,
)
from studyflow.ai.rule_based import RuleBasedProvider
from studyflow.ai.schema import MAX_CHAPTERS, Extraction, normalize_code, response_schema
from studyflow.domain.types import EventKind
from studyflow.services.context import AppContext
from studyflow.services.courses import find_catalog


def own_key(ctx: AppContext, user: m.User) -> str | None:
    if not user.ai_key_encrypted:
        return None
    return ctx.keybox.open(user.ai_key_encrypted)


def resolve_provider(ctx: AppContext, user: m.User, has_images: bool) -> tuple[ExtractionProvider, str]:
    """Pick the provider and who pays for it: ('user' | 'operator' | 'none')."""
    settings = ctx.settings
    key = own_key(ctx, user)
    if key and user.ai_provider == "gemini":
        return GeminiProvider(
            key,
            user.ai_model or settings.gemini_model,
            timeout=settings.ai_timeout_seconds,
            thinking_level=settings.gemini_thinking_level,
        ), "user"
    if key and user.ai_provider == "openai":
        return OpenAICompatibleProvider(
            "https://api.openai.com/v1",
            key,
            user.ai_model or settings.openai_model,
            timeout=settings.ai_timeout_seconds,
        ), "user"
    if settings.ai_provider == "gemini" and settings.gemini_api_key:
        return GeminiProvider(
            settings.gemini_api_key.get_secret_value(),
            settings.gemini_model,
            timeout=settings.ai_timeout_seconds,
            thinking_level=settings.gemini_thinking_level,
        ), "operator"
    if settings.ai_provider == "openai":
        secret = settings.openai_api_key.get_secret_value() if settings.openai_api_key else None
        provider = OpenAICompatibleProvider(
            settings.openai_base_url, secret, settings.openai_model, timeout=settings.ai_timeout_seconds
        )
        return provider, ("none" if provider.local else "operator")
    if settings.ai_provider == "replay" and has_images:
        return ReplayProvider(ctx.recordings_dir, PROMPT_VERSION), "none"
    return RuleBasedProvider(), "none"


def month_start(now: datetime) -> datetime:
    return datetime(now.year, now.month, 1, tzinfo=UTC)


def operator_imports_this_month(ctx: AppContext, db: Session, user: m.User) -> tuple[int, float]:
    since = month_start(ctx.now())
    count, cost = db.execute(
        select(func.count(m.AIUsage.id), func.coalesce(func.sum(m.AIUsage.cost_usd), 0.0)).where(
            m.AIUsage.user_id == user.id,
            m.AIUsage.paid_by == "operator",
            m.AIUsage.status == "ok",
            m.AIUsage.created_at >= since,
        )
    ).one()
    return int(count), float(cost)


def extract(
    ctx: AppContext,
    db: Session,
    user: m.User,
    images: list[bytes],
    text: str | None,
    expected_codes: list[str],
) -> s.ImportDraftOut:
    settings = ctx.settings
    text = (text or "").strip() or None
    if not images and not text:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Add a screenshot or paste some text.")
    if len(images) > settings.max_images:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Up to {settings.max_images} images at a time."
        )
    if text and len(text) > settings.max_text_chars:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That text is too long to import at once.")
    try:
        clean: list[CleanImage] = [clean_image(data, settings.max_upload_bytes) for data in images]
    except ImageRejected as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    retry = ctx.limiter.hit(f"import:{user.id}", settings.import_rate_per_hour, 3600)
    if retry is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many imports this hour. Try again later.",
            headers={"Retry-After": str(int(retry) + 1)},
        )

    provider, paid_by = resolve_provider(ctx, user, bool(clean))
    if paid_by == "operator":
        used, _ = operator_imports_this_month(ctx, db, user)
        if used >= settings.import_monthly_quota:
            raise HTTPException(
                status.HTTP_402_PAYMENT_REQUIRED,
                "You've used this month's free AI imports. Add your own Gemini key in Settings "
                "(the free tier is enough), pick your course from the catalog, or paste the syllabus text.",
            )

    semester = user.semester
    today = ctx.today_in(semester.timezone) if semester else ctx.now().date()
    prompt = user_prompt(
        today,
        semester.start_date if semester else None,
        semester.end_date if semester else None,
        [c for c in (normalize_code(x) for x in expected_codes) if c],
    )
    try:
        result = provider.complete(
            system=SYSTEM, prompt=prompt, images=clean, text=text, schema=response_schema()
        )
    except ProviderError as exc:
        _log(db, user, provider, paid_by, None, "error")
        raise HTTPException(exc.status, str(exc)) from exc

    draft = _to_draft(db, user, result, today)
    usage = _log(db, user, provider, paid_by, result, "ok")
    draft.usage = usage
    return draft


def _log(
    db: Session,
    user: m.User,
    provider: ExtractionProvider,
    paid_by: str,
    result: ProviderResult | None,
    outcome: str,
) -> s.UsageOut:
    input_tokens = result.input_tokens if result else 0
    output_tokens = result.output_tokens if result else 0
    model = result.model if result else provider.model
    provider_name = provider.name
    if isinstance(provider, OpenAICompatibleProvider) and provider.local:
        provider_name = "openai-local"
    cost = estimate_cost(model, input_tokens, output_tokens, provider_name)
    db.add(
        m.AIUsage(
            user_id=user.id,
            provider=provider_name,
            model=model,
            paid_by=paid_by,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
            latency_ms=result.latency_ms if result else 0,
            status=outcome,
        )
    )
    db.commit()
    return s.UsageOut(
        provider=provider_name,
        model=model,
        paid_by=paid_by,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost,
        latency_ms=result.latency_ms if result else 0,
    )


def _to_draft(db: Session, user: m.User, result: ProviderResult, today: object) -> s.ImportDraftOut:
    try:
        raw = json.loads(result.text)
        extraction = Extraction.model_validate(raw)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "The AI answer could not be read. Try again or use a clearer screenshot.",
        ) from exc

    warnings = list(extraction.warnings)
    semester = user.semester
    existing = {c.code for c in semester.courses} if semester else set()
    window = (
        (semester.start_date - timedelta(days=45), semester.end_date + timedelta(days=45))
        if semester
        else None
    )
    courses: list[s.DraftCourse] = []
    seen: set[str] = set()
    for course in extraction.courses:
        code = normalize_code(course.code)
        if not code:
            warnings.append(f"Ignored a course with an unreadable code: '{course.code}'.")
            continue
        if code in seen:
            warnings.append(f"{code} appeared twice; kept the first.")
            continue
        seen.add(code)
        chapters = [
            s.DraftChapter(title=ch.title or f"Chapter {i}", weight=ch.weight)
            for i, ch in enumerate(course.chapters[:MAX_CHAPTERS], start=1)
            if ch.title
        ]
        assessments = []
        for a in course.assessments:
            due = a.date
            if due is not None and window is not None and not window[0] <= due <= window[1]:
                warnings.append(
                    f"{code}: ignored the date {due.isoformat()} for '{a.title}', outside your semester."
                )
                due = None
            covers = (
                a.covers_through_chapter
                if a.covers_through_chapter and a.covers_through_chapter <= max(1, len(chapters))
                else None
            )
            assessments.append(
                s.DraftAssessment(
                    kind=a.kind,
                    title=a.title or a.kind.value.replace("_", " ").title(),
                    weight_percent=a.weight_percent,
                    due_date=due,
                    covers_through_chapter=covers,
                )
            )
        weights = [a.weight_percent for a in assessments if a.weight_percent]
        if weights and not 95 <= sum(weights) <= 105:
            warnings.append(
                f"{code}: assessment weights add up to {sum(weights):.0f}%, not 100%. Check them."
            )
        if extraction.document_type == "syllabus" and not chapters:
            warnings.append(f"{code}: no chapters found. Add them before saving.")
        catalog = find_catalog(db, code)
        courses.append(
            s.DraftCourse(
                code=code,
                name=course.name or code,
                self_study_hours=course.self_study_hours,
                chapters=chapters,
                assessments=assessments,
                already_added=code in existing,
                catalog=s.CatalogMatch(entry_id=catalog[0].id, confirmations=catalog[0].confirmations)
                if catalog
                else None,
            )
        )
    if not courses:
        warnings.append("No course was found. Is this a syllabus or an exam schedule?")
    return s.ImportDraftOut(
        document_type=extraction.document_type,
        contains_personal_data=extraction.contains_personal_data,
        courses=courses,
        warnings=warnings,
        usage=s.UsageOut(
            provider="", model="", paid_by="none", input_tokens=0, output_tokens=0, cost_usd=0, latency_ms=0
        ),
    )


def kinds_with_dates_only(draft: s.ImportDraftOut) -> bool:
    return all(not c.chapters and all(a.due_date for a in c.assessments) for c in draft.courses)


__all__ = ["EventKind", "extract", "kinds_with_dates_only", "operator_imports_this_month", "resolve_provider"]
