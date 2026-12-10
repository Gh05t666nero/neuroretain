"""Metrik, kalibrasi, dan bootstrap AUC untuk semua model."""

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    f1_score,
    log_loss,
    roc_auc_score,
)

from neuroretain import config

EPS = 1e-6


def expected_calibration_error(y, p, n_bins: int = config.ECE_BINS) -> float:
    """Return the expected calibration error with equal-width probability bins."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    bins = np.minimum((p * n_bins).astype(int), n_bins - 1)
    count = np.bincount(bins, minlength=n_bins)
    gap = np.abs(np.bincount(bins, y, n_bins) - np.bincount(bins, p, n_bins))
    return float(gap.sum() / count.sum())


def fit_temperature(y, p) -> float:
    """Fit a temperature T on validation data so that sigmoid(logit(p) / T) is calibrated."""
    y = np.asarray(y, float)
    logit = np.log(np.clip(p, EPS, 1 - EPS) / (1 - np.clip(p, EPS, 1 - EPS)))
    result = minimize_scalar(
        lambda t: log_loss(y, 1 / (1 + np.exp(-logit / t))), bounds=(0.2, 5.0), method="bounded"
    )
    return float(result.x)


def apply_temperature(p, temperature: float) -> np.ndarray:
    """Rescale probabilities with a fitted temperature."""
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    return 1 / (1 + np.exp(-np.log(p / (1 - p)) / temperature))


def classification_metrics(y, p, threshold: float = 0.5) -> dict[str, float]:
    """Return the full metric set for one model on one set of rows."""
    y, p = np.asarray(y, int), np.clip(np.asarray(p, float), EPS, 1 - EPS)
    predicted = p >= threshold
    majority = max(y.mean(), 1 - y.mean())
    return {
        "n": len(y),
        "auc": roc_auc_score(y, p),
        "log_loss": log_loss(y, p),
        "brier": brier_score_loss(y, p),
        "ece": expected_calibration_error(y, p),
        "accuracy": accuracy_score(y, predicted),
        "majority_accuracy": float(majority),
        "macro_f1": f1_score(y, predicted, average="macro"),
    }


def _weighted_auc(y, p):
    """Return a function mapping row weights to the weighted ROC AUC (ties count half).

    The scores are sorted once, so each call is linear in the number of rows.
    With integer weights it equals the AUC of the rows repeated that many times.
    """
    _, group = np.unique(p, return_inverse=True)
    n_groups = int(group.max()) + 1
    positive = y == 1

    def auc(weight):
        pos = np.bincount(group[positive], weight[positive], n_groups)
        neg = np.bincount(group[~positive], weight[~positive], n_groups)
        below = np.cumsum(neg) - neg
        return float((pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum()))

    return auc


def bootstrap_auc(
    y,
    predictions: dict[str, np.ndarray],
    students,
    n_samples: int = config.BOOTSTRAP_SAMPLES,
    seed: int = config.SEED,
) -> pd.DataFrame:
    """Return student-level bootstrap AUC samples, one column per model.

    Whole students are resampled, so rows of one student stay together, and all
    models are scored on the same resample (paired comparison).
    """
    y = np.asarray(y, int)
    _, student_index = np.unique(np.asarray(students), return_inverse=True)
    n_students = int(student_index.max()) + 1
    scorers = {name: _weighted_auc(y, np.asarray(p)) for name, p in predictions.items()}
    rng = np.random.default_rng(seed)
    samples = []
    for _ in range(n_samples):
        times_drawn = np.bincount(rng.integers(0, n_students, n_students), minlength=n_students)
        weight = times_drawn[student_index].astype(float)
        samples.append({name: scorer(weight) for name, scorer in scorers.items()})
    return pd.DataFrame(samples)
