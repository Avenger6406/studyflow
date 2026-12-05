"""What the AI import must return, and the clean-up applied before anything is shown or saved.

The model output is treated as untrusted input: it is parsed leniently,
normalised, bounded and checked, and every problem becomes a warning the
student sees on the review screen. Nothing is saved without that review.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from typing import Any

from pydantic import BaseModel, Field, field_validator

from studyflow.domain.types import EventKind

MAX_COURSES = 12
MAX_CHAPTERS = 40
MAX_ASSESSMENTS = 30
MAX_TITLE = 200

_CODE = re.compile(r"^([A-Za-z]{2,4})\s*-?\s*(\d{3})([A-Za-z]?)$")
_CONTROL = re.compile(r"[\u0000-\u001f\u007f-\u009f​-‏ -‮⁦-⁩]")

KIND_ALIASES: dict[str, EventKind] = {
    "pt": EventKind.PROGRESS_TEST,
    "progress test": EventKind.PROGRESS_TEST,
    "progress_test": EventKind.PROGRESS_TEST,
    "midterm": EventKind.PROGRESS_TEST,
    "mid-term": EventKind.PROGRESS_TEST,
    "pe": EventKind.PRACTICAL_EXAM,
    "practical exam": EventKind.PRACTICAL_EXAM,
    "practical_exam": EventKind.PRACTICAL_EXAM,
    "fe": EventKind.FINAL_EXAM,
    "final exam": EventKind.FINAL_EXAM,
    "final_exam": EventKind.FINAL_EXAM,
    "final": EventKind.FINAL_EXAM,
    "quiz": EventKind.QUIZ,
    "lab": EventKind.ASSIGNMENT,
    "assignment": EventKind.ASSIGNMENT,
    "project": EventKind.PROJECT,
    "group project": EventKind.PROJECT,
    "presentation": EventKind.PRESENTATION,
    "report": EventKind.REPORT,
    "video": EventKind.VIDEO,
}


def clean_text(value: Any, limit: int = MAX_TITLE) -> str:
    text = unicodedata.normalize("NFC", str(value or ""))
    text = _CONTROL.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def normalize_code(value: str) -> str | None:
    match = _CODE.match(clean_text(value, 16).replace(" ", ""))
    if not match:
        return None
    prefix, digits, suffix = match.groups()
    return f"{prefix.upper()}{digits}{suffix.lower()}"


def normalize_kind(value: str) -> EventKind:
    key = clean_text(value, 40).lower().replace("-", " ").strip()
    if key in KIND_ALIASES:
        return KIND_ALIASES[key]
    try:
        return EventKind(key.replace(" ", "_"))
    except ValueError:
        for alias, kind in KIND_ALIASES.items():
            if alias in key and len(alias) > 2:
                return kind
        return EventKind.OTHER


class ExtractedChapter(BaseModel):
    title: str
    sessions: list[int] = Field(default_factory=list)
    weight: float = 1.0

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v: Any) -> str:
        return clean_text(v)

    @field_validator("weight", mode="before")
    @classmethod
    def _weight(cls, v: Any) -> float:
        try:
            return min(4.0, max(0.25, float(v)))
        except (TypeError, ValueError):
            return 1.0

    @field_validator("sessions", mode="before")
    @classmethod
    def _sessions(cls, v: Any) -> list[int]:
        if not isinstance(v, list):
            return []
        out = []
        for item in v[:80]:
            try:
                n = int(item)
            except (TypeError, ValueError):
                continue
            if 0 < n < 200:
                out.append(n)
        return out


class ExtractedAssessment(BaseModel):
    kind: EventKind = EventKind.OTHER
    title: str
    weight_percent: float | None = None
    date: dt.date | None = None
    covers_through_chapter: int | None = None

    @field_validator("kind", mode="before")
    @classmethod
    def _kind(cls, v: Any) -> EventKind:
        return normalize_kind(str(v or ""))

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v: Any) -> str:
        return clean_text(v, 120)

    @field_validator("weight_percent", mode="before")
    @classmethod
    def _weight(cls, v: Any) -> float | None:
        if v in (None, ""):
            return None
        try:
            value = float(str(v).rstrip("%"))
        except ValueError:
            return None
        return value if 0 < value <= 100 else None

    @field_validator("date", mode="before")
    @classmethod
    def _date(cls, v: Any) -> Any:
        if v in (None, "", "null"):
            return None
        try:
            return dt.date.fromisoformat(str(v)[:10])
        except ValueError:
            return None

    @field_validator("covers_through_chapter", mode="before")
    @classmethod
    def _covers(cls, v: Any) -> int | None:
        try:
            n = int(v)
        except (TypeError, ValueError):
            return None
        return n if 0 < n <= MAX_CHAPTERS else None


class ExtractedCourse(BaseModel):
    code: str
    name: str = ""
    self_study_hours: float | None = None
    chapters: list[ExtractedChapter] = Field(default_factory=list)
    assessments: list[ExtractedAssessment] = Field(default_factory=list)

    @field_validator("name", mode="before")
    @classmethod
    def _name(cls, v: Any) -> str:
        return clean_text(v, 160)

    @field_validator("code", mode="before")
    @classmethod
    def _code(cls, v: Any) -> str:
        return clean_text(v, 16)

    @field_validator("self_study_hours", mode="before")
    @classmethod
    def _hours(cls, v: Any) -> float | None:
        try:
            value = float(v)
        except (TypeError, ValueError):
            return None
        return value if 0 < value <= 400 else None


class Extraction(BaseModel):
    document_type: str = "other"
    contains_personal_data: bool = False
    courses: list[ExtractedCourse] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @field_validator("document_type", mode="before")
    @classmethod
    def _doc_type(cls, v: Any) -> str:
        value = clean_text(v, 30).lower()
        return value if value in {"syllabus", "exam_schedule", "timetable", "other"} else "other"

    @field_validator("warnings", mode="before")
    @classmethod
    def _warnings(cls, v: Any) -> list[str]:
        return [clean_text(w, 300) for w in v[:20]] if isinstance(v, list) else []


def response_schema() -> dict[str, Any]:
    """JSON Schema sent to the model. Kept to the subset every provider supports (no $ref, no nulls):
    optional fields are simply omitted when unknown."""
    kinds = [k.value for k in EventKind]
    return {
        "type": "object",
        "properties": {
            "document_type": {
                "type": "string",
                "enum": ["syllabus", "exam_schedule", "timetable", "other"],
                "description": "What the input is.",
            },
            "contains_personal_data": {
                "type": "boolean",
                "description": "True if a person's name, student ID, email or photo appears.",
            },
            "courses": {
                "type": "array",
                "maxItems": MAX_COURSES,
                "items": {
                    "type": "object",
                    "properties": {
                        "code": {"type": "string", "description": "Course code, e.g. PRP201c."},
                        "name": {"type": "string"},
                        "self_study_hours": {"type": "number", "description": "Only if stated."},
                        "chapters": {
                            "type": "array",
                            "maxItems": MAX_CHAPTERS,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "sessions": {"type": "array", "items": {"type": "integer"}},
                                    "weight": {
                                        "type": "number",
                                        "description": "Relative effort: 0.5 light, 1 normal, 2 heavy.",
                                    },
                                },
                                "required": ["title"],
                            },
                        },
                        "assessments": {
                            "type": "array",
                            "maxItems": MAX_ASSESSMENTS,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "kind": {"type": "string", "enum": kinds},
                                    "title": {"type": "string"},
                                    "weight_percent": {"type": "number"},
                                    "date": {"type": "string", "description": "YYYY-MM-DD, only if shown."},
                                    "covers_through_chapter": {
                                        "type": "integer",
                                        "description": "Last chapter (1-based) covered, only if stated.",
                                    },
                                },
                                "required": ["kind", "title"],
                            },
                        },
                    },
                    "required": ["code", "name", "chapters", "assessments"],
                },
            },
            "warnings": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["document_type", "contains_personal_data", "courses", "warnings"],
    }
