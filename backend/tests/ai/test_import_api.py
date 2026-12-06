from __future__ import annotations

import json

import httpx
import respx
from fastapi.testclient import TestClient

from studyflow.ai.images import clean_image
from studyflow.ai.prompts import PROMPT_VERSION
from studyflow.ai.providers import ProviderResult, record
from studyflow.ai.rule_based import extract_from_text
from studyflow.services.context import AppContext
from tests.ai.test_providers import GEMINI_URL, SAMPLE, gemini_answer, png
from tests.conftest import SEMESTER, register

FLM_TEXT = """SYLLABUS
1\tCourse Name\tPython Programming
2\tCourse Code\tPRP201c
3\tNo of credits\t3
5\tTime Allocation\tStudy hours (150h) = 45h contact + 1h final exam + 104h self-study
Session\tTopic\tLearning-Teaching Type\tLO
1\tChapter 1: Introduction to Python\tOffline\tLO1
2\tChapter 1: Variables and types\tOffline\tLO1
3\tChapter 2: Control flow\tOffline\tLO2
4\tChapter 2: Loops\tOffline\tLO2
5\tChapter 3: Functions\tOffline\tLO3
6\tProgress test 1\tOffline\t
7\tChapter 4: Lists and tuples\tOffline\tLO4
8\tChapter 4: Dictionaries\tOffline\tLO4
9\tReview\tOffline\t
Assessment
Progress Test 1\t10%
Progress Test 2\t10%
Assignment\t10%
Practical Exam\t30%
Final Exam\t40%
"""


def setup_semester(client: TestClient) -> None:
    register(client)
    assert client.put("/api/v1/semester", json=SEMESTER).status_code == 200


def test_rule_based_parser_reads_an_flm_style_paste() -> None:
    result = extract_from_text(FLM_TEXT)
    course = result["courses"][0]
    assert course["code"] == "PRP201c" and course["name"] == "Python Programming"
    assert course["self_study_hours"] == 104
    assert [c["title"] for c in course["chapters"]] == [
        "Introduction to Python",
        "Control flow",
        "Functions",
        "Lists and tuples",
    ]
    assert course["chapters"][0]["sessions"] == [1, 2]
    weights = sorted(a["weight_percent"] for a in course["assessments"])
    assert weights == [10, 10, 10, 30, 40]


def test_session_parts_merge_into_one_chapter_title() -> None:
    text = FLM_TEXT.replace("Chapter 1: Introduction to Python", "Chapter 1: Introduction to Python (part 1)")
    text = text.replace("Chapter 2: Control flow", "Chapter 2: Control flow - Part 1")
    titles = [c["title"] for c in extract_from_text(text)["courses"][0]["chapters"]]
    assert titles[:2] == ["Introduction to Python", "Control flow"]


def test_paste_import_works_without_any_ai_and_costs_nothing(client: TestClient) -> None:
    setup_semester(client)
    r = client.post("/api/v1/import/extract", data={"text": FLM_TEXT})
    assert r.status_code == 200, r.text
    draft = r.json()
    assert draft["usage"]["provider"] == "rules" and draft["usage"]["cost_usd"] == 0
    course = draft["courses"][0]
    assert course["code"] == "PRP201c" and len(course["chapters"]) == 4

    commit = {
        "courses": [
            {
                **{k: course[k] for k in ("code", "name", "self_study_hours", "chapters")},
                "assessments": course["assessments"],
            }
        ],
        "document_type": "syllabus",
        "contains_personal_data": False,
        "share_to_catalog": True,
    }
    done = client.post("/api/v1/import/commit", json=commit)
    assert done.status_code == 200, done.text
    assert done.json()["created"] == ["PRP201c"] and done.json()["shared"] == 1
    catalog = client.get("/api/v1/catalog", params={"q": "PRP"}).json()
    assert any(e["source"] == "import" and len(e["chapters"]) == 4 for e in catalog)


def test_screenshots_in_demo_mode_need_a_recording(client: TestClient, ctx: AppContext) -> None:
    setup_semester(client)
    image = png()
    missing = client.post("/api/v1/import/extract", files={"images": ("s.png", image, "image/png")})
    assert missing.status_code == 422 and "Demo mode" in missing.json()["detail"]
    clean = clean_image(image, ctx.settings.max_upload_bytes)
    record(
        ctx.recordings_dir,
        PROMPT_VERSION,
        [clean],
        None,
        ProviderResult(json.dumps(SAMPLE), "gemini-x", 1, 1, 1),
    )
    found = client.post("/api/v1/import/extract", files={"images": ("s.png", image, "image/png")})
    assert found.status_code == 200 and found.json()["usage"]["paid_by"] == "none"


def test_uploads_are_validated(client: TestClient) -> None:
    setup_semester(client)
    fake = client.post("/api/v1/import/extract", files={"images": ("cv.png", b"%PDF-1.4", "image/png")})
    assert fake.status_code == 422
    empty = client.post("/api/v1/import/extract", data={"text": "   "})
    assert empty.status_code == 422
    many = client.post(
        "/api/v1/import/extract", files=[("images", (f"{i}.png", png(), "image/png")) for i in range(5)]
    )
    assert many.status_code == 422 and "Up to 4" in many.json()["detail"]


@respx.mock
def test_operator_key_is_metered_and_capped(client: TestClient, ctx: AppContext) -> None:
    from pydantic import SecretStr

    ctx.settings.ai_provider = "gemini"
    ctx.settings.gemini_api_key = SecretStr("operator-key-1234567890")
    ctx.settings.import_monthly_quota = 2
    setup_semester(client)
    respx.post(GEMINI_URL).mock(return_value=httpx.Response(200, json=gemini_answer(SAMPLE)))
    for _ in range(2):
        r = client.post("/api/v1/import/extract", files={"images": ("s.png", png(), "image/png")})
        assert r.status_code == 200
        usage = r.json()["usage"]
        assert usage["paid_by"] == "operator" and usage["cost_usd"] > 0
    capped = client.post("/api/v1/import/extract", files={"images": ("s.png", png(), "image/png")})
    assert capped.status_code == 402 and "own Gemini key" in capped.json()["detail"]
    status = client.get("/api/v1/settings/ai").json()
    assert status["imports_this_month"] == 2 and status["spent_usd_this_month"] > 0


@respx.mock
def test_own_key_is_encrypted_never_returned_and_used_first(client: TestClient, ctx: AppContext) -> None:
    from sqlalchemy import select

    from studyflow import models as m

    setup_semester(client)
    secret = "AIzaSyD-THIS-IS-MY-OWN-KEY-9876"
    r = client.put("/api/v1/settings/ai", json={"provider": "gemini", "api_key": secret})
    assert r.status_code == 200
    assert secret not in r.text and r.json()["own_key_hint"] == "9876"
    with ctx.db.sessionmaker() as db:
        stored = db.scalar(select(m.User)).ai_key_encrypted
    assert stored and secret not in stored and ctx.keybox.open(stored) == secret

    route = respx.post(GEMINI_URL).mock(return_value=httpx.Response(200, json=gemini_answer(SAMPLE)))
    out = client.post("/api/v1/import/extract", files={"images": ("s.png", png(), "image/png")}).json()
    assert route.calls.last.request.headers["x-goog-api-key"] == secret
    assert out["usage"]["paid_by"] == "user"
    assert client.delete("/api/v1/settings/ai").json()["own_key"] is False


def test_a_user_supplied_base_url_is_not_accepted(client: TestClient) -> None:
    setup_semester(client)
    r = client.put(
        "/api/v1/settings/ai",
        json={
            "provider": "openai",
            "api_key": "sk-abcdefghijkl",
            "base_url": "http://169.254.169.254/latest",
        },
    )
    assert r.status_code == 422  # SSRF guard: only official endpoints, unknown fields are refused


def test_add_from_catalog_needs_no_ai(client: TestClient) -> None:
    setup_semester(client)
    entry = next(
        e for e in client.get("/api/v1/catalog", params={"q": "SWT"}).json() if e["code"] == "SWT301"
    )
    courses = client.post(f"/api/v1/courses/from-catalog/{entry['id']}").json()
    assert courses[0]["code"] == "SWT301" and len(courses[0]["chapters"]) == len(entry["chapters"])
    assert client.post(f"/api/v1/courses/from-catalog/{entry['id']}").status_code == 409


def test_exam_schedule_import_adds_dates_to_existing_courses(client: TestClient) -> None:
    setup_semester(client)
    entry = next(
        e for e in client.get("/api/v1/catalog", params={"q": "PRP"}).json() if e["code"] == "PRP201c"
    )
    client.post(f"/api/v1/courses/from-catalog/{entry['id']}")
    before = client.get("/api/v1/courses").json()[0]["undated_assessments"]
    assert any(a["kind"] == "final_exam" for a in before)
    commit = {
        "document_type": "exam_schedule",
        "contains_personal_data": True,
        "share_to_catalog": True,
        "courses": [
            {
                "code": "PRP201c",
                "name": "PRP201c",
                "chapters": [{"title": "x"}],
                "assessments": [{"kind": "final_exam", "title": "Final Exam", "due_date": "2026-12-10"}],
            }
        ],
    }
    r = client.post("/api/v1/import/commit", json=commit).json()
    assert (
        r["updated"] == ["PRP201c"] and r["events_created"] == 1 and r["shared"] == 0
    )  # personal: never shared
    after = client.get("/api/v1/courses").json()[0]["undated_assessments"]
    assert not any(a["kind"] == "final_exam" for a in after)
