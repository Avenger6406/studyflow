"""Offline, no-AI baseline for pasted syllabus text.

Handles text copied from an FLM-style syllabus page (labelled fields, a
session table and an assessment table). It costs nothing and needs no key, so
it is the fallback when no model is configured, and the baseline the AI import
is measured against in ``eval/import``.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Sequence
from typing import Any

from studyflow.ai.images import CleanImage
from studyflow.ai.providers import ProviderError, ProviderResult
from studyflow.ai.schema import clean_text, normalize_code, normalize_kind
from studyflow.domain.types import EventKind

_CODE = re.compile(r"\b([A-Z]{2,4}\d{3}[a-z]?)\b")
_NAME = re.compile(r"(?im)^\s*(?:\d+\s+)?(?:course|subject)\s*name\s*[:\t ]\s*(.+)$")
_CODE_LABEL = re.compile(
    r"(?im)^\s*(?:\d+\s+)?(?:course|subject)\s*code\s*[:\t ]\s*([A-Za-z]{2,4}\d{3}[a-z]?)"
)
_SELF_STUDY = [
    re.compile(r"(?i)(\d+(?:[.,]\d+)?)\s*h(?:ours?|rs?)?\s*(?:of\s+)?self[\s-]*stud"),
    re.compile(r"(?i)self[\s-]*stud(?:y|ying)\s*(?:hours?|time)?\s*[:=\t ]\s*(\d+(?:[.,]\d+)?)"),
]
_SESSION = re.compile(r"^\s*(\d{1,2})\s*[\t|]\s*(.+)$")
_UNIT = re.compile(r"(?i)\b(?:chapter|unit|module|lesson|chương|bài)\s*(\d{1,2})\b[:.\-\s]*")
# A session that covers part of a chapter: the chapter title is what comes before the suffix.
_PART_SUFFIX = re.compile(
    r"(?i)\s*(?:[-–(,]\s*)?(?:part|phần)\s*\d+\)?\s*$"  # "(part 1)", "- Part 2", ", part 3"
    r"|\s*\((?:cont\.?|continued|tiếp)\)\s*$"  # "(cont.)", "(tiếp)"
)
_SKIP_TOPIC = re.compile(r"(?i)\b(review|revision|exam|progress test|final|orientation|ôn tập|kiểm tra)\b")
_PERCENT = re.compile(r"(\d{1,3}(?:[.,]\d+)?)\s*%")
_ASSESSMENT_WORDS = re.compile(
    r"(?i)\b(progress test|practical exam|final exam|quiz|assignment|lab|project|presentation|report|"
    r"midterm|mid-term|participation|attendance|activity)\b"
)


def _sessions(lines: Sequence[str]) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    in_schedule = False
    for line in lines:
        lower = line.lower()
        if re.search(r"\bsession\b", lower) and ("topic" in lower or "content" in lower or "\t" in line):
            in_schedule = True
            continue
        if in_schedule and re.match(r"(?i)^\s*(assessment|evaluation|đánh giá)", line):
            in_schedule = False
        if not in_schedule:
            continue
        match = _SESSION.match(line)
        if match:
            number = int(match.group(1))
            topic = re.split(r"\t|\s\|\s", match.group(2))[0]
            topic = clean_text(topic, 160)
            if topic and (not found or number > found[-1][0]):
                found.append((number, topic))
    return found


def _group_chapters(sessions: Sequence[tuple[int, str]]) -> list[dict[str, Any]]:
    teaching = [(n, t) for n, t in sessions if not _SKIP_TOPIC.search(t)]
    if not teaching:
        return []
    groups: list[tuple[str, list[int]]] = []
    if any(_UNIT.search(t) for _, t in teaching):
        current_key: str | None = None
        for number, topic in teaching:
            unit = _UNIT.search(topic)
            key = unit.group(1) if unit else current_key
            if key != current_key or not groups:
                title = _PART_SUFFIX.sub("", _UNIT.sub("", topic)).strip(" :-") or topic
                groups.append((title, [number]))
                current_key = key
            else:
                groups[-1][1].append(number)
    else:
        size = 3 if len(teaching) > 12 else 2 if len(teaching) > 6 else 1
        for i in range(0, len(teaching), size):
            chunk = teaching[i : i + size]
            title = _PART_SUFFIX.sub("", chunk[0][1]).strip(" :-") or chunk[0][1]
            groups.append((title, [n for n, _ in chunk]))
    average = sum(len(s) for _, s in groups) / len(groups)
    return [
        {
            "title": clean_text(title, 120),
            "sessions": nums,
            "weight": round(min(2.0, max(0.5, len(nums) / average)), 2),
        }
        for title, nums in groups
    ]


def _assessments(lines: Sequence[str]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in lines:
        words = _ASSESSMENT_WORDS.search(line)
        percent = _PERCENT.search(line)
        if not words or not percent:
            continue
        title = clean_text(re.split(r"\t|\s{2,}|\|", line.strip())[0], 80) or words.group(1).title()
        if title.lower() in seen:
            continue
        seen.add(title.lower())
        kind = normalize_kind(words.group(1))
        if kind is EventKind.OTHER and words.group(1).lower() in {"participation", "attendance", "activity"}:
            continue
        found.append(
            {"kind": kind.value, "title": title, "weight_percent": float(percent.group(1).replace(",", "."))}
        )
    return found


def extract_from_text(text: str) -> dict[str, Any]:
    lines = text.splitlines()
    code_match = _CODE_LABEL.search(text) or _CODE.search(text)
    code = normalize_code(code_match.group(1)) if code_match else None
    warnings: list[str] = []
    if not code:
        return {
            "document_type": "other",
            "contains_personal_data": False,
            "courses": [],
            "warnings": ["No course code found in the text."],
        }
    name_match = _NAME.search(text)
    hours: float | None = None
    for pattern in _SELF_STUDY:
        m = pattern.search(text)
        if m:
            hours = float(m.group(1).replace(",", "."))
            break
    if hours is None:
        warnings.append("Self-study hours not found.")
    chapters = _group_chapters(_sessions(lines))
    if not chapters:
        warnings.append("No session schedule found.")
    return {
        "document_type": "syllabus",
        "contains_personal_data": bool(re.search(r"\b[A-Z]{2}\d{6}\b|@", text)),
        "courses": [
            {
                "code": code,
                "name": clean_text(name_match.group(1), 160) if name_match else "",
                **({"self_study_hours": hours} if hours is not None else {}),
                "chapters": chapters,
                "assessments": _assessments(lines),
            }
        ],
        "warnings": warnings,
    }


class RuleBasedProvider:
    name = "rules"
    model = "rules-v1"

    def complete(
        self,
        *,
        system: str,
        prompt: str,
        images: Sequence[CleanImage],
        text: str | None,
        schema: dict[str, Any],
    ) -> ProviderResult:
        del system, prompt, schema
        if images:
            raise ProviderError(
                "Screenshots need an AI model. Paste the syllabus text instead, or add a Gemini key "
                "(free tier works) in Settings.",
                status=422,
            )
        started = time.perf_counter()
        result = extract_from_text(text or "")
        return ProviderResult(
            json.dumps(result, ensure_ascii=False),
            self.model,
            0,
            0,
            int((time.perf_counter() - started) * 1000),
        )
