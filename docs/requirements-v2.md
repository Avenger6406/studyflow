# StudyFlow requirements, version 2

Version 1 was an SWR302 (Software Requirements) analysis: context and swimlane diagrams, a learning-task state
machine, 24 use cases and non-functional requirements for an "adaptive study workload" planner. Version 2
builds it. This document keeps v1's use-case numbering so every requirement can be traced to the original,
and records where v2 changed the specification and why.

## Scope and actors

- **Student**: plans and studies. The only human actor in v2.
- **AI provider**: reads syllabus and exam-schedule documents on request (Gemini, or any OpenAI-compatible
  server such as a local Ollama). Replaces v1's School Portal API, which does not exist publicly.
- **Administrator** use cases (UC20 to UC24) are out of scope for v2; operators configure the server with
  environment variables instead.

```mermaid
flowchart LR
  student(("Student")) -- "courses, exam dates, sessions" --> sf["StudyFlow"]
  sf -- "today's plan, pace, warnings, reminders" --> student
  sf -- "screenshot or page text (on import only)" --> ai["AI provider"]
  ai -- "structured draft (JSON)" --> sf
```

## Use cases: v1 to v2

| v1 | Use case | v2 status | Where |
|---|---|---|---|
| UC01 | Register account | Built | `POST /auth/register`, Sign-up page |
| UC02 | Login / authenticate | Built (email and password; v1's OAuth deferred) | `POST /auth/login`, sessions |
| UC03 | Reset password | Changed: change password while signed in; e-mail reset deferred (needs a mail service) | `POST /auth/password` |
| UC04 | Sync school data (main) | **Redesigned**: import from a screenshot or pasted page, review, save; shared catalog | Setup and Import pages, `/import/*`, `/catalog` |
| UC05 | Generate semester learning tasks (main) | Built: chapters from the syllabus session list, weights, baseline minutes fitted to the student's time | `services/courses.py`, `domain/workload.py` |
| UC06 | View today's to-do list | Built | Today page, `GET /today` |
| UC07 | Manage learning tasks (main) | Built: start, end (three outcomes), postpone, skip, mark studied, reopen, restore | `/sessions`, `/chapters/{id}/*` |
| UC08 | Track learning progress (main) | Built | History page, `GET /insights` |
| UC09 | Manage academic events (main) | Built: add, edit, delete dates; import an exam schedule | Semester page (Dates), `/events` |
| UC10 | Generate today's to-do list (main) | **Redesigned**: pace planner instead of weighted pressures | `domain/planner.py` |
| UC11 | View semester workload overview | Built: load meter, pace strip, forecast | Semester page, `GET /semester/forecast` |
| UC12 | Manage persistent reminders | Built: urgency levels, mark done | Today page (Deadlines) |
| UC13 | View learning history | Built | History page |
| UC14 | Manage user profile | Built: name, theme, own AI key, delete account | Settings page |
| UC15 | Configure notification preferences | Deferred: no push or e-mail channel yet | |
| UC16 | Logout | Built (server-side session revocation) | `POST /auth/logout` |
| UC17 | Provide system feedback | Deferred | |
| UC20 to UC24 | Administration | Out of scope | |

## Functional requirements

Each requirement names the test that checks it.

| ID | Requirement | Verified by |
|---|---|---|
| FR-1 | The plan never asks for more minutes than the student set aside for the day (plus rounding to 5 minutes). | `tests/domain/test_planner.py` (property test) |
| FR-2 | Chapters of a course are planned in syllabus order. | `tests/domain/test_planner.py` (property test) |
| FR-3 | When the semester fits the student's time, a student who follows the plan finishes every test's chapters before its review days. | `tests/domain/test_planner.py` (property test) |
| FR-4 | When the semester does not fit, the student is told so with numbers: the load, and the minutes a day that are missing. | `tests/domain/test_planner.py`, `tests/api/test_study_flow.py` |
| FR-5 | Finishing a session never raises the remaining requirement for today. | `tests/domain/test_planner.py` |
| FR-6 | The pace estimate starts from the student's other courses, follows a changing pace, and is barely moved by one extreme session. | `tests/domain/test_calibration.py`, `eval/run_calibration.py` |
| FR-7 | "I stopped early" never closes a chapter and never counts as pace evidence. | `tests/api/test_study_flow.py` |
| FR-8 | Required items left untouched on a past day are counted as delayed; postponing moves a chapter out of today. | `tests/api/test_study_flow.py` |
| FR-9 | Projects, reports and presentations are reminders, not planned minutes, with urgency rising as the date nears. | `tests/domain/test_lifecycle_and_reminders.py` |
| FR-10 | Nothing read by AI is saved until the student reviews it; exam schedules are never shared. | `tests/ai/test_import_api.py` |
| FR-11 | Imports on the server's key are limited per account per month; a student's own key is not counted. | `tests/ai/test_import_api.py` |
| FR-12 | Pasted syllabus text is read without any AI call and at no cost. | `tests/ai/test_import_api.py`, `eval/import_eval` |
| FR-13 | A first-time visitor can try a realistic demo without signing up. | `tests/api/test_study_flow.py`, `e2e/test_flows.py` |
| FR-14 | Deleting an account deletes all of the student's data. | `tests/api/test_auth_and_security.py` |

## Learning-task lifecycle

v1's states map onto v2 as follows: *Generated* and *Available* are `pending` (a chapter is available when the
planner puts it on today's list); *In progress* is `in_progress`; *Completed* is `completed`; *Abandoned* is
"stopped early" (the chapter stays open with the estimated progress); *Delayed* is a counter on the chapter
rather than a state, because a delayed chapter is still simply pending work. v2 adds `skipped` for chapters
that are not examined.

```mermaid
stateDiagram-v2
  [*] --> pending: imported or added from the catalog
  pending --> in_progress: start a session
  in_progress --> in_progress: finished today's part / stopped early
  in_progress --> completed: finished the chapter
  pending --> completed: already studied
  pending --> skipped: not in my exams
  in_progress --> skipped: not in my exams
  skipped --> pending: restore
  completed --> in_progress: reopen
```

## Non-functional requirements

| v1 requirement | v2 |
|---|---|
| Dashboard under 2 s; schedule generation under 5 s | Today's plan is computed in milliseconds without AI; the planner is pure code |
| 99.9 % uptime, offline viewing of today's plan | Health and readiness endpoints, container health check; offline viewing deferred |
| Encryption at rest and in transit, bcrypt passwords, OAuth 2.0 | TLS at the ingress, Argon2id passwords, stored AI keys encrypted; OAuth deferred |
| No sharing of personal data with third parties without consent | Only checked syllabus structures are shared, never exam schedules; AI providers see only the document being imported |
| Responsive design, WCAG | Responsive layout with a mobile tab bar, keyboard focus, labelled controls, charts with text alternatives, colour never the only cue |
| Loosely coupled school integrations, auto-scaling | Import providers behind one interface; one replica on SQLite today, Postgres needed to scale out (see architecture) |

## Changes from v1, and why

1. **School portal sync became document import.** There is no public API for FAP or FLM, and asking students
   for their portal password so a server can scrape it would be a security and terms-of-service problem. A
   screenshot is something every student can produce, and a model can read it.
2. **Priority pressures became a pace planner.** v1 summed weighted signals into a priority score. The scores
   had no unit, so neither the student nor a test could say whether a plan was right. v2 plans in minutes and
   fractions of available time, which makes FR-1 to FR-5 checkable. In simulation it prepares 92 % of tests
   fully instead of 78 %.
3. **The moving average became a Bayesian estimate.** v1 averaged the last five sessions and updated only past
   a 10 % threshold. One forgotten timer could triple the estimate for five sessions. v2's error after ten
   sessions is about a third of v1's, and a fifth with forgotten timers.
4. **Syllabus hours are scaled to the student's time.** Taken literally, a full FPT semester needs about seven
   hours of self-study a day, so every plan would start "overloaded". v2 keeps the hours as relative weights.
5. **AI is used, but only to read documents.** v1's design philosophy ("without requiring artificial
   intelligence") still holds for planning. The cost question is answered in [ai-and-cost.md](ai-and-cost.md).
