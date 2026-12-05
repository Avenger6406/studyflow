from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studyflow.config import Settings
from studyflow.db import Database
from studyflow.main import create_app
from studyflow.services.context import AppContext


class Clock:
    """A controllable clock: tests move time instead of sleeping."""

    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


@pytest.fixture
def clock() -> Clock:
    # Tuesday 6 Oct 2026, 09:00 in Hanoi.
    return Clock(datetime(2026, 10, 6, 2, 0, tzinfo=UTC))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        env="test",
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        secret_key="test-secret-key-that-is-long-enough-1234567890",  # type: ignore[arg-type]
        ai_provider="replay",
    )


@pytest.fixture
def ctx(settings: Settings, clock: Clock, tmp_path: Path) -> AppContext:
    context = AppContext(
        settings=settings,
        db=Database(settings.database_url),
        clock=clock,
        recordings_dir=tmp_path / "recordings",
    )
    return context


@pytest.fixture
def client(ctx: AppContext) -> Iterator[TestClient]:
    app = create_app(ctx.settings, ctx)
    with TestClient(app, headers={"X-Requested-With": "StudyFlow"}) as c:
        yield c


def register(
    client: TestClient,
    email: str = "duong@example.com",
    password: str = "correct horse battery",  # noqa: S107
) -> dict:
    r = client.post(
        "/api/v1/auth/register", json={"email": email, "password": password, "display_name": "Duong"}
    )
    assert r.status_code == 201, r.text
    return r.json()


SEMESTER = {
    "name": "Fall 2026",
    "start_date": "2026-09-07",
    "end_date": "2026-12-13",
    "timezone": "Asia/Ho_Chi_Minh",
    "weekday_minutes": [120, 120, 120, 120, 120, 180, 60],
}

COURSE = {
    "code": "prp201C",
    "name": "Python Programming",
    "self_study_hours": 105,
    "chapters": [{"title": f"Chapter {i}", "weight": 1} for i in range(1, 9)],
    "assessments": [
        {
            "kind": "progress_test",
            "title": "Progress Test 1",
            "weight_percent": 10,
            "due_date": "2026-10-27",
            "covers_through_chapter": 2,
        },
        {"kind": "final_exam", "title": "Final Exam", "weight_percent": 40, "due_date": "2026-12-08"},
        {"kind": "practical_exam", "title": "Practical Exam", "weight_percent": 30},
        {"kind": "assignment", "title": "Assignment", "weight_percent": 10, "due_date": "2026-10-30"},
    ],
}


@pytest.fixture
def student(client: TestClient) -> TestClient:
    register(client)
    assert client.put("/api/v1/semester", json=SEMESTER).status_code == 200
    assert client.post("/api/v1/courses", json=COURSE).status_code == 201
    return client
