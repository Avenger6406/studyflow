"""The two journeys that matter: a visitor trying the demo, and a new student setting up a semester."""

from __future__ import annotations

import re
import time
from pathlib import Path

from playwright.sync_api import Page, expect

SAMPLES = Path(__file__).resolve().parents[1] / "eval" / "import_eval" / "data" / "public"


def test_a_visitor_tries_the_demo(page: Page) -> None:
    page.goto("/")
    expect(page.get_by_role("heading", level=1)).to_contain_text("on pace for its exams")
    page.get_by_role("button", name="Try the demo").first.click()

    expect(page).to_have_url(re.compile(r"/today$"))
    expect(page.get_by_text("keeps every course on track today")).to_be_visible()
    expect(page.get_by_role("button", name="Start").first).to_be_visible()

    page.get_by_role("link", name="Semester").first.click()
    strip = page.get_by_role("img", name=re.compile("pace strip"))
    expect(strip).to_be_visible()
    for code in ("PRP201c", "SWT301", "WDU203c", "SSG105"):
        expect(strip.get_by_text(code, exact=True)).to_be_visible()


def test_a_new_student_sets_up_a_semester_and_studies(page: Page) -> None:
    page.goto("/signup")
    page.get_by_label("Your name").fill("Cao Sơn Tùng Dương")
    page.get_by_label("Email").fill(f"e2e-{time.time_ns()}@example.com")
    page.get_by_label("Password").fill("correct horse battery staple")
    page.get_by_role("button", name="Create account").click()

    # Step 1: semester and weekly study time (defaults are fine).
    expect(page).to_have_url(re.compile(r"/setup$"))
    page.get_by_role("button", name="Continue").click()

    # Step 2: one course from the shared catalog, one from a pasted syllabus (no AI needed).
    page.get_by_placeholder("Course code or name, e.g. PRP201c").fill("SWT301")
    page.get_by_role("button", name="Add", exact=True).first.click()
    expect(page.get_by_text("SWT301 added")).to_be_visible()

    page.get_by_role("button", name="Pasted text").click()
    page.get_by_label("Syllabus text").fill((SAMPLES / "syllabus-CSD201.txt").read_text())
    page.get_by_role("button", name="Read the text").click()
    expect(page.get_by_role("heading", name="Check what was read")).to_be_visible()
    expect(page.get_by_text("Read without AI, at no cost.")).to_be_visible()
    page.get_by_role("button", name="Save to my semester").click()
    expect(page.get_by_text("Added CSD201")).to_be_visible()

    # Step 3: no exam schedule yet; the plan aims at the end of the semester.
    page.get_by_role("button", name="Continue").click()
    page.get_by_role("button", name="Show my plan").click()
    expect(page).to_have_url(re.compile(r"/today$"))
    expect(page.get_by_text("No exam dates yet")).to_be_visible()

    # Study: start the first chapter and end the session.
    page.get_by_role("button", name="Start").first.click()
    page.get_by_role("button", name="End session").click()
    page.get_by_role("button", name="I stopped early").click()
    expect(page.get_by_text(re.compile(r"min studied of"))).to_be_visible()
