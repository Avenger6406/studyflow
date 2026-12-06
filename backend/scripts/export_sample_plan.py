"""Export a real plan from the demo student for the landing page.

The pace strip on the landing page is not a mock-up: it is what the planner
produces for the demo student on a fixed day. Run from backend/:

    uv run python scripts/export_sample_plan.py ../frontend/src/assets/sample-plan.json
"""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from studyflow.config import Settings
from studyflow.db import Database
from studyflow.main import create_app
from studyflow.services.context import AppContext

# Tuesday 10 November 2026, 09:00 in Hanoi: week 10 of a 14-week semester.
FIXED_NOW = datetime(2026, 11, 10, 2, 0, tzinfo=UTC)


def main(out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(
            env="dev",
            database_url=f"sqlite:///{Path(tmp) / 'sample.db'}",
            secret_key="sample-export-key-not-used-for-anything-real",  # type: ignore[arg-type]  # noqa: S106
            ai_provider="disabled",
            demo_seed=2026,
        )
        ctx = AppContext(settings=settings, db=Database(settings.database_url), clock=lambda: FIXED_NOW)
        with TestClient(create_app(settings, ctx), headers={"X-Requested-With": "StudyFlow"}) as client:
            assert client.post("/api/v1/auth/demo").status_code == 201
            semester = client.get("/api/v1/semester").json()
            courses = client.get("/api/v1/courses").json()
            events = client.get("/api/v1/events").json()
            days = client.get("/api/v1/semester/forecast").json()
            studied = client.get("/api/v1/semester/studied").json()
            today = client.get("/api/v1/today").json()

    short = {c["id"]: f"c{i + 1}" for i, c in enumerate(courses)}
    required = [i for i in today["items"] if i["kind"] == "required"]
    sample = {
        "semester": {
            "name": semester["name"].replace(" (demo)", ""),
            "start": semester["start_date"],
            "end": semester["end_date"],
            "today": semester["today"],
            "week": today["week_of_semester"],
            "weeks": today["weeks_in_semester"],
        },
        "courses": [
            {"id": short[c["id"]], "code": c["code"], "name": c["name"], "color": c["color"]} for c in courses
        ],
        "events": [
            {
                "course_id": short.get(e["course_id"] or ""),
                "kind": e["kind"],
                "title": e["title"],
                "due_date": e["due_date"],
                "is_milestone": e["is_milestone"],
                "done": e["done"],
            }
            for e in events
        ],
        "days": [
            {
                "day": d["day"],
                "by_course": dict(sorted((short[k], v) for k, v in d["by_course"].items() if v > 0)),
            }
            for d in days
        ],
        "studied": [
            {
                "day": d["day"],
                "by_course": dict(sorted((short[k], round(v)) for k, v in d["by_course"].items())),
            }
            for d in studied
        ],
        "today": {
            "required_minutes": sum(i["minutes"] for i in required),
            "capacity": today["capacity"],
            "load": round(today["load"], 2),
            "items": [
                {
                    "course_code": i["course_code"],
                    "course_color": i["course_color"],
                    "chapter_title": i["chapter_title"],
                    "minutes": i["minutes"],
                    "finishes_chapter": i["finishes_chapter"],
                    "reason": i["reason"],
                }
                for i in required
            ],
        },
    }
    out.write_text(json.dumps(sample, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out}: {len(sample['courses'])} courses, {len(sample['days'])} days")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
