from __future__ import annotations

import random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from studyflow.domain.calibration import BayesianPace, PaceSample, SpecMovingAverage


def samples(course: str, ratios: list[float], start_seq: int = 0, minutes: float = 45.0) -> list[PaceSample]:
    return [PaceSample(course, r, minutes, start_seq + i) for i, r in enumerate(ratios)]


def test_no_data_gives_a_neutral_factor_with_a_wide_interval() -> None:
    est = BayesianPace().estimate("c1", [])
    assert est.factor == pytest.approx(1.0)
    assert est.low < 0.75 and est.high > 1.3
    assert est.samples == 0


def test_consistent_samples_converge_to_the_true_pace() -> None:
    est = BayesianPace().estimate("c1", samples("c1", [1.5] * 12))
    assert est.factor == pytest.approx(1.5, rel=0.05)
    assert est.low < 1.5 < est.high


def test_one_forgotten_timer_barely_moves_the_estimate() -> None:
    clean = samples("c1", [1.2] * 8)
    spiked = [*clean, PaceSample("c1", 9.0, 45.0, 8)]  # left the timer running for hours
    robust = BayesianPace().estimate("c1", spiked).factor
    naive_mean = sum(s.ratio for s in spiked) / len(spiked)
    assert robust == pytest.approx(1.2, rel=0.1)
    assert naive_mean > 2.0


def test_new_course_starts_from_the_students_overall_pace() -> None:
    others = samples("a", [1.6] * 8) + samples("b", [1.5] * 8, start_seq=8)
    cold = BayesianPace().estimate("new", others)
    assert 1.2 < cold.factor < 1.6
    assert cold.samples == 0


def test_forgetting_follows_a_student_who_speeds_up() -> None:
    history = samples("c1", [1.6] * 10) + samples("c1", [1.0] * 10, start_seq=10)
    est = BayesianPace().estimate("c1", history).factor
    assert est < 1.2


def test_spec_v1_rule_never_speeds_up_a_fast_student() -> None:
    fast = samples("c1", [0.6] * 10)
    assert SpecMovingAverage().estimate("c1", fast).factor == pytest.approx(1.0)
    assert BayesianPace().estimate("c1", fast).factor == pytest.approx(0.6, rel=0.08)


def test_spec_v1_rule_follows_a_slow_student() -> None:
    assert SpecMovingAverage().estimate("c1", samples("c1", [1.5] * 6)).factor == pytest.approx(1.5)


def test_spec_v1_rule_is_thrown_off_by_one_outlier() -> None:
    spiked = [*samples("c1", [1.0] * 4), PaceSample("c1", 9.0, 45.0, 4)]
    assert SpecMovingAverage().estimate("c1", spiked).factor > 2.5


@given(st.lists(st.floats(min_value=0.05, max_value=50, allow_nan=False), min_size=0, max_size=40))
def test_estimate_is_always_finite_positive_and_bounded(ratios: list[float]) -> None:
    est = BayesianPace().estimate("c1", samples("c1", ratios))
    assert 0.25 <= est.factor <= 4.0
    assert est.low <= est.factor <= est.high


def test_bayesian_is_more_accurate_than_spec_in_a_noisy_world() -> None:
    rng = random.Random(7)
    spec_errors, bayes_errors = [], []
    for _ in range(200):
        true = rng.lognormvariate(0, 0.35)
        history = []
        for i in range(8):
            ratio = true * rng.lognormvariate(0, 0.3)
            if rng.random() < 0.05:
                ratio *= 6  # forgotten timer
            history.append(PaceSample("c1", ratio, 45.0, i))
        spec_errors.append(abs(SpecMovingAverage().estimate("c1", history).factor / true - 1))
        bayes_errors.append(abs(BayesianPace().estimate("c1", history).factor / true - 1))
    assert sum(bayes_errors) < 0.75 * sum(spec_errors)
