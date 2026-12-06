# Architecture

StudyFlow is one deployable unit: a FastAPI service that also serves the built React app. The interesting
part is the planning domain, a set of pure functions with no I/O. Everything else (HTTP, the database, AI
providers) is a thin shell around it.

```mermaid
flowchart TB
  subgraph web["frontend/ (React 19, TanStack Query)"]
    today["Today"]; semester["Semester + pace strip"]; setup["Setup + import review"]
  end
  subgraph api["backend/src/studyflow/api (FastAPI routers)"]
    auth["auth"]; plan["plan, sessions"]; sem["semester, courses, events"]; imp["import, AI key"]
  end
  subgraph services["services/ (transactions, orchestration)"]
    planning["planning: compute_plan, today_view, forecast_view"]
    study["study: start / finish / postpone"]
    importer["importer: provider choice, quota, validation"]
  end
  subgraph domain["domain/ (pure, no I/O)"]
    planner["planner.plan_day"]; calibration["calibration.BayesianPace"]
    workload["workload.fit_scale"]; forecast["forecast"]; lifecycle["task_state, reminders"]
  end
  web --> api --> services --> domain
  services --> db[("SQLAlchemy 2 + SQLite<br/>Alembic migrations")]
  importer --> providers["ai/providers: Gemini, OpenAI-compatible, replay, rules"]
```

## The planner

`domain/planner.py`, `plan_day(today, semester, courses, chapters, events, capacity, pace, studied_today)`.

1. **Targets.** Every course gets one target per dated test (progress test, practical exam, final exam, quiz)
   saying which chapters must be learned by when. The deadline is moved earlier by review days (three before a
   final, two before a practical, one before a progress test or quiz). If a test does not say which chapters it
   covers, coverage is estimated from the calendar. Until exam dates are known, the end of the semester is the
   target.
2. **Work left.** For each target: the open chapters it covers, each chapter's remaining baseline minutes
   times the student's pace factor for that course.
3. **Share.** The smallest constant fraction of the student's study time that meets every target of the
   course: `share = max over targets (work needed by the target / study minutes available until it)`.
   Minutes already studied today are added back, so finishing a session never moves the goalposts.
4. **Load** is the sum of shares. Below 0.85 the semester is on track, up to 1.0 it is tight, above 1.0 it
   does not fit, and the student is told which tests are at risk and by how many minutes.
5. **Today's minutes.** Each course gets `share × today's capacity − minutes already studied today`.
   Allocations too small to study are pooled into whole 20-minute chunks for the courses that need them most
   (this pooling is what guarantees deadlines: dropping small allocations pushed work late and failed the
   property tests). When the semester is overloaded, tests within seven days get their full need first and the
   rest is shared proportionally, so a near test is not lost to a distant final.
6. **Chapters.** Minutes are cut into chapters in syllabus order, finishing small leftovers instead of leaving
   slivers. Spare time is offered as optional "get ahead" items.

Because the plan is recomputed from the current state on every request, there is no schedule to repair: a
missed day or a slow chapter simply raises the share of what is left.

**Tested properties** (`tests/domain/test_planner.py`, with Hypothesis generating random semesters): the plan
never asks for more than the day's time; chapters stay in syllabus order; and a student who does exactly what
the plan says meets every deadline that could be met at all.

## The pace estimator

`domain/calibration.py`, `BayesianPace`. Each finished session gives a ratio: minutes spent divided by the
chapter's baseline minutes. The estimate for a course is the posterior mean of a log-normal model:

- `log ratio ~ Normal(log pace_course, sigma²)` for each session, weighted by how long the session was;
- `log pace_course ~ Normal(student_mean, tau_course²)`: a new course starts from the student's pace in their
  other courses (estimated leave-one-out), so a slow student is not treated as average on day one;
- **robust**: residuals beyond 1.5 standard deviations get proportionally less weight (Huber), so a timer left
  running overnight barely moves the estimate; ratios are clamped to 0.25 to 4 as a last guard;
- **forgetting**: each newer session of the same course multiplies older weights by 0.92, so a student who
  speeds up is followed.

It also returns an 80 % interval, which the Semester page shows ("likely 0.8× to 1.1×").

A pace sample is only recorded for sessions of at least 3 minutes covering at least 5 baseline minutes, and
only when the student says they finished the chapter or today's part: "I stopped early" is not evidence of
pace.

## Initial workload

Syllabi list about 100 self-study hours per course; five courses in a ten-week term would need seven hours a
day. `domain/workload.fit_scale` keeps the syllabus hours as relative weights and scales the total so the
first plan needs 70 % of the student's stated time, measured with the real planner and the real deadlines.
While the student is still setting up, the scale is refitted as courses are added; after setup it is frozen
and the pace estimator takes over.

## Lifecycle

A chapter is `pending`, `in_progress`, `completed` or `skipped` (`domain/task_state.py`, an explicit
transition table; `reopen` and `restore` undo mistakes). A planned chapter that gets no session by the end of
its day is counted as delayed, unless the student postponed it on purpose. Projects, reports and presentations
are not planned in minutes; they are reminders whose urgency rises as the date approaches (quiet, notice,
warning, urgent, overdue), as in the v1 specification.

## Data and requests

- Sessions are random 256-bit tokens; only their SHA-256 hash is stored. The cookie is HttpOnly, SameSite=Lax
  and Secure in production. State-changing requests must carry `X-Requested-With: StudyFlow` (CSRF).
- A plan snapshot is stored once a day per student so yesterday's unfinished items can be counted as delays.
- Times are stored in UTC; "today" is computed in the semester's time zone (Asia/Ho_Chi_Minh by default).
- `GET /api/v1/today` is the hot path: one query per table for the student's semester, then the pure
  planner. It runs in a few milliseconds on SQLite.

## Decisions

| Decision | Alternatives | Why |
|---|---|---|
| Plan from a share of daily time, recomputed on every request | Fixed timetable; priority scores | Every number has a unit and can be explained; nothing to repair after a missed day |
| Bayesian pace with partial pooling | Moving average; per-course mean | Accurate from the first session, robust to forgotten timers (see `eval/`) |
| AI only for reading documents | AI planning; no AI | Daily use stays free, fast and deterministic; the slowest manual step gets automated |
| Shared catalog of checked syllabi | Every student imports | Cost per course becomes one import, and later students skip the AI entirely |
| SQLite + Alembic, one replica | Postgres from day one | Enough for a single school; SQLAlchemy and Alembic make the move to Postgres a configuration change |
| One container serving API and web app | Separate frontend hosting | One thing to deploy, scan and sign; no CORS in production |
