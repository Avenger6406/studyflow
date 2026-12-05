"""Builds the public synthetic import benchmark.

For each course a ground-truth JSON, an FLM-style syllabus page as pasted text
and as two screenshots (course info + assessments, session schedule), in two
visual styles. Plus FAP-style exam schedules with a fake student's name on
them, to test date extraction and personal-data detection.

Everything here is generated: no real syllabus or student data is used.

    cd backend && uv run python ../eval/import_eval/generate.py
"""

from __future__ import annotations

import html
import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).parent / "data" / "public"

COURSES = [
    ("PRP201c", "Python Programming", 104, ["Python basics and the environment", "Control flow", "Functions and modules",
     "Strings", "Lists and tuples", "Dictionaries and sets", "Files and exceptions", "Object-oriented Python",
     "CSV, JSON and SQLite", "Charts with matplotlib"]),
    ("SWT301", "Software Testing", 104, ["Fundamentals of testing", "Testing throughout the life cycle",
     "Static testing", "Black-box test techniques", "White-box test techniques", "Test management",
     "Tool support for testing"]),
    ("DBI202", "Introduction to Databases", 105, ["The relational model", "Entity-relationship modelling",
     "Relational algebra", "SQL queries", "Joins and subqueries", "Normal forms", "Transactions and indexes"]),
    ("CSD201", "Data Structures and Algorithms", 105, ["Complexity analysis", "Linked lists", "Stacks and queues",
     "Recursion", "Binary search trees", "Balanced trees", "Heaps and priority queues", "Hashing", "Sorting",
     "Graphs"]),
    ("MAS291", "Statistics and Probability", 100, ["Descriptive statistics", "Probability", "Random variables",
     "Discrete distributions", "Continuous distributions", "Sampling distributions", "Confidence intervals",
     "Hypothesis tests", "Linear regression"]),
    ("PRO192", "Object-Oriented Programming", 104, ["Java fundamentals", "Classes and objects", "Encapsulation",
     "Inheritance", "Polymorphism", "Interfaces and abstract classes", "Collections", "Exceptions and files"]),
    ("SWR302", "Software Requirements", 104, ["Requirements engineering overview", "Elicitation",
     "Use cases", "Analysis models", "Specifying requirements", "Validation", "Requirements management"]),
    ("WED201c", "Web Design", 100, ["HTML foundations", "CSS and the box model", "Responsive layout",
     "Typography and colour", "Forms and accessibility", "Introduction to JavaScript"]),
    ("OSG202", "Operating Systems", 105, ["Operating system concepts", "Processes and threads", "CPU scheduling",
     "Synchronisation", "Deadlocks", "Memory management", "Virtual memory", "File systems"]),
    ("NWC204", "Computer Networking", 105, ["Networks and the Internet", "Application layer", "Transport layer",
     "Network layer", "Routing", "Link layer", "Wireless and mobile networks"]),
    ("JPD113", "Elementary Japanese 1-A1.1", 90, ["Hiragana", "Katakana", "Greetings and introductions",
     "Numbers and time", "Daily activities", "Shopping"]),
    ("SSG105", "Communication and In-Group Working Skills", 90, ["Communication basics", "Listening",
     "Business writing", "Presentations", "Meetings", "Teamwork and conflict"]),
]

ASSESSMENT_PLANS = [
    [("assignment", "Assignment", 10), ("progress_test", "Progress Test 1", 10), ("progress_test", "Progress Test 2", 10),
     ("practical_exam", "Practical Exam", 30), ("final_exam", "Final Exam", 40)],
    [("quiz", "Quiz", 10), ("assignment", "Lab", 20), ("progress_test", "Progress Test", 20),
     ("final_exam", "Final Exam", 50)],
    [("presentation", "Group Presentation", 20), ("project", "Project", 30), ("progress_test", "Progress Test", 10),
     ("final_exam", "Final Exam", 40)],
]

STYLE_LIGHT = """body{font-family:Arial,Helvetica,sans-serif;background:#fff;color:#222;margin:24px;font-size:14px}
h2{color:#f37021;margin:0 0 12px}table{border-collapse:collapse;width:100%;margin:10px 0}
td,th{border:1px solid #ccc;padding:5px 8px;text-align:left;vertical-align:top}th{background:#f0f0f0}"""
STYLE_DARK = """body{font-family:Segoe UI,Tahoma,sans-serif;background:#1e1f24;color:#e6e6e6;margin:18px;font-size:15px}
h2{color:#7cc4ff;margin:0 0 10px}table{border-collapse:collapse;width:100%;margin:8px 0}
td,th{border:1px solid #3a3c44;padding:6px 9px;text-align:left}th{background:#2a2c33}"""


def sessions_for(chapters: list[str], rng: random.Random) -> tuple[list[tuple[int, str]], list[list[int]]]:
    rows: list[tuple[int, str]] = []
    groups: list[list[int]] = []
    n = 0
    for i, title in enumerate(chapters, start=1):
        group = []
        parts = rng.choice([2, 3, 3, 4])
        for p in range(1, parts + 1):
            n += 1
            suffix = "" if parts == 1 else f" (part {p})"
            rows.append((n, f"Chapter {i}: {title}{suffix}"))
            group.append(n)
        groups.append(group)
        if i in (len(chapters) // 2, len(chapters) // 2 + 1) and not any("Progress" in t for _, t in rows):
            n += 1
            rows.append((n, "Progress test"))
    n += 1
    rows.append((n, "Review"))
    return rows, groups


def build(rng: random.Random) -> list[dict]:
    docs = []
    for k, (code, name, hours, chapters) in enumerate(COURSES):
        rows, groups = sessions_for(chapters, rng)
        plan = ASSESSMENT_PLANS[k % len(ASSESSMENT_PLANS)]
        truth = {
            "document_type": "syllabus",
            "contains_personal_data": False,
            "courses": [{
                "code": code, "name": name, "self_study_hours": hours,
                "chapters": [{"title": t, "sessions": g} for t, g in zip(chapters, groups, strict=True)],
                "assessments": [{"kind": kind, "title": title, "weight_percent": w} for kind, title, w in plan],
            }],
        }
        contact = 45
        info = [("Course Name", name), ("Course Code", code), ("No of credits", "3"),
                ("Degree Level", "Bachelor"),
                ("Time Allocation", f"Study hours ({contact + hours + 1}h) = {contact}h contact hours "
                                    f"+ 1h final exam + {hours}h self-study"),
                ("Pre-requisite", "None"), ("Scoring scale", "10")]
        docs.append({"id": f"syllabus-{code}", "truth": truth, "info": info, "sessions": rows, "assessments": plan})
    return docs


def to_text(doc: dict) -> str:
    lines = ["SYLLABUS"]
    lines += [f"{i}\t{label}\t{value}" for i, (label, value) in enumerate(doc["info"], start=1)]
    lines += ["Session\tTopic\tLearning-Teaching Type\tLO\tStudent's task"]
    lines += [f"{n}\t{topic}\tOffline\tLO{min(6, 1 + n // 6)}\tRead materials" for n, topic in doc["sessions"]]
    lines += ["Assessment", "Category\tType\tWeight\tCompletion criteria"]
    lines += [f"{title}\t{'on-going' if kind not in ('final_exam', 'practical_exam') else 'final'}\t{w}%\t>0"
              for kind, title, w in doc["assessments"]]
    return "\n".join(lines) + "\n"


def to_html(doc: dict, style: str, part: str) -> str:
    esc = html.escape
    if part == "info":
        body = "<h2>Syllabus Details</h2><table>" + "".join(
            f"<tr><th>{i}</th><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for i, (k, v) in enumerate(doc["info"], 1)
        ) + "</table><h2>Assessment(s)</h2><table><tr><th>#</th><th>Category</th><th>Type</th><th>Part</th>" \
            "<th>Weight</th><th>Completion Criteria</th></tr>" + "".join(
            f"<tr><td>{i}</td><td>{esc(title)}</td><td>{'final' if kind.endswith('exam') else 'on-going'}</td>"
            f"<td>1</td><td>{w}%</td><td>&gt;0</td></tr>" for i, (kind, title, w) in enumerate(doc["assessments"], 1)
        ) + "</table>"
    else:
        body = "<h2>Session(s)</h2><table><tr><th>Session</th><th>Topic</th><th>Learning-Teaching Type</th>" \
               "<th>LO</th><th>Student Materials</th></tr>" + "".join(
            f"<tr><td>{n}</td><td>{esc(t)}</td><td>Offline</td><td>LO{min(6, 1 + n // 6)}</td><td>Slides</td></tr>"
            for n, t in doc["sessions"]
        ) + "</table>"
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{style}</style></head><body>{body}</body></html>"


def exam_schedules(rng: random.Random) -> list[dict]:
    docs = []
    for k in range(6):
        picked = rng.sample(COURSES, 4)
        start = date(2026, 12, 1) + timedelta(days=rng.randint(0, 6))
        rows, courses = [], []
        for i, (code, name, *_rest) in enumerate(picked):
            pe = start + timedelta(days=2 * i)
            fe = pe + timedelta(days=7 + rng.randint(0, 3))
            entries = []
            if i % 2 == 0:
                entries.append(("practical_exam", "Practical Exam", pe, "PE", "08:00-10:00"))
            entries.append(("final_exam", "Final Exam", fe, "FE", "13:00-14:30"))
            for kind, title, day, short, time in entries:
                rows.append((code, name, day, short, time))
            courses.append({"code": code, "name": name, "chapters": [], "assessments": [
                {"kind": kind, "title": title, "date": day.isoformat()} for kind, title, day, _s, _t in entries]})
        docs.append({
            "id": f"exams-{k + 1}",
            "student": f"Nguyen Van {rng.choice(['An', 'Binh', 'Cuong', 'Dung', 'Giang', 'Hoa'])}",
            "student_id": f"HE{rng.randint(170000, 209999)}",
            "rows": sorted(rows, key=lambda r: r[2]),
            "truth": {"document_type": "exam_schedule", "contains_personal_data": True, "courses": courses},
        })
    return docs


def exam_html(doc: dict, style: str) -> str:
    esc = html.escape
    rows = "".join(
        f"<tr><td>{i}</td><td>{esc(code)}</td><td>{esc(name)}</td><td>{day.strftime('%d/%m/%Y')}</td>"
        f"<td>{rng_room(i)}</td><td>{time}</td><td>{short}</td><td>{'Final' if short == 'FE' else 'Practical'}</td></tr>"
        for i, (code, name, day, short, time) in enumerate(doc["rows"], 1)
    )
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{style}</style></head><body>"
            f"<h2>View exam schedule</h2><p>Student: <b>{esc(doc['student'])} ({doc['student_id']})</b></p>"
            "<table><tr><th>No</th><th>Subject code</th><th>Subject name</th><th>Date</th><th>Room</th><th>Time</th>"
            f"<th>Exam form</th><th>Exam type</th></tr>{rows}</table></body></html>")


def rng_room(i: int) -> str:
    return f"BE-{200 + i * 7}"


def main() -> None:
    from playwright.sync_api import sync_playwright

    rng = random.Random(42)
    ROOT.mkdir(parents=True, exist_ok=True)
    manifest = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 900}, device_scale_factor=1)
        for doc in build(rng):
            (ROOT / f"{doc['id']}.json").write_text(json.dumps(doc["truth"], indent=2))
            (ROOT / f"{doc['id']}.txt").write_text(to_text(doc))
            for style_name, style in (("light", STYLE_LIGHT), ("dark", STYLE_DARK)):
                images = []
                for part in ("info", "sessions"):
                    page.set_content(to_html(doc, style, part))
                    path = ROOT / f"{doc['id']}-{style_name}-{part}.png"
                    page.screenshot(path=str(path), full_page=True)
                    images.append(path.name)
                manifest.append({"id": f"{doc['id']}-{style_name}", "truth": f"{doc['id']}.json", "images": images,
                                 "text": None, "kind": "syllabus-screenshot"})
            manifest.append({"id": f"{doc['id']}-paste", "truth": f"{doc['id']}.json", "images": [],
                             "text": f"{doc['id']}.txt", "kind": "syllabus-text"})
        for doc in exam_schedules(rng):
            (ROOT / f"{doc['id']}.json").write_text(json.dumps(doc["truth"], indent=2))
            page.set_content(exam_html(doc, STYLE_LIGHT))
            path = ROOT / f"{doc['id']}.png"
            page.screenshot(path=str(path), full_page=True)
            manifest.append({"id": doc["id"], "truth": f"{doc['id']}.json", "images": [path.name], "text": None,
                             "kind": "exam-schedule"})
        browser.close()
    (ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"{len(manifest)} items in {ROOT}")


if __name__ == "__main__":
    main()
