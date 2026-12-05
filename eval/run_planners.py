"""Experiment 2: does the planner get students ready for their exams?

Hundreds of random FPT-like semesters. In each, a simulated student with a
hidden pace per course, noise, missed days and forgotten timers follows one
planner. To compare planners fairly every student puts in the same *effort*
(a random 60-100 % of their available time each day) and simply works through
the plan in order: planners differ only in what they ask the student to study.

    cd backend && uv run python ../eval/run_planners.py [semesters]
"""

from __future__ import annotations

import json
import random
import sys
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from common import Scenario, initial_load, mean_ci, plan_edf, plan_equal, random_semester  # noqa: E402

from studyflow.domain.calibration import BayesianPace, SpecMovingAverage  # noqa: E402
from studyflow.domain.planner import default_coverage, plan_day  # noqa: E402
from studyflow.domain.planner_v1 import plan_day_v1  # noqa: E402
from studyflow.domain.simulation import StudentModel, deadline_misses, lognormal_paces, simulate  # noqa: E402
from studyflow.domain.types import EventKind  # noqa: E402

OUT = Path(__file__).parent / "results"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 300


@dataclass(frozen=True)
class Variant:
    label: str
    planner: Callable[..., object]
    estimator: object


VARIANTS = [
    Variant("Fixed timetable (equal split)", plan_equal, BayesianPace()),
    Variant("Earliest deadline first", plan_edf, BayesianPace()),
    Variant("v1 spec (pressures + avg-of-5)", plan_day_v1, SpecMovingAverage()),
    Variant("v2 planner + v1 estimator", plan_day, SpecMovingAverage()),
    Variant("v2 (pace planner + Bayesian)", plan_day, BayesianPace()),
]


def one_semester(seed: int) -> dict[str, dict[str, float]]:
    rng = random.Random(seed)
    scenario: Scenario = random_semester(rng)
    paces = lognormal_paces(rng, [c.id for c in scenario.courses], sigma=0.3)
    student = StudentModel(true_pace=paces, noise_sigma=0.3, missed_day_rate=0.08, forgot_timer_rate=0.02,
                           drift=rng.uniform(-0.25, 0.1), daily_effort=(0.6, 1.0))
    total = sum(c.baseline_minutes for c in scenario.chapters)
    out: dict[str, dict[str, float]] = {}
    for variant in VARIANTS:
        result = simulate(semester=scenario.semester, courses=scenario.courses, chapters=scenario.chapters,
                          events=scenario.events, capacity=scenario.capacity, student=student,
                          planner=variant.planner, estimator=variant.estimator,  # type: ignore[arg-type]
                          rng=random.Random(seed * 7 + 1), record_state=True)
        misses = deadline_misses(result, scenario.chapters, scenario.events, scenario.semester,
                                 lambda e, n: default_coverage(e, n, scenario.semester))
        required = sum(req for _, _, req in misses)
        open_total = sum(o for _, o, _ in misses)
        ready = [1 - o / r for _, o, r in misses if r > 0]
        finals = [1 - o / r for e, o, r in misses if e.kind is EventKind.FINAL_EXAM and r > 0]
        small_tests = [1 - o / r for e, o, r in misses if e.kind is EventKind.PROGRESS_TEST and r > 0]
        two_weeks = scenario.semester.end - timedelta(days=13)
        left = result.remaining_on.get(two_weeks, {})
        longest_gap = _longest_gap(result, scenario)
        out[variant.label] = {
            "readiness": 1 - open_total / required if required else 1.0,
            "exams_fully_ready": sum(r >= 0.95 for r in ready) / len(ready) if ready else 1.0,
            "progress_tests_ready": sum(r >= 0.95 for r in small_tests) / len(small_tests) if small_tests else 1.0,
            "worst_final": min(finals) if finals else 1.0,
            "backlog_last_2_weeks": sum(left.values()) / total if total else 0.0,
            "longest_gap_days": float(longest_gap),
            "initial_load": initial_load(scenario),
            "slow_student": float(max(paces.values()) > 1.3),
        }
    return out


def _longest_gap(result, scenario: Scenario) -> int:  # type: ignore[no-untyped-def]
    """Longest run of study days on which a course with open work and a pending exam got no study."""
    studied: dict[object, set[str]] = {}
    for x in result.sessions:
        studied.setdefault(x.day, set()).add(x.course_id)
    chapters_of: dict[str, list[str]] = {}
    for c in scenario.chapters:
        chapters_of.setdefault(c.course_id, []).append(c.id)
    worst = 0
    for course in scenario.courses:
        gap = 0
        exams = sorted(e.due for e in scenario.events if e.course_id == course.id and e.is_milestone)
        for day in sorted(studied):
            remaining = result.remaining_on.get(day, {})
            open_work = sum(remaining.get(cid, 0.0) for cid in chapters_of[course.id]) > 0.5
            pending = any(d >= day for d in exams)
            if not (open_work and pending):
                gap = 0
                continue
            gap = 0 if course.id in studied[day] else gap + 1
            worst = max(worst, gap)
    return worst


def main() -> None:
    with ProcessPoolExecutor() as pool:
        runs = list(pool.map(one_semester, range(1, N + 1), chunksize=4))
    metrics = ["readiness", "exams_fully_ready", "progress_tests_ready", "worst_final", "backlog_last_2_weeks",
               "longest_gap_days"]
    summary: dict[str, dict[str, tuple[float, float]]] = {}
    for variant in VARIANTS:
        summary[variant.label] = {m: mean_ci([r[variant.label][m] for r in runs]) for m in metrics}
    slow = [r for r in runs if r[VARIANTS[0].label]["slow_student"]]
    slow_summary = {v.label: mean_ci([r[v.label]["worst_final"] for r in slow]) for v in VARIANTS}
    OUT.mkdir(exist_ok=True)
    (OUT / "planners.json").write_text(json.dumps({"n": N, "summary": summary, "slow_students": len(slow),
                                                   "slow_worst_final": slow_summary}, indent=2))
    names = {
        "readiness": "Exam material ready on time",
        "exams_fully_ready": "Tests and exams fully prepared",
        "progress_tests_ready": "Progress tests fully prepared",
        "worst_final": "Worst course at its final exam",
        "backlog_last_2_weeks": "Work left for the last 2 weeks",
        "longest_gap_days": "Longest gap in a course before its exam",
    }
    lines = ["# Experiment 2: planners", "",
             f"{N} random semesters (4-6 courses, progress tests, practical and final exams). Same student, same "
             "effort, same random seed for every planner. Mean with 95 % confidence interval. Higher is better, "
             "except the last two columns. The gap counts study days on which a course with open work and an "
             "upcoming test got no study at all (spaced practice needs it to stay low).", "",
             "| planner | " + " | ".join(names[m] for m in metrics) + " |",
             "|---|" + "---:|" * len(metrics)]
    for label, row in summary.items():
        cells = [f"{row[m][0]:.1f} days ± {row[m][1]:.1f}" if m == "longest_gap_days"
                 else f"{100 * row[m][0]:.1f} % ± {100 * row[m][1]:.1f}" for m in metrics]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines += ["", f"Students slower than the syllabus in at least one course (pace > 1.3): {len(slow)} of {N}. "
              "Worst course at its final exam for them:", ""]
    for label, (mean, ci) in slow_summary.items():
        lines.append(f"- {label}: {100 * mean:.1f} % ± {100 * ci:.1f}")
    (OUT / "planners.md").write_text("\n".join(lines) + "\n")
    chart(summary, names)
    print((OUT / "planners.md").read_text())


def chart(summary: dict[str, dict[str, tuple[float, float]]], names: dict[str, str]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    metrics = ["exams_fully_ready", "progress_tests_ready", "worst_final"]
    labels = list(summary)
    colors = ["#CBD5E1", "#94A3B8", "#64748B", "#A5B4FC", "#4F46E5"]
    fig, ax = plt.subplots(figsize=(10, 3.8))
    width = 0.16
    for i, label in enumerate(labels):
        xs = [m + (i - 2) * width for m in range(len(metrics))]
        means = [100 * summary[label][m][0] for m in metrics]
        errs = [100 * summary[label][m][1] for m in metrics]
        ax.bar(xs, means, width, yerr=errs, color=colors[i], label=label, capsize=2)
    ax.set_xticks(range(len(metrics)), [names[m] for m in metrics])
    ax.set_ylabel("%")
    ax.set_ylim(0, 105)
    ax.legend(frameon=False, fontsize=8, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0))
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT / "planners.png", dpi=160)


if __name__ == "__main__":
    main()
