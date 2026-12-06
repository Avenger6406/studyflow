# Evaluation

Simulations that decide design questions with numbers instead of opinions. They import the same domain code
the app runs, so they test the real planner and estimator, not a copy.

| Script | Question | Results |
|---|---|---|
| `run_calibration.py [students]` | How fast and how robustly does each pace estimator find a student's true pace? | `results/calibration.md` |
| `run_planners.py [semesters]` | Which planner gets students ready for their tests, without long gaps? | `results/planners.md` |
| `import_eval/score.py <provider>` | How well does each provider read syllabi and exam schedules, at what cost? | `import_eval/results/` |
| `regression_gate.py` | Does v2 still beat v1 on a small fixed sample? (CI fails if not) | printed |

```bash
cd backend
uv run python ../eval/run_calibration.py        # 2,000 students per scenario, about a minute
uv run python ../eval/run_planners.py           # 300 semesters, a few minutes on 4 cores
uv run python ../eval/regression_gate.py        # 10 seconds
```

## How the simulated student works

`backend/src/studyflow/domain/simulation.py`. Each student has a hidden true pace per course (log-normal around
their own overall pace), session-to-session noise, a pace that drifts over the semester, missed days and
occasionally a timer left running. Every planner gets the same student, the same daily effort (a random 60 to
100 % of the time they set aside) and the same random seed, so differences come from the planner alone.

A test counts as fully prepared when at least 95 % of the chapters it covers were studied by the day before
it. Results are means with 95 % confidence intervals.

## Limits

These are simulations, not a study with real students: they show how the designs behave under stated
assumptions about students, and the assumptions are in the code for anyone to change. The import benchmark is
synthetic for a different reason: real portal screenshots are copyrighted course material or personal data,
so `score.py --data private` reads them from a git-ignored folder instead.
