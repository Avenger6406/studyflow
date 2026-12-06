# StudyFlow

A study planner for university students. It paces every course to its exams, learns how fast you really
study, and uses AI only where it pays for itself: reading your syllabus.

![StudyFlow landing page: the headline "Every course, on pace for its exams", today's plan and the pace strip](docs/images/landing.png)

[![CI](https://github.com/Avenger6406/studyflow/actions/workflows/ci.yml/badge.svg)](https://github.com/Avenger6406/studyflow/actions/workflows/ci.yml)
[![Security](https://github.com/Avenger6406/studyflow/actions/workflows/security.yml/badge.svg)](https://github.com/Avenger6406/studyflow/actions/workflows/security.yml)

## What it does

You add your courses (from a shared catalog, or a screenshot of the syllabus page) and your exam dates. Every
day StudyFlow answers one question: **how much should I study today, and what?**

- **Today** shows one number, the minutes that keep every course on track, split into chapters in syllabus
  order. Anything beyond it is optional. A timer records each session, and you end it honestly: finished the
  chapter, finished today's part, or stopped early.
- **The plan adjusts.** StudyFlow learns your pace in each course, spreads missed work over the coming days,
  and warns you weeks ahead when the semester no longer fits your time.
- **The pace strip** shows the whole semester: one lane per course, what you studied in grey, what the plan
  asks for in colour, rings for tests and exams.
- **Import** reads a syllabus or exam-schedule screenshot with AI, or pasted text without AI. Nothing reaches
  your plan until you have checked it.

| Today | Semester | Import review |
|---|---|---|
| ![Today page](docs/images/today.png) | ![Semester page with the pace strip](docs/images/semester.png) | ![Reviewing an imported syllabus](docs/images/import-review.png) |
| ![Today page, dark theme](docs/images/today-dark.png) | ![History page](docs/images/history.png) | ![Today page on a phone](docs/images/today-mobile.png) |

## Where it comes from

StudyFlow started as a requirements analysis for SWR302 (Software Requirements) at FPT University: an
"adaptive study workload" planner, specified but never built. This repository is version 2: the specification
built as working software, with the parts that did not hold up redesigned and every change measured.

| v1 specification | v2 | Why |
|---|---|---|
| Sync courses and exams from the school portal | Read a screenshot or pasted page, check it, save it; checked syllabi go into a shared catalog | There is no public API, and logging in with a student's password to scrape the portal is a security risk |
| Daily priority from weighted "pressures" | Pace planner: each course gets the share of each day it needs to be ready a few days before every test | v1 left a course untouched for 26 days before its exam on average and fully prepared 78 % of tests; v2 prepares 92 % |
| Pace = average of the last 5 sessions, with a 10 % threshold | Robust Bayesian estimate per course, borrowing from the student's other courses | Error after 10 sessions: 7.8 % instead of 23.6 %; with forgotten timers 9.6 % instead of 44.7 % |
| Planning "without requiring artificial intelligence" | Still true. AI only reads documents, once per course for everyone | Daily use costs nothing and never waits for a model |

The full requirements, traced use case by use case, are in [docs/requirements-v2.md](docs/requirements-v2.md).

## Results

All numbers come from simulations in [`eval/`](eval) that anyone can rerun; they are not a study with real
students. Each simulated student has a hidden pace per course, noise, missed days, forgotten timers and a
pace that drifts over the semester. Every planner gets the same students, the same effort and the same seeds.

**Planners, 300 simulated semesters** (95 % confidence intervals in [eval/results/planners.md](eval/results/planners.md))

| Planner | Tests fully prepared | Weakest course at its final | Longest break before an exam |
|---|---:|---:|---:|
| v1 specification | 77.8 % | 93.1 % | 25.9 days |
| Same minutes for every course | 79.0 % | 93.3 % | 10.6 days |
| Nearest exam first | **95.4 %** | 97.0 % | 31.1 days |
| **StudyFlow v2** | 92.3 % | **97.2 %** | **10.4 days** |

Studying the nearest exam first prepares slightly more tests, but leaves a course untouched for a month before
its final. StudyFlow gives up three points of that to keep every course moving, which is what spaced practice
needs. The CI pipeline reruns a small fixed sample of this on every change and fails if v2 stops beating v1.

**Pace estimation, 2,000 simulated students per scenario** (typical error after 10 sessions, lower is better;
details in [eval/results/calibration.md](eval/results/calibration.md))

| Estimator | Clean data | 5 % forgotten timers | Pace drifts 30 % | New course, 3 others known |
|---|---:|---:|---:|---:|
| v1 rule (average of 5 + threshold) | 23.6 % | 44.7 % | 34.2 % | 23.8 % |
| Moving average of 5 | 11.6 % | 31.8 % | 12.8 % | 11.6 % |
| **v2 Bayesian** | **7.8 %** | **9.6 %** | **10.0 %** | **8.0 %** |

One honest trade-off: after 20 sessions of a drifting pace, the plain moving average (13.0 %) beats v2
(15.7 %), because v2 deliberately trusts history more. The ablations in the results file show what each part
of the estimator contributes.

![Planner comparison chart](eval/results/planners.png)

## AI, and who pays for it

The expensive part of an "AI study planner" is usually calling a model every day. StudyFlow never does:

- **Planning uses no AI.** The plan, the pace estimates and the forecast are plain computation, ready in
  milliseconds.
- **AI only reads documents**, a syllabus or exam-schedule screenshot, through a JSON schema, with the page
  treated as data rather than instructions. You review the result before it is saved.
- **A course is read once, for everyone.** A checked syllabus goes into a shared catalog without personal data;
  the next student in that course adds it with no AI call.
- **The cost has a ceiling.** Each account has a monthly import quota on the server's key. Students can add
  their own free Gemini key (encrypted at rest), and a server can point at a local model (Ollama) that costs
  nothing per call. Pasted text is parsed without AI at all.

[docs/ai-and-cost.md](docs/ai-and-cost.md) has the cost model, the prompt-injection defences and how to run the
import benchmark against Gemini or a local model.

## Architecture

```mermaid
flowchart LR
  browser["Browser<br/>React 19 + TypeScript"] -->|"HTTPS, session cookie"| api
  subgraph server["One container"]
    api["FastAPI<br/>auth, plan, sessions, import"] --> domain["Planning domain<br/>planner, pace, forecast<br/>(pure functions)"]
    api --> db[("SQLite<br/>Alembic migrations")]
    api --> importer["Import service<br/>quota, validation, review"]
  end
  importer -->|"screenshots"| gemini["Gemini API<br/>(server key or student's key)"]
  importer -->|"screenshots"| ollama["OpenAI-compatible<br/>e.g. local Ollama"]
  importer -->|"pasted text"| rules["Rule-based parser<br/>(no AI)"]
```

The planning domain has no I/O: it takes a semester, chapters, events and study history and returns a plan,
which is why it can be property-tested (the plan never exceeds your time, keeps syllabus order, and meets
every deadline that can be met) and replayed thousands of times in simulation.
[docs/architecture.md](docs/architecture.md) explains the planner and the estimator step by step.

```
backend/    FastAPI app, planning domain, AI import, Alembic migrations, tests
frontend/   React web app (Vite)
eval/       Experiments, the import benchmark and the CI regression gate
e2e/        Browser tests of the demo and of a new student's first session
deploy/     Container entrypoint and Kubernetes manifests
docs/       Requirements, architecture, AI and cost, screenshots
```

## Run it

**Quickest** (needs [uv](https://docs.astral.sh/uv/) and Node.js 22+): `./run.sh`, or `.\run.ps1` in Windows
PowerShell. It builds the web app and serves everything at http://localhost:8000; click "Try the demo".

**With Docker** (one container serves the API and the web app):

```bash
cp .env.example .env          # set STUDYFLOW_SECRET_KEY
docker compose up --build     # http://localhost:8000, then "Try the demo"
```

**For development** (Python 3.12+ with [uv](https://docs.astral.sh/uv/), Node 22):

```bash
cd backend && uv sync && uv run uvicorn --factory studyflow.main:create_app --reload   # API on :8000
cd frontend && npm install && npm run dev                                              # app on :5173
```

**Tests**

```bash
cd backend && uv run pytest              # 108 tests, 92 % coverage: planner properties, API, security, AI import
cd frontend && npm test && npm run build # unit tests, type check, production build
cd backend && uv run python ../eval/regression_gate.py   # v2 must still beat v1

# Browser tests against the built app
cd backend && uv run --with playwright python -m playwright install chromium
uv run --with playwright pytest ../e2e
```

## Quality and security

Every push runs: lint, strict type checks and tests for both halves; the evaluation gate; browser tests; a
container build that is started read-only as a non-root user and smoke-tested; a Trivy scan that fails on
fixable high or critical vulnerabilities; an SBOM; CodeQL for Python, TypeScript and the workflows themselves;
a secret scan of the whole history; dependency audits; and zizmor on the workflow files. Third-party actions
are pinned to commit SHAs. Tagged releases publish a signed image with provenance.

In the app: Argon2id password hashing, server-side sessions in an HttpOnly cookie, CSRF and security headers,
rate limits, user AI keys encrypted at rest, no user-supplied AI endpoints (no server-side request forgery),
validated image uploads, and a strict schema between the AI and the database. See [SECURITY.md](SECURITY.md)
for the threat model.

## How it was built

Designed and built by Cao Sơn Tùng Dương, pair-programming with Claude (Anthropic) as a coding assistant.
Every number above comes from a script in `eval/` that you can run yourself.

## License

[MIT](LICENSE)
