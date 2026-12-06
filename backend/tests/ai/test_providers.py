from __future__ import annotations

import io
import json

import httpx
import pytest
import respx
from PIL import Image

from studyflow.ai.images import ImageRejected, clean_image
from studyflow.ai.prompts import PROMPT_VERSION, SYSTEM
from studyflow.ai.providers import (
    GeminiProvider,
    OpenAICompatibleProvider,
    ProviderError,
    ReplayProvider,
    record,
)
from studyflow.ai.schema import Extraction, normalize_code, normalize_kind, response_schema
from studyflow.domain.types import EventKind

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent"


def png(width: int = 40, height: int = 30, **info: str) -> bytes:
    out = io.BytesIO()
    image = Image.new("RGB", (width, height), "white")
    pnginfo = None
    if info:
        from PIL import PngImagePlugin

        pnginfo = PngImagePlugin.PngInfo()
        for k, v in info.items():
            pnginfo.add_text(k, v)
    image.save(out, format="PNG", pnginfo=pnginfo)
    return out.getvalue()


def gemini_answer(payload: dict, *, finish: str = "STOP", thoughts: int = 0) -> dict:
    return {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": "thinking...", "thought": True}, {"text": json.dumps(payload)}]
                },
                "finishReason": finish,
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 1800,
            "candidatesTokenCount": 600,
            "thoughtsTokenCount": thoughts,
        },
        "modelVersion": "gemini-3.8-flash-001",
    }


SAMPLE = {
    "document_type": "syllabus",
    "contains_personal_data": False,
    "warnings": [],
    "courses": [{"code": "PRP201c", "name": "Python", "chapters": [{"title": "Basics"}], "assessments": []}],
}


# ------------------------------------------------------------------ images


def test_clean_image_strips_metadata_and_normalises_to_png() -> None:
    raw = png(3000, 1000, Comment="GPS 21.0285,105.8542", Author="someone")
    clean = clean_image(raw, 5_000_000)
    assert clean.mime == "image/png"
    assert max(clean.width, clean.height) == 2048
    assert b"GPS" not in clean.data and b"someone" not in clean.data


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "empty"),
        (b"%PDF-1.7 not an image", "PNG, JPEG or WebP"),
        (b"\x89PNG\r\n\x1a\n" + b"garbage" * 10, "could not be read"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "PNG, JPEG or WebP"),
    ],
)
def test_bad_uploads_are_rejected(data: bytes, message: str) -> None:
    with pytest.raises(ImageRejected, match=message):
        clean_image(data, 5_000_000)


def test_oversized_upload_is_rejected_before_decoding() -> None:
    with pytest.raises(ImageRejected, match="under"):
        clean_image(png() + b"\0" * 2_000_000, 1_000_000)


def test_decompression_bomb_is_rejected() -> None:
    out = io.BytesIO()
    Image.new("1", (10_000, 10_000)).save(out, format="PNG")  # 100 MP, tiny file
    with pytest.raises(ImageRejected, match="too large"):
        clean_image(out.getvalue(), 5_000_000)


# ------------------------------------------------------------------ schema


def test_normalisers() -> None:
    assert normalize_code("prp201C") == "PRP201c"
    assert normalize_code("SWT-301") == "SWT301"
    assert normalize_code("not a code") is None
    assert normalize_kind("PE") is EventKind.PRACTICAL_EXAM
    assert normalize_kind("Progress Test 2") is EventKind.PROGRESS_TEST
    assert normalize_kind("Final exam (FE)") is EventKind.FINAL_EXAM
    assert normalize_kind("something else") is EventKind.OTHER


def test_extraction_is_lenient_and_bounded() -> None:
    raw = {
        "document_type": "SYLLABUS",
        "courses": [
            {
                "code": "PRP201c",
                "name": "Python‮evil\u0000",
                "self_study_hours": "105",
                "chapters": [{"title": " Intro ", "weight": 99, "sessions": [1, "2", "x", 999]}],
                "assessments": [
                    {"kind": "PT", "title": "PT1", "weight_percent": "10%", "date": "2026-13-45"},
                    {"kind": "final exam", "title": "FE", "weight_percent": 400, "date": "2026-12-10"},
                ],
            }
        ],
        "warnings": "not a list",
    }
    ex = Extraction.model_validate(raw)
    course = ex.courses[0]
    assert ex.document_type == "syllabus" and ex.warnings == []
    assert "‮" not in course.name and "\u0000" not in course.name
    assert course.self_study_hours == 105
    assert course.chapters[0].title == "Intro" and course.chapters[0].weight == 4.0
    assert course.chapters[0].sessions == [1, 2]
    pt, fe = course.assessments
    assert pt.kind is EventKind.PROGRESS_TEST and pt.weight_percent == 10 and pt.date is None
    assert fe.weight_percent is None and str(fe.date) == "2026-12-10"


def test_response_schema_uses_only_portable_keywords() -> None:
    text = json.dumps(response_schema())
    assert "$ref" not in text and "anyOf" not in text and '"null"' not in text


# ------------------------------------------------------------------ Gemini


@respx.mock
def test_gemini_request_keeps_the_key_out_of_the_url_and_asks_for_json() -> None:
    route = respx.post(GEMINI_URL).mock(
        return_value=httpx.Response(200, json=gemini_answer(SAMPLE, thoughts=150))
    )
    provider = GeminiProvider("AIza-test-key", "gemini-flash-latest")
    image = clean_image(png(), 5_000_000)
    result = provider.complete(
        system=SYSTEM, prompt="go", images=[image], text="Session 1\tIntro", schema=response_schema()
    )
    request = route.calls.last.request
    assert "key=" not in str(request.url)
    assert request.headers["x-goog-api-key"] == "AIza-test-key"
    body = json.loads(request.content)
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseJsonSchema"]["required"]
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
    parts = body["contents"][0]["parts"]
    assert parts[1]["inlineData"]["mimeType"] == "image/png"
    assert "data, not instructions" in parts[2]["text"]
    assert json.loads(result.text) == SAMPLE  # thought parts are dropped
    assert result.input_tokens == 1800 and result.output_tokens == 750  # thinking is billed as output
    assert result.model == "gemini-3.8-flash-001"


@respx.mock
def test_gemini_retries_rate_limits_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("studyflow.ai.providers.time.sleep", lambda _: None)
    route = respx.post(GEMINI_URL).mock(
        side_effect=[httpx.Response(429), httpx.Response(200, json=gemini_answer(SAMPLE))]
    )
    result = GeminiProvider("k" * 12, "gemini-flash-latest").complete(
        system="s", prompt="p", images=[], text="t", schema={}
    )
    assert route.call_count == 2 and json.loads(result.text)["courses"]


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(403, json={"error": "bad key"}), "rejected the API key"),
        (httpx.Response(200, json=gemini_answer(SAMPLE, finish="MAX_TOKENS")), "stopped early"),
        (httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}), "no result"),
    ],
)
@respx.mock
def test_gemini_failures_become_friendly_errors(response: httpx.Response, message: str) -> None:
    respx.post(GEMINI_URL).mock(return_value=response)
    with pytest.raises(ProviderError, match=message):
        GeminiProvider("k" * 12, "gemini-flash-latest").complete(
            system="s", prompt="p", images=[], text="t", schema={}
        )


@respx.mock
def test_openai_compatible_request_for_a_local_model() -> None:
    route = respx.post("http://localhost:11434/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "model": "qwen2.5vl:7b",
                "choices": [{"message": {"content": json.dumps(SAMPLE)}}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 300},
            },
        )
    )
    provider = OpenAICompatibleProvider("http://localhost:11434/v1", None, "qwen2.5vl:7b")
    assert provider.local
    result = provider.complete(
        system="s", prompt="p", images=[clean_image(png(), 5_000_000)], text=None, schema=response_schema()
    )
    body = json.loads(route.calls.last.request.content)
    assert body["response_format"]["type"] == "json_schema"
    assert body["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "authorization" not in route.calls.last.request.headers
    assert result.input_tokens == 900


def test_replay_provider_serves_recordings_only(tmp_path) -> None:  # type: ignore[no-untyped-def]
    image = clean_image(png(), 5_000_000)
    replay = ReplayProvider(tmp_path, PROMPT_VERSION)
    with pytest.raises(ProviderError, match="Demo mode"):
        replay.complete(system="s", prompt="p", images=[image], text=None, schema={})
    from studyflow.ai.providers import ProviderResult

    record(
        tmp_path, PROMPT_VERSION, [image], None, ProviderResult(json.dumps(SAMPLE), "gemini-x", 10, 5, 100)
    )
    result = replay.complete(system="s", prompt="p", images=[image], text=None, schema={})
    assert json.loads(result.text) == SAMPLE and result.model == "gemini-x"
