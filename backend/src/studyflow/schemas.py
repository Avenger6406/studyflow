"""Request and response models of the HTTP API."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from studyflow.ai.schema import clean_text, normalize_code
from studyflow.domain.types import EventKind

Minutes = Annotated[int, Field(ge=0, le=16 * 60)]


class APIModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ------------------------------------------------------------------ auth


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    display_name: str = Field(min_length=1, max_length=80)

    @field_validator("display_name")
    @classmethod
    def _name(cls, v: str) -> str:
        cleaned = clean_text(v, 80)
        if not cleaned:
            raise ValueError("Enter your name.")
        return cleaned


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class UserOut(APIModel):
    id: str
    email: str
    display_name: str
    is_demo: bool
    onboarded: bool = False
    has_ai_key: bool = False


# ------------------------------------------------------------------ semester


class SessionStateOut(BaseModel):
    user: UserOut | None


class SemesterIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    start_date: dt.date
    end_date: dt.date
    timezone: str = "Asia/Ho_Chi_Minh"
    weekday_minutes: list[Minutes] = Field(min_length=7, max_length=7)

    @field_validator("end_date")
    @classmethod
    def _order(cls, v: dt.date, info: object) -> dt.date:
        start = getattr(info, "data", {}).get("start_date")
        if start and v <= start:
            raise ValueError("The semester must end after it starts.")
        if start and (v - start).days > 240:
            raise ValueError("A semester can be at most 240 days long.")
        return v

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Unknown time zone.") from exc
        return v


class CapacityOverrideIn(BaseModel):
    day: dt.date
    minutes: Minutes


class SemesterOut(APIModel):
    id: str
    name: str
    start_date: dt.date
    end_date: dt.date
    timezone: str
    weekday_minutes: list[int]
    capacity_overrides: dict[str, int]
    onboarded: bool
    today: dt.date


# ------------------------------------------------------------------ courses


class ChapterIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    weight: float = Field(default=1.0, ge=0.25, le=4.0)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        return clean_text(v) or "Untitled chapter"


class AssessmentIn(BaseModel):
    kind: EventKind
    title: str = Field(min_length=1, max_length=160)
    weight_percent: float | None = Field(default=None, gt=0, le=100)
    due_date: dt.date | None = None
    covers_through_chapter: int | None = Field(default=None, ge=1, le=60)


class CourseIn(BaseModel):
    code: str
    name: str = Field(default="", max_length=160)
    self_study_hours: float | None = Field(default=None, gt=0, le=400)
    chapters: list[ChapterIn] = Field(min_length=1, max_length=60)
    assessments: list[AssessmentIn] = Field(default_factory=list, max_length=40)

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        code = normalize_code(v)
        if not code:
            raise ValueError("Course codes look like PRP201c or SWT301.")
        return code


class CourseUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


class ChapterOut(APIModel):
    id: str
    order: int
    title: str
    weight: float
    baseline_minutes: float
    remaining_baseline: float
    status: str
    delay_count: int
    postponed_until: dt.date | None
    progress: float


class CourseOut(APIModel):
    id: str
    code: str
    name: str
    color: str
    self_study_hours: float
    chapters: list[ChapterOut]
    undated_assessments: list[dict[str, object]]
    pace_factor: float
    pace_low: float
    pace_high: float
    pace_samples: int
    remaining_minutes: float
    progress: float


class ChapterUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    weight: float | None = Field(default=None, ge=0.25, le=4.0)


# ------------------------------------------------------------------ events


class EventIn(BaseModel):
    course_id: str | None = None
    kind: EventKind
    title: str = Field(min_length=1, max_length=160)
    due_date: dt.date
    covers_through_order: int | None = Field(default=None, ge=1, le=60)
    weight_percent: float | None = Field(default=None, gt=0, le=100)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        return clean_text(v, 160) or "Untitled"


class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    due_date: dt.date | None = None
    covers_through_order: int | None = Field(default=None, ge=1, le=60)
    weight_percent: float | None = Field(default=None, gt=0, le=100)
    done: bool | None = None


class EventOut(APIModel):
    id: str
    course_id: str | None
    kind: EventKind
    title: str
    due_date: dt.date
    covers_through_order: int | None
    weight_percent: float | None
    done: bool
    is_milestone: bool
    urgency: str
    days_left: int


# ------------------------------------------------------------------ plan


class PlanItemOut(BaseModel):
    chapter_id: str
    chapter_title: str
    chapter_order: int
    chapter_progress: float
    course_id: str
    course_code: str
    course_color: str
    minutes: int
    finishes_chapter: bool
    kind: Literal["required", "ahead"]
    reason: str
    target_event_id: str | None
    delay_count: int
    done_today: bool = False


class TargetOut(BaseModel):
    event_id: str | None
    title: str
    due: dt.date
    target: dt.date


class CoursePaceOut(BaseModel):
    course_id: str
    course_code: str
    remaining_minutes: float
    share: float
    minutes_per_day: float
    status: str
    binding: TargetOut | None


class OverloadOut(BaseModel):
    needed_per_day: float
    available_per_day: float
    course_code: str | None
    target: TargetOut | None


class SessionOut(APIModel):
    id: str
    chapter_id: str
    course_id: str
    started_at: dt.datetime
    ended_at: dt.datetime | None
    planned_minutes: int
    actual_minutes: float | None
    outcome: str | None
    pace_ratio: float | None


class TodayOut(BaseModel):
    day: dt.date
    capacity: int
    available: int
    studied_minutes: int
    load: float
    items: list[PlanItemOut]
    paces: list[CoursePaceOut]
    overload: OverloadOut | None
    reminders: list[EventOut]
    upcoming: list[EventOut]
    active_session: SessionOut | None
    completed_today: list[SessionOut]
    semester_progress: float
    week_of_semester: int
    weeks_in_semester: int


class ForecastDayOut(BaseModel):
    day: dt.date
    capacity: int
    required: int
    ahead: int
    load: float
    by_course: dict[str, int]


# ------------------------------------------------------------------ sessions


class StartSessionIn(BaseModel):
    chapter_id: str
    planned_minutes: int = Field(default=30, ge=1, le=16 * 60)


class FinishSessionIn(BaseModel):
    outcome: Literal["finish_chapter", "finish_part", "stop"]
    actual_minutes: float | None = Field(default=None, ge=0, le=16 * 60)
    """Optional correction (e.g. a timer left running). Can only lower the elapsed time."""


class PostponeIn(BaseModel):
    days: int = Field(default=1, ge=1, le=14)


# ------------------------------------------------------------------ insights


class StudiedDayOut(BaseModel):
    """Minutes actually studied per course on one past day (finished sessions only)."""

    day: dt.date
    by_course: dict[str, float]


class DailyMinutes(BaseModel):
    day: dt.date
    minutes: float
    planned: int


class CourseInsight(BaseModel):
    course_id: str
    code: str
    color: str
    minutes: float
    chapters_done: int
    chapters_total: int
    pace_factor: float
    pace_low: float
    pace_high: float
    pace_samples: int


class InsightsOut(BaseModel):
    total_minutes: float
    minutes_this_week: float
    sessions: int
    chapters_done: int
    chapters_total: int
    completion_rate: float
    average_per_study_day: float
    streak_days: int
    adherence: float | None
    daily: list[DailyMinutes]
    courses: list[CourseInsight]
    history: list[SessionOut]


# ------------------------------------------------------------------ import


class DraftChapter(BaseModel):
    title: str
    weight: float = 1.0


class DraftAssessment(BaseModel):
    kind: EventKind
    title: str
    weight_percent: float | None = None
    due_date: dt.date | None = None
    covers_through_chapter: int | None = None


class CatalogMatch(BaseModel):
    entry_id: str
    confirmations: int


class DraftCourse(BaseModel):
    code: str
    name: str
    self_study_hours: float | None = None
    chapters: list[DraftChapter] = Field(default_factory=list)
    assessments: list[DraftAssessment] = Field(default_factory=list)
    already_added: bool = False
    catalog: CatalogMatch | None = None


class UsageOut(BaseModel):
    provider: str
    model: str
    paid_by: Literal["operator", "user", "none"]
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: int


class ImportDraftOut(BaseModel):
    document_type: str
    contains_personal_data: bool
    courses: list[DraftCourse]
    warnings: list[str]
    usage: UsageOut


class ImportCommitIn(BaseModel):
    courses: list[CourseIn] = Field(min_length=1, max_length=12)
    document_type: str = "syllabus"
    contains_personal_data: bool = True
    share_to_catalog: bool = False


class ImportCommitOut(BaseModel):
    created: list[str]
    updated: list[str]
    events_created: int
    shared: int


class CatalogEntryOut(APIModel):
    id: str
    code: str
    name: str
    self_study_hours: float | None
    chapters: list[dict[str, object]]
    assessments: list[dict[str, object]]
    confirmations: int
    source: str


class AIStatusOut(BaseModel):
    operator_provider: str
    operator_model: str
    own_key: bool
    own_provider: str | None
    own_key_hint: str | None
    own_model: str | None
    imports_this_month: int
    monthly_quota: int
    spent_usd_this_month: float


class AIKeyIn(BaseModel):
    """A student's own key. Only the official endpoints are allowed: a user-chosen base URL would let
    anyone make the server call internal addresses (SSRF). Local models are configured by the operator."""

    model_config = ConfigDict(extra="forbid")

    provider: Literal["gemini", "openai"]
    api_key: str = Field(min_length=10, max_length=400, pattern=r"^[A-Za-z0-9._\-]+$")
    model: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z0-9._:/\-]+$")


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)
