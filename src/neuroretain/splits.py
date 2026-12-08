"""Pembagian data: per siswa, ditambah satu periode yang tidak dilihat saat latih."""

import numpy as np
import pandas as pd


def split_interactions(
    interactions: pd.DataFrame, cutoff: str, fractions: dict[str, float], seed: int
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Assign every student to exactly one split and drop out-of-scope rows.

    Students whose first interaction is on or after ``cutoff`` form
    ``test_future``. The others are shuffled into train/val/test by
    ``fractions``; their rows on or after the cutoff are dropped so that
    nothing from the unseen period reaches training or validation.
    """
    cutoff_time = pd.Timestamp(cutoff, tz="UTC")
    first_seen = interactions.groupby("student")["end_time"].min()
    future = first_seen.index[first_seen >= cutoff_time]
    earlier = np.sort(first_seen.index[first_seen < cutoff_time].to_numpy())
    earlier = np.random.default_rng(seed).permutation(earlier)

    n_train = round(fractions["train"] * len(earlier))
    n_val = round(fractions["val"] * len(earlier))
    split_of = pd.Series("test", index=earlier)
    split_of.iloc[:n_train] = "train"
    split_of.iloc[n_train : n_train + n_val] = "val"
    split_of = pd.concat([split_of, pd.Series("test_future", index=future)])

    out = interactions.assign(split=interactions["student"].map(split_of))
    out_of_scope = (out["split"] != "test_future") & (out["end_time"] >= cutoff_time)
    report = {"rows_dropped_after_cutoff": int(out_of_scope.sum())}
    out = out[~out_of_scope].reset_index(drop=True)
    for name, group in out.groupby("split"):
        report[f"{name}_students"] = int(group["student"].nunique())
        report[f"{name}_rows"] = len(group)
    return out, report
