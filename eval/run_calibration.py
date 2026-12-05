"""Experiment 1: how well do pace estimators recover a student's true pace?

Each simulated student has a true pace factor for a course. They log 20 study
sessions; each ratio = true pace x noise (log-normal), sometimes with a
forgotten timer (x5-8) or a drifting pace. After k sessions we compare each
estimator's factor with the truth.

    cd backend && uv run python ../eval/run_calibration.py
"""

from __future__ import annotations

import json
import math
import random
import statistics
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from studyflow.domain.calibration import BayesianPace, PaceEstimate, PaceSample, SpecMovingAverage

OUT = Path(__file__).parent / "results"
CHECKPOINTS = [1, 3, 5, 10, 20]
SESSIONS = 20
N = int(sys.argv[1]) if len(sys.argv) > 1 else 2000


@dataclass(frozen=True)
class MovingAverage:
    """Plain symmetric average of the last N ratios (the spec without its threshold rule)."""

    window: int = 5
    name: str = "moving_average_5"

    def estimate(self, course_id: str, samples: Sequence[PaceSample]) -> PaceEstimate:
        mine = [s.ratio for s in sorted(samples, key=lambda s: s.seq) if s.course_id == course_id][-self.window :]
        return PaceEstimate.neutral() if not mine else PaceEstimate(statistics.fmean(mine), 0, 0, len(mine))


ESTIMATORS: dict[str, object] = {
    "v1 spec rule (avg of 5 + threshold)": SpecMovingAverage(),
    "moving average of 5": MovingAverage(),
    "v2 Bayesian (robust, hierarchical, forgetting)": BayesianPace(),
    "  ablation: no outlier handling": BayesianPace(huber_k=1e9),
    "  ablation: no hierarchy (prior = 1.0)": BayesianPace(tau_student=1e-6),
    "  ablation: no forgetting": BayesianPace(forgetting=1.0),
}


def scenario(name: str, rng: random.Random) -> tuple[list[PaceSample], list[float]]:
    """Returns the student's samples (other courses first, then the target course) and the true
    pace of the target course at each of its sessions."""
    student = rng.lognormvariate(0, 0.25)
    true = student * rng.lognormvariate(0, 0.3)
    samples: list[PaceSample] = []
    seq = 0
    if name == "cold start (3 other courses known)":
        for other in ("a", "b", "c"):
            pace = student * rng.lognormvariate(0, 0.3)
            for _ in range(6):
                samples.append(PaceSample(other, pace * rng.lognormvariate(0, 0.3), 45, seq))
                seq += 1
    truths = []
    for i in range(SESSIONS):
        now = true * (1 - 0.3 * i / (SESSIONS - 1)) if name == "drift (30 % faster by the end)" else true
        ratio = now * rng.lognormvariate(0, 0.3)
        if name == "outliers (5 % forgotten timers)" and rng.random() < 0.05:
            ratio *= rng.uniform(5, 8)
        samples.append(PaceSample("target", ratio, 45, seq))
        seq += 1
        truths.append(now)
    return samples, truths


SCENARIOS = ["clean", "outliers (5 % forgotten timers)", "drift (30 % faster by the end)",
             "cold start (3 other courses known)"]


def run() -> dict[str, dict[str, dict[int, float]]]:
    results: dict[str, dict[str, dict[int, float]]] = {}
    for scen in SCENARIOS:
        rng = random.Random(20261206)
        errors: dict[str, dict[int, list[float]]] = {name: {k: [] for k in [0, *CHECKPOINTS]} for name in ESTIMATORS}
        for _ in range(N):
            samples, truths = scenario(scen, rng)
            others = [s for s in samples if s.course_id != "target"]
            target = [s for s in samples if s.course_id == "target"]
            for k in [0, *CHECKPOINTS]:
                visible = others + target[:k]
                truth = truths[max(0, k - 1)] if k else truths[0]
                for name, est in ESTIMATORS.items():
                    factor = est.estimate("target", visible).factor  # type: ignore[attr-defined]
                    errors[name][k].append(abs(math.log(factor / truth)))
        # Report the typical error as a percentage: exp(mean |log error|) - 1.
        results[scen] = {name: {k: round(100 * (math.exp(statistics.fmean(v)) - 1), 1) for k, v in per.items()}
                         for name, per in errors.items()}
    return results


def write(results: dict[str, dict[str, dict[int, float]]]) -> None:
    OUT.mkdir(exist_ok=True)
    (OUT / "calibration.json").write_text(json.dumps(results, indent=2))
    lines = ["# Experiment 1: pace calibration", "",
             f"{N} simulated students per scenario, 20 sessions each. Cells show the typical estimation error "
             "(geometric mean of |estimate / truth - 1|) after *k* sessions of the course. Lower is better.", ""]
    for scen, per in results.items():
        lines += [f"### {scen}", "", "| estimator | k=0 | " + " | ".join(f"k={k}" for k in CHECKPOINTS) + " |",
                  "|---|---:|" + "---:|" * len(CHECKPOINTS)]
        for name, row in per.items():
            cells = [f"{row[k]:.1f} %" for k in [0, *CHECKPOINTS]]
            lines.append(f"| {name.strip()} | " + " | ".join(cells) + " |")
        lines.append("")
    (OUT / "calibration.md").write_text("\n".join(lines))
    chart(results)


def chart(results: dict[str, dict[str, dict[int, float]]]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    shown = ["v1 spec rule (avg of 5 + threshold)", "moving average of 5",
             "v2 Bayesian (robust, hierarchical, forgetting)"]
    colors = {shown[0]: "#9CA3AF", shown[1]: "#F59E0B", shown[2]: "#4F46E5"}
    fig, axes = plt.subplots(1, 4, figsize=(15, 3.6), sharey=True)
    for ax, (scen, per) in zip(axes, results.items(), strict=True):
        xs = [0, *CHECKPOINTS]
        for name in shown:
            ax.plot(xs, [per[name][k] for k in xs], marker="o", lw=2, color=colors[name],
                    label=name.split(" (")[0])
        ax.set_title(scen, fontsize=10)
        ax.set_xlabel("sessions logged")
        ax.grid(alpha=0.25)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("typical error (%)")
    axes[0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "calibration.png", dpi=160)


if __name__ == "__main__":
    out = run()
    write(out)
    print((OUT / "calibration.md").read_text())
