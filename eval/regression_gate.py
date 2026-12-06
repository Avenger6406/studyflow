"""CI gate: on a small fixed sample, v2 must still beat the v1 design it replaces.

This is a tripwire, not the benchmark (run_planners.py and run_calibration.py are). It fails the
build when a change to the planner or the pace estimator quietly undoes the improvement. Seeds are
fixed, so a failure is reproducible on any machine.

    cd backend && uv run python ../eval/regression_gate.py
"""

from __future__ import annotations

import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import run_calibration  # noqa: E402
from run_planners import one_semester  # noqa: E402

SEMESTERS = 40
STUDENTS = 300
V1 = "v1 spec (pressures + avg-of-5)"
V2 = "v2 (pace planner + Bayesian)"
V1_PACE = "v1 spec rule (avg of 5 + threshold)"
V2_PACE = "v2 Bayesian (robust, hierarchical, forgetting)"


def main() -> int:
    runs = [one_semester(seed) for seed in range(1, SEMESTERS + 1)]

    def mean(label: str, metric: str) -> float:
        return statistics.fmean(r[label][metric] for r in runs)

    run_calibration.N = STUDENTS
    errors = run_calibration.run()

    checks = [
        (
            "tests fully prepared",
            mean(V2, "exams_fully_ready"),
            mean(V1, "exams_fully_ready"),
            mean(V2, "exams_fully_ready") >= mean(V1, "exams_fully_ready") + 0.05,
        ),
        (
            "weakest course at its final",
            mean(V2, "worst_final"),
            mean(V1, "worst_final"),
            mean(V2, "worst_final") >= mean(V1, "worst_final"),
        ),
        (
            "longest break before an exam (days)",
            mean(V2, "longest_gap_days"),
            mean(V1, "longest_gap_days"),
            mean(V2, "longest_gap_days") <= mean(V1, "longest_gap_days"),
        ),
    ]
    for scenario in ("clean", "outliers (5 % forgotten timers)"):
        v2, v1 = errors[scenario][V2_PACE][10], errors[scenario][V1_PACE][10]
        checks.append((f"pace error after 10 sessions, {scenario} (%)", v2, v1, v2 < v1))

    failed = 0
    for name, ours, theirs, ok in checks:
        print(f"{'ok  ' if ok else 'FAIL'} {name}: v2 {ours:.3f} vs v1 {theirs:.3f}")
        failed += not ok
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
