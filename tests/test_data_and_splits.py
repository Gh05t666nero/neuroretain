import pandas as pd
from conftest import CUTOFF

from neuroretain.data import load_raw, map_fase_d


def test_load_raw_never_reads_free_text(raw, tmp_path):
    for frame, name in zip(raw, ["Interactions.csv", "Problems.csv", "Skills.csv"], strict=True):
        frame.to_csv(tmp_path / name)
    interactions, problems, _ = load_raw(tmp_path)
    assert "answer_text" not in interactions.columns
    assert "Problem Body" not in problems.columns


def test_cleaning_counts_and_order(raw, pipeline):
    clean, report = pipeline["clean"], pipeline["clean_report"]
    assert report["raw_rows"] == len(raw[0])
    assert report["raw_rows"] - report["after_duplicate_id"] == 5
    assert report["after_duplicate_id"] - report["after_missing_end_time"] == 3
    assert report["after_missing_end_time"] - report["after_missing_score"] == 2
    assert len(clean) == report["after_missing_score"]
    assert report["time_ties"] == 0
    assert "user_id" not in clean.columns and "id" not in clean.columns
    assert clean["student"].nunique() == 38
    for _, group in clean.groupby("student"):
        assert group["end_time"].is_monotonic_increasing
    assert pipeline["items"]["problem_id"].is_unique


def test_every_student_is_in_exactly_one_split(pipeline):
    split = pipeline["split"]
    assert (split.groupby("student")["split"].nunique() == 1).all()
    report, clean = pipeline["split_report"], pipeline["clean"]
    assert len(split) + report["rows_dropped_after_cutoff"] == len(clean)
    assert report["rows_dropped_after_cutoff"] > 0  # siswa yang melintasi batas


def test_no_training_row_from_the_unseen_period(pipeline):
    split, cutoff = pipeline["split"], pd.Timestamp(CUTOFF, tz="UTC")
    in_period = split[split["split"] != "test_future"]
    assert (in_period["end_time"] < cutoff).all()
    first = pipeline["clean"].groupby("student")["end_time"].min()
    future = split.loc[split["split"] == "test_future", "student"].unique()
    assert (first.loc[future] >= cutoff).all()
    assert set(first.index[first >= cutoff]) == set(future)


def test_fase_d_mapping_uses_the_longest_prefix():
    mapped = map_fase_d(["6.EE.A.1", "6.EE.B.5", "7.G.B.4", "8.SP.A.1", "3.MD.B.3"])
    assert list(mapped["elemen"]) == [
        "Bilangan",
        "Aljabar",
        "Pengukuran",
        "Analisis Data dan Peluang",
        "Analisis Data dan Peluang",
    ]
    assert list(mapped["fase"]) == ["D", "D", "D", "E", "A-C"]
