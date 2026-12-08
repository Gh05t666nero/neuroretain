import numpy as np
from sklearn.metrics import roc_auc_score

from neuroretain.evaluate import (
    apply_temperature,
    bootstrap_auc,
    choose_threshold,
    classification_metrics,
    expected_calibration_error,
    fit_temperature,
    interval,
)


def test_calibration_error_is_zero_for_calibrated_and_large_for_overconfident():
    rng = np.random.default_rng(0)
    p = rng.random(200_000)
    y = rng.random(200_000) < p
    assert expected_calibration_error(y, p) < 0.01
    assert expected_calibration_error(y, np.where(p > 0.5, 0.99, 0.01)) > 0.2


def test_temperature_scaling_recovers_a_known_distortion():
    rng = np.random.default_rng(1)
    logit = rng.normal(0, 2, 100_000)
    y = rng.random(100_000) < 1 / (1 + np.exp(-logit))
    overconfident = 1 / (1 + np.exp(-2.0 * logit))
    temperature = fit_temperature(y, overconfident)
    assert abs(temperature - 2.0) < 0.1
    fixed = apply_temperature(overconfident, temperature)
    assert expected_calibration_error(y, fixed) < expected_calibration_error(y, overconfident)
    assert roc_auc_score(y, fixed) == roc_auc_score(y, overconfident)  # urutan tidak berubah


def test_metrics_flag_a_leaked_label_and_stay_at_chance_for_noise():
    rng = np.random.default_rng(2)
    y = rng.integers(0, 2, 20_000)
    assert abs(classification_metrics(y, rng.random(20_000))["auc"] - 0.5) < 0.02
    leaked = classification_metrics(y, y * 0.9 + 0.05)
    assert leaked["auc"] == 1.0 and leaked["accuracy"] == 1.0
    assert 0.2 <= choose_threshold(y, y * 0.4 + 0.3) <= 0.8


def test_bootstrap_resamples_whole_students_and_pairs_the_models():
    rng = np.random.default_rng(3)
    students = np.repeat(np.arange(200), 30)
    y = rng.integers(0, 2, len(students))
    good = np.clip(y * 0.3 + rng.random(len(y)) * 0.7, 0, 1)
    samples = bootstrap_auc(y, {"good": good, "noise": rng.random(len(y))}, students, n_samples=200)
    assert samples.shape == (200, 2)
    low, high = interval(samples["good"])
    assert low < roc_auc_score(y, good) < high
    assert interval(samples["good"] - samples["noise"])[0] > 0


def test_weighted_auc_equals_sklearn_on_repeated_rows_with_ties():
    from neuroretain.evaluate import _weighted_auc

    rng = np.random.default_rng(4)
    y = rng.integers(0, 2, 5000)
    p = np.round(np.clip(y * 0.2 + rng.random(5000) * 0.8, 0, 1), 1)  # banyak nilai kembar
    weight = rng.integers(0, 4, 5000)
    repeated = np.repeat(np.arange(5000), weight)
    expected = roc_auc_score(y[repeated], p[repeated])
    assert abs(_weighted_auc(y, p)(weight.astype(float)) - expected) < 1e-12
