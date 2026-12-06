from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import register


def test_register_sets_a_hardened_session_cookie(client: TestClient) -> None:
    r = client.post(
        "/api/v1/auth/register",
        json={"email": "A@Example.com", "password": "correct horse battery", "display_name": "  Duong  "},
    )
    assert r.status_code == 201
    assert r.json()["email"] == "a@example.com"
    assert r.json()["display_name"] == "Duong"
    cookie = r.headers["set-cookie"]
    assert "sf_session=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert client.get("/api/v1/auth/me").json()["email"] == "a@example.com"


def test_weak_and_duplicate_registrations_are_refused(client: TestClient) -> None:
    weak = client.post(
        "/api/v1/auth/register", json={"email": "b@example.com", "password": "short", "display_name": "B"}
    )
    assert weak.status_code == 422 and "at least" in weak.json()["detail"]
    same = client.post(
        "/api/v1/auth/register",
        json={"email": "b@example.com", "password": "b@example.com", "display_name": "B"},
    )
    assert same.status_code == 422
    register(client, "b@example.com")
    again = client.post(
        "/api/v1/auth/register",
        json={"email": "B@example.com", "password": "another good password", "display_name": "B"},
    )
    assert again.status_code == 409


def test_login_errors_do_not_reveal_which_part_was_wrong(client: TestClient) -> None:
    register(client)
    client.post("/api/v1/auth/logout")
    unknown = client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "whatever123"}
    )
    wrong = client.post(
        "/api/v1/auth/login", json={"email": "duong@example.com", "password": "wrong password"}
    )
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["detail"] == wrong.json()["detail"]
    ok = client.post(
        "/api/v1/auth/login", json={"email": "duong@example.com", "password": "correct horse battery"}
    )
    assert ok.status_code == 200


def test_login_is_rate_limited_per_email(client: TestClient) -> None:
    register(client)
    client.post("/api/v1/auth/logout")
    codes = [
        client.post(
            "/api/v1/auth/login", json={"email": "duong@example.com", "password": "nope nope"}
        ).status_code
        for _ in range(9)
    ]
    assert codes[:8] == [401] * 8
    assert codes[8] == 429


def test_logout_invalidates_the_session_server_side(client: TestClient) -> None:
    register(client)
    assert client.get("/api/v1/auth/session").json()["user"]["display_name"] == "Duong"
    token = client.cookies.get("sf_session")
    client.post("/api/v1/auth/logout")
    client.cookies.set("sf_session", token or "")
    assert client.get("/api/v1/auth/me").status_code == 401
    # The web app asks this on every page load: a visitor gets 200 and no user.
    r = client.get("/api/v1/auth/session")
    assert r.status_code == 200 and r.json() == {"user": None}


def test_state_changing_requests_need_the_csrf_header(client: TestClient) -> None:
    r = client.post(
        "/api/v1/auth/register",
        headers={"X-Requested-With": ""},
        json={"email": "c@example.com", "password": "correct horse battery", "display_name": "C"},
    )
    assert r.status_code == 403


def test_security_headers_on_api_responses(client: TestClient) -> None:
    r = client.get("/healthz")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    api = client.get("/api/v1/auth/me")
    assert api.status_code == 401
    assert api.headers["cache-control"] == "no-store"
    assert api.headers["content-security-policy"].startswith("default-src 'none'")


def test_password_change_signs_out_other_sessions(client: TestClient, ctx) -> None:  # type: ignore[no-untyped-def]
    register(client)
    other = TestClient(client.app, headers={"X-Requested-With": "StudyFlow"})
    assert (
        other.post(
            "/api/v1/auth/login", json={"email": "duong@example.com", "password": "correct horse battery"}
        ).status_code
        == 200
    )
    r = client.post(
        "/api/v1/auth/password",
        json={"current_password": "correct horse battery", "new_password": "a brand new passphrase"},
    )
    assert r.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 200
    assert other.get("/api/v1/auth/me").status_code == 401


def test_delete_account_removes_everything(student: TestClient) -> None:
    assert student.delete("/api/v1/auth/me").status_code == 204
    assert student.get("/api/v1/auth/me").status_code == 401
    r = student.post(
        "/api/v1/auth/login", json={"email": "duong@example.com", "password": "correct horse battery"}
    )
    assert r.status_code == 401


def test_users_cannot_touch_each_others_data(student: TestClient) -> None:
    course = student.get("/api/v1/courses").json()[0]
    chapter_id = course["chapters"][0]["id"]
    intruder = TestClient(student.app, headers={"X-Requested-With": "StudyFlow"})
    register(intruder, "eve@example.com")
    intruder.put(
        "/api/v1/semester",
        json={
            "name": "x",
            "start_date": "2026-09-07",
            "end_date": "2026-12-13",
            "timezone": "Asia/Ho_Chi_Minh",
            "weekday_minutes": [60] * 7,
        },
    )
    assert intruder.post("/api/v1/sessions", json={"chapter_id": chapter_id}).status_code == 404
    assert intruder.post(f"/api/v1/chapters/{chapter_id}/skip").status_code == 404
    assert intruder.delete(f"/api/v1/courses/{course['id']}").status_code == 404


def test_production_refuses_to_start_without_its_own_secret_and_secure_cookies() -> None:
    import pytest
    from pydantic import ValidationError

    from studyflow.config import Settings

    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(env="prod", cookie_secure=True)  # random per-process key: stored AI keys lost on restart
    with pytest.raises(ValidationError, match="COOKIE_SECURE"):
        Settings(env="prod", secret_key="x" * 48)  # type: ignore[arg-type]
    assert Settings(env="prod", secret_key="x" * 48, cookie_secure=True).env == "prod"  # type: ignore[arg-type]
