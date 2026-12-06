from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import COURSE, Clock


def test_course_is_created_with_scaled_baselines_and_dated_events(student: TestClient) -> None:
    course = student.get("/api/v1/courses").json()[0]
    assert course["code"] == "PRP201c"  # normalised
    assert len(course["chapters"]) == 8
    total = sum(ch["baseline_minutes"] for ch in course["chapters"])
    assert 0 < total <= 105 * 60
    assert [a["title"] for a in course["undated_assessments"]] == ["Practical Exam"]
    events = student.get("/api/v1/events").json()
    kinds = {e["kind"]: e for e in events}
    assert kinds["progress_test"]["is_milestone"] and not kinds["assignment"]["is_milestone"]
    assert kinds["progress_test"]["days_left"] == 21


def test_today_plan_paces_toward_the_next_test(student: TestClient) -> None:
    today = student.get("/api/v1/today").json()
    assert today["day"] == "2026-10-06"
    assert today["capacity"] == 120
    required = [i for i in today["items"] if i["kind"] == "required"]
    assert required and required[0]["chapter_order"] == 1
    pace = today["paces"][0]
    # The final exam needs a steadier pace than the progress test, so it is the binding target.
    assert pace["binding"]["title"] == "Final Exam"
    assert pace["binding"]["title"] in required[0]["reason"]
    assert 0.5 < today["load"] < 1
    assert today["overload"] is None
    assert today["upcoming"][0]["title"] == "Progress Test 1"


def test_a_full_session_cycle_updates_progress_and_pace(student: TestClient, clock: Clock) -> None:
    item = student.get("/api/v1/today").json()["items"][0]
    started = student.post(
        "/api/v1/sessions", json={"chapter_id": item["chapter_id"], "planned_minutes": item["minutes"]}
    )
    assert started.status_code == 201
    second = student.post("/api/v1/sessions", json={"chapter_id": item["chapter_id"]})
    assert second.status_code == 409  # one running session at a time
    assert student.get("/api/v1/today").json()["active_session"]["id"] == started.json()["id"]

    clock.advance(minutes=50)
    done = student.post(f"/api/v1/sessions/{started.json()['id']}/finish", json={"outcome": "finish_chapter"})
    assert done.status_code == 200
    body = done.json()
    assert body["actual_minutes"] == 50 and body["pace_ratio"] is not None

    course = student.get("/api/v1/courses").json()[0]
    assert course["chapters"][0]["status"] == "completed"
    assert course["pace_samples"] == 1
    today = student.get("/api/v1/today").json()
    assert today["studied_minutes"] == 50
    assert len(today["completed_today"]) == 1
    # The pace strip draws real study behind the plan.
    studied = student.get("/api/v1/semester/studied").json()
    assert studied == [{"day": "2026-10-06", "by_course": {course["id"]: 50.0}}]


def test_a_forgotten_timer_can_be_corrected_but_never_inflated(student: TestClient, clock: Clock) -> None:
    chapter = student.get("/api/v1/courses").json()[0]["chapters"][0]
    sid = student.post("/api/v1/sessions", json={"chapter_id": chapter["id"], "planned_minutes": 30}).json()[
        "id"
    ]
    clock.advance(hours=9)
    fixed = student.post(
        f"/api/v1/sessions/{sid}/finish", json={"outcome": "finish_part", "actual_minutes": 35}
    )
    assert fixed.json()["actual_minutes"] == 35
    sid = student.post("/api/v1/sessions", json={"chapter_id": chapter["id"], "planned_minutes": 30}).json()[
        "id"
    ]
    clock.advance(minutes=20)
    capped = student.post(f"/api/v1/sessions/{sid}/finish", json={"outcome": "stop", "actual_minutes": 300})
    assert capped.json()["actual_minutes"] == 20


def test_stop_early_credits_progress_without_a_pace_sample(student: TestClient, clock: Clock) -> None:
    chapter = student.get("/api/v1/courses").json()[0]["chapters"][0]
    sid = student.post("/api/v1/sessions", json={"chapter_id": chapter["id"], "planned_minutes": 40}).json()[
        "id"
    ]
    clock.advance(minutes=15)
    r = student.post(f"/api/v1/sessions/{sid}/finish", json={"outcome": "stop"}).json()
    assert r["pace_ratio"] is None
    after = student.get("/api/v1/courses").json()[0]["chapters"][0]
    assert after["status"] == "pending"
    assert after["remaining_baseline"] < chapter["remaining_baseline"]


def test_postpone_moves_the_course_out_of_today(student: TestClient, clock: Clock) -> None:
    today = student.get("/api/v1/today").json()
    head = today["items"][0]["chapter_id"]
    after = student.post(f"/api/v1/chapters/{head}/postpone", json={"days": 1}).json()
    assert all(i["chapter_id"] != head for i in after["items"])
    clock.advance(days=1)
    tomorrow = student.get("/api/v1/today").json()
    assert tomorrow["items"][0]["chapter_id"] == head
    assert tomorrow["items"][0]["delay_count"] == 1


def test_untouched_required_items_count_as_delayed_next_day(student: TestClient, clock: Clock) -> None:
    head = student.get("/api/v1/today").json()["items"][0]["chapter_id"]
    clock.advance(days=1)
    student.get("/api/v1/today")
    chapter = next(ch for ch in student.get("/api/v1/courses").json()[0]["chapters"] if ch["id"] == head)
    assert chapter["delay_count"] == 1


def test_skip_and_restore_a_chapter(student: TestClient) -> None:
    chapter = student.get("/api/v1/courses").json()[0]["chapters"][-1]
    skipped = student.post(f"/api/v1/chapters/{chapter['id']}/skip").json()[0]["chapters"][-1]
    assert skipped["status"] == "skipped"
    assert student.post(f"/api/v1/chapters/{chapter['id']}/skip").status_code == 409
    restored = student.post(f"/api/v1/chapters/{chapter['id']}/restore").json()[0]["chapters"][-1]
    assert restored["status"] == "pending"


def test_overloaded_semester_is_reported(client: TestClient) -> None:
    from tests.conftest import SEMESTER, register

    register(client)
    client.put("/api/v1/semester", json={**SEMESTER, "weekday_minutes": [30] * 7})
    client.post("/api/v1/courses", json=COURSE)
    assert client.post("/api/v1/semester/onboarded").status_code == 200
    # After setup the scale is frozen: a heavy course with an exam in ten days does not fit.
    heavy = {
        **COURSE,
        "code": "SWT301",
        "assessments": [{"kind": "final_exam", "title": "Final Exam", "due_date": "2026-10-16"}],
    }
    client.post("/api/v1/courses", json=heavy)
    today = client.get("/api/v1/today").json()
    assert today["load"] > 1
    assert today["overload"]["needed_per_day"] > today["overload"]["available_per_day"]
    assert today["overload"]["course_code"] == "SWT301"


def test_reminders_and_custom_events(student: TestClient) -> None:
    course_id = student.get("/api/v1/courses").json()[0]["id"]
    r = student.post(
        "/api/v1/events",
        json={
            "kind": "presentation",
            "title": "Group talk",
            "due_date": "2026-10-08",
            "course_id": course_id,
        },
    )
    assert r.status_code == 201 and r.json()["urgency"] == "urgent"
    orphan_exam = student.post(
        "/api/v1/events", json={"kind": "final_exam", "title": "x", "due_date": "2026-12-01"}
    )
    assert orphan_exam.status_code == 422
    reminders = student.get("/api/v1/today").json()["reminders"]
    assert reminders[0]["title"] == "Group talk"
    done = student.patch(f"/api/v1/events/{r.json()['id']}", json={"done": True}).json()
    assert done["urgency"] == "done"


def test_forecast_covers_the_rest_of_the_semester(student: TestClient) -> None:
    days = student.get("/api/v1/semester/forecast").json()
    assert days[0]["day"] == "2026-10-06" and days[-1]["day"] == "2026-12-13"
    assert sum(d["required"] for d in days) > 0


def test_insights_after_some_study(student: TestClient, clock: Clock) -> None:
    for _ in range(3):
        item = student.get("/api/v1/today").json()["items"][0]
        sid = student.post(
            "/api/v1/sessions", json={"chapter_id": item["chapter_id"], "planned_minutes": item["minutes"]}
        ).json()["id"]
        clock.advance(minutes=item["minutes"])
        student.post(f"/api/v1/sessions/{sid}/finish", json={"outcome": "finish_part"})
        clock.advance(days=1)
    data = student.get("/api/v1/insights").json()
    assert data["sessions"] == 3
    assert data["streak_days"] == 3  # three days in a row, counted up to yesterday
    assert data["courses"][0]["chapters_total"] == 8
    assert data["adherence"] is not None


def test_demo_account_is_ready_to_explore(client: TestClient) -> None:
    r = client.post("/api/v1/auth/demo")
    assert r.status_code == 201 and r.json()["is_demo"] and r.json()["onboarded"]
    today = client.get("/api/v1/today").json()
    assert today["items"] and today["reminders"]
    courses = client.get("/api/v1/courses").json()
    assert len(courses) == 4
    paces = {c["code"]: c["pace_factor"] for c in courses}
    assert paces["SWT301"] > paces["PRP201c"]  # the demo student is slower at testing than at Python
    insights = client.get("/api/v1/insights").json()
    assert insights["total_minutes"] > 0
    # Demo users cannot store a key.
    r = client.put(
        "/api/v1/settings/ai", json={"provider": "gemini", "api_key": "AIzaSyD-not-a-real-key-123"}
    )
    assert r.status_code == 403


def test_setup_fits_the_semester_to_the_students_time(client: TestClient) -> None:
    from tests.conftest import SEMESTER, register

    register(client)
    # A new account has no semester yet: the setup screen asks, the planner refuses.
    assert client.get("/api/v1/semester").json() is None
    assert client.get("/api/v1/today").status_code == 409
    client.put("/api/v1/semester", json=SEMESTER)
    for code in ("PRP201c", "SWT301", "DBI202", "CSD201", "MAS291"):
        assert client.post("/api/v1/courses", json={**COURSE, "code": code}).status_code == 201
    # 5 x 105 h of syllabus self-study would need ~8 h/day; setup fits the plan to 70 % of the time.
    load = client.get("/api/v1/today").json()["load"]
    assert 0.6 < load <= 0.71
