"""Pace calibration: how much slower or faster than the baseline a student studies.

A *pace sample* is recorded whenever a known amount of baseline work is finished:
``ratio = actual minutes / baseline minutes of the work done``. A ratio of 1.5
means the student needed 50 % more time than planned.

Two estimators turn samples into a *pace factor* per course:

* :class:`SpecMovingAverage`: the rule from the SWR302 v1 spec (Phase 3),
  kept as a baseline for the experiments.
* :class:`BayesianPace`: the v2 estimator. It works on log-ratios, shrinks
  toward a prior when there is little data (cold start), borrows strength from
  the student's other courses, down-weights outliers (a timer left running
  overnight) and slowly forgets old samples (students speed up during a semester).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

#: Ratios are clamped to this range before anything else. A session 8x longer
#: than planned is almost always a forgotten timer, not information about pace.
RATIO_FLOOR = 0.25
RATIO_CEILING = 4.0


@dataclass(frozen=True, slots=True)
class PaceSample:
    course_id: str
    ratio: float
    baseline_minutes: float
    seq: int  # global order of samples for this student, oldest first


@dataclass(frozen=True, slots=True)
class PaceEstimate:
    factor: float
    low: float
    high: float
    samples: int

    @staticmethod
    def neutral(samples: int = 0) -> PaceEstimate:
        return PaceEstimate(factor=1.0, low=1.0, high=1.0, samples=samples)


class PaceEstimator(Protocol):
    @property
    def name(self) -> str: ...

    def estimate(self, course_id: str, samples: Sequence[PaceSample]) -> PaceEstimate:
        """Estimate the pace factor of one course from all of a student's samples."""
        ...


def _clamp_ratio(ratio: float) -> float:
    if not math.isfinite(ratio) or ratio <= 0:
        return 1.0
    return min(RATIO_CEILING, max(RATIO_FLOOR, ratio))


@dataclass(frozen=True)
class SpecMovingAverage:
    """SWR302 v1, Phase 3, implemented as written.

    "Use the average ratio of the last N sessions. If the average is above the
    threshold, the learning speed factor increases; if it is below, the factor
    decreases gradually toward 1.0."

    Read literally the rule is asymmetric: a fast student never gets a factor
    below 1.0, so their plans stay too long. The experiments show the effect.
    """

    window: int = 5
    threshold: float = 1.1
    relax: float = 0.5  # share of the gap to 1.0 removed per update when below threshold
    name: str = "spec_v1_moving_average"

    def estimate(self, course_id: str, samples: Sequence[PaceSample]) -> PaceEstimate:
        history: list[float] = []
        factor = 1.0
        for sample in sorted((s for s in samples if s.course_id == course_id), key=lambda s: s.seq):
            history.append(sample.ratio if sample.ratio > 0 else 1.0)
            recent = history[-self.window :]
            average = sum(recent) / len(recent)
            factor = average if average > self.threshold else 1.0 + (factor - 1.0) * (1.0 - self.relax)
        return PaceEstimate(factor=factor, low=factor, high=factor, samples=len(history))


@dataclass(frozen=True)
class BayesianPace:
    """Robust hierarchical Bayesian estimate of a log-normal pace factor.

    Model: ``log ratio ~ Normal(log f_course, sigma^2 / w)`` with
    ``log f_course ~ Normal(m_student, tau_course^2)`` and the student level
    ``m_student ~ Normal(0, tau_student^2)`` estimated from the student's *other*
    courses (leave-one-out, so a course's own data is not counted twice).

    * ``sigma``: day-to-day noise of one 45-minute session on the log scale.
    * ``tau_course``: how much a course can differ from the student's overall pace.
    * ``forgetting``: weight multiplier per newer sample (0.92 keeps ~12 recent samples in focus).
    * ``huber_k``: residuals beyond ``k`` standard deviations get proportionally less weight.
    """

    sigma: float = 0.35
    tau_course: float = 0.35
    tau_student: float = 0.45
    forgetting: float = 0.92
    huber_k: float = 1.5
    reference_minutes: float = 45.0
    max_weight: float = 2.0
    iterations: int = 4
    z_interval: float = 1.2816  # 80 % interval
    name: str = "v2_bayesian_robust"

    def estimate(self, course_id: str, samples: Sequence[PaceSample]) -> PaceEstimate:
        own = [s for s in samples if s.course_id == course_id]
        others = [s for s in samples if s.course_id != course_id]

        student_mean, student_var = self._posterior(others, 0.0, self.tau_student**2)
        mean, var = self._posterior(own, student_mean, self.tau_course**2 + student_var)

        spread = self.z_interval * math.sqrt(var)
        return PaceEstimate(
            factor=math.exp(mean),
            low=math.exp(mean - spread),
            high=math.exp(mean + spread),
            samples=len(own),
        )

    def _posterior(
        self, samples: Sequence[PaceSample], prior_mean: float, prior_var: float
    ) -> tuple[float, float]:
        if not samples:
            return prior_mean, prior_var
        # Age = number of newer samples of the same course, so a course studied early in the
        # term is not forgotten just because other courses were studied since.
        newest: dict[str, int] = {}
        ranked = sorted(samples, key=lambda s: s.seq)
        ages: list[int] = []
        for sample in reversed(ranked):
            ages.append(newest.get(sample.course_id, 0))
            newest[sample.course_id] = newest.get(sample.course_id, 0) + 1
        ages.reverse()
        xs = [math.log(_clamp_ratio(s.ratio)) for s in ranked]
        base_weights = [
            min(self.max_weight, max(0.1, s.baseline_minutes / self.reference_minutes)) * self.forgetting**age
            for s, age in zip(ranked, ages, strict=True)
        ]
        mean = prior_mean
        precision = 1.0 / prior_var
        for _ in range(self.iterations):
            weighted_sum = prior_mean / prior_var
            precision = 1.0 / prior_var
            for x, w in zip(xs, base_weights, strict=True):
                z = abs(x - mean) / self.sigma
                huber = 1.0 if z <= self.huber_k else self.huber_k / z
                effective = w * huber / self.sigma**2
                weighted_sum += effective * x
                precision += effective
            mean = weighted_sum / precision
        return mean, 1.0 / precision


def estimate_all(
    estimator: PaceEstimator, course_ids: Sequence[str], samples: Sequence[PaceSample]
) -> dict[str, PaceEstimate]:
    return {cid: estimator.estimate(cid, samples) for cid in course_ids}
