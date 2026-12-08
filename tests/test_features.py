import numpy as np
import pandas as pd
import pytest
from conftest import make_raw, run_pipeline

from neuroretain import config
from neuroretain.features import (
    ROW_FEATURES,
    Encoding,
    build_feature_table,
    count_bucket,
    encode_student,
    fit_encoding,
    tabular_columns,
)

HOUR = 3600.0
F = {name: i for i, name in enumerate(ROW_FEATURES)}


def tiny_encoding() -> Encoding:
    """Three items: item 1 -> skill 1, item 2 -> skill 2, item 3 -> skills 1 and 2."""
    return Encoding(
        problem_ids=np.array([10, 20, 30]),
        skill_ids=np.array([1, 2]),
        item_skills=np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0], [1, 2, 0]], dtype=np.int16),
        item_difficulty=np.zeros(4),
        item_unseen=np.zeros(4, dtype=np.float32),
        skill_difficulty=np.zeros(3),
        global_mean=0.5,
    )


def test_hand_computed_counters_and_gaps():
    #        item: 1     2      1        3 (skill 1+2)      3
    time = np.array([0, 60, 120, 120 + 30 * HOUR, 120 + 30 * HOUR + 300])
    item = np.array([1, 2, 1, 3, 3])
    correct = np.array([1, 0, 1, 0, 1])
    hint = np.array([0, 2, 0, 5, 0])
    saw = np.array([0, 1, 0, 0, 0])
    out = encode_student(time, item, correct, hint, saw, tiny_encoding())

    assert list(out[:, F["session_gap"]]) == [0, 1, 1, 3, 1]  # 30 jam -> ember 1-3 hari
    # baris 3: sesi baru, acuan = waktunya sendiri; skill 1 terakhir di t=120 -> 30 jam
    # baris 4: sesi sama, acuan = akhir baris 3; skill dilatih tepat saat itu -> jeda 0
    assert list(out[:, F["skill_gap"]]) == [0, 0, 1, 3, 1]
    assert list(out[:, F["skill_attempts"]]) == [0, 0, 1, 1.5, 2.5]  # rata-rata atas skill soal
    assert list(out[:, F["skill_correct"]]) == [0, 0, 1, 1.0, 1.0]
    assert list(out[:, F["total_attempts"]]) == [0, 1, 2, 3, 4]
    assert list(out[:, F["total_correct"]]) == [0, 1, 1, 2, 2]
    assert list(out[:, F["prev_hint"]]) == [0, 0, 2, 0, config.MAX_HINT_COUNT]
    assert list(out[:, F["prev_saw_answer"]]) == [0, 0, 1, 0, 0]
    assert list(out[:, F["skill_gap_strict"]]) == [
        0,
        0,
        1,
        1,
        1,
    ]  # acuan selalu akhir baris sebelumnya
    assert np.isnan(out[0, F["recent5"]]) and out[4, F["recent5"]] == 0.5


def test_features_ignore_the_target_outcome_and_the_future():
    rng = np.random.default_rng(1)
    n = 60
    time = np.cumsum(rng.choice([30, 400, 9 * HOUR, 50 * HOUR], n))
    item = rng.integers(1, 4, n)
    correct, hint, saw = rng.integers(0, 2, n), rng.integers(0, 4, n), rng.integers(0, 2, n)
    base = encode_student(time, item, correct, hint, saw, tiny_encoding())
    for t in (0, 7, 31, n - 1):
        c2, h2, s2, t2 = correct.copy(), hint.copy(), saw.copy(), time.copy()
        c2[t:], h2[t:], s2[t:] = 1 - c2[t:], 3 - h2[t:], 1 - s2[t:]
        t2[t + 1 :] += 1e6  # hanya waktu SETELAH t; ember kasar jeda menuju t sah dipakai
        changed = encode_student(t2, item, c2, h2, s2, tiny_encoding())
        np.testing.assert_array_equal(base[: t + 1], changed[: t + 1])


def test_time_on_task_within_a_session_does_not_move_the_gap_features():
    time = np.array([0.0, 100, 200, 300, 400])
    item = np.array([1, 2, 1, 2, 1])
    zeros = np.zeros(5, dtype=int)
    base = encode_student(time, item, zeros, zeros, zeros, tiny_encoding())
    slow = time.copy()
    slow[2:] += 5 * HOUR  # soal ke-2 butuh 5 jam: masih sesi yang sama
    shifted = encode_student(slow, item, zeros, zeros, zeros, tiny_encoding())
    for name in ("session_gap", "skill_gap"):
        assert base[2, F[name]] == shifted[2, F[name]]


def test_statistics_ignore_held_out_labels_through_the_whole_pipeline(raw, pipeline):
    interactions, problems, skills = (frame.copy() for frame in raw)
    # ID samaran = permutasi ber-seed atas user_id terurut (lihat clean_interactions)
    usable = interactions.dropna(subset=["end_time", "discrete_score"])
    users = np.sort(usable["user_id"].unique())
    pseudonym = dict(
        zip(users, np.random.default_rng(config.SEED).permutation(len(users)), strict=True)
    )
    table = pipeline["table"]
    train_students = set(table.loc[table["split"] == "train", "student"])
    held_out = ~interactions["user_id"].map(pseudonym).isin(train_students)
    assert 0 < held_out.sum() < len(interactions)
    interactions.loc[held_out, "discrete_score"] = 1 - interactions.loc[held_out, "discrete_score"]
    interactions.loc[held_out, "hint_count"] = 3
    changed = run_pipeline((interactions, problems, skills))
    for name, values in pipeline["encoding"].to_arrays().items():
        np.testing.assert_array_equal(values, changed["encoding"].to_arrays()[name])
    train = table["split"] == "train"
    pd.testing.assert_frame_equal(table[train], changed["table"][train])
    assert not table[~train]["correct"].equals(changed["table"][~train]["correct"])


def test_saved_encoding_matches_a_train_only_refit_on_the_real_data():
    if not (config.PROCESSED_DIR / "encoding.npz").exists():
        pytest.skip("data olahan tidak ada di mesin ini")
    table = pd.read_parquet(
        config.PROCESSED_DIR / "features.parquet", columns=["split", "problem_id", "correct"]
    )
    refit = fit_encoding(
        table[table["split"] == "train"],
        pd.read_parquet(config.INTERIM_DIR / "items.parquet"),
        pd.read_parquet(config.INTERIM_DIR / "item_skills.parquet"),
    )
    saved = np.load(config.PROCESSED_DIR / "encoding.npz")
    for name, values in refit.to_arrays().items():
        np.testing.assert_array_equal(values, saved[name])


def test_strict_skill_gap_never_uses_the_target_end_time():
    time = np.array([0.0, 100, 200, 300])
    item = np.array([1, 2, 1, 1])
    zeros = np.zeros(4, dtype=int)
    base = encode_student(time, item, zeros, zeros, zeros, tiny_encoding())
    late = time.copy()
    late[3] += 40 * HOUR  # soal terakhir baru selesai 40 jam kemudian
    moved = encode_student(late, item, zeros, zeros, zeros, tiny_encoding())
    assert base[3, F["skill_gap_strict"]] == moved[3, F["skill_gap_strict"]]
    assert base[3, F["skill_gap"]] != moved[3, F["skill_gap"]]  # sisa rembesan yang diketahui


def test_unseen_items_fall_back_to_their_skill_difficulty(pipeline):
    enc = pipeline["encoding"]
    train_items = set(pipeline["split"].query("split == 'train'")["problem_id"])
    for problem_id in (18, 19, 20):  # hanya dikerjakan siswa periode tak terlihat
        assert problem_id not in train_items
        i = int(np.flatnonzero(enc.problem_ids == problem_id)[0]) + 1
        assert enc.item_unseen[i] == 1
        skills = enc.item_skills[i][enc.item_skills[i] > 0]
        np.testing.assert_allclose(enc.item_difficulty[i], enc.skill_difficulty[skills].mean())
    assert pipeline["table"].query("split == 'train'")["item_unseen"].sum() == 0


def test_table_is_complete_and_never_exposes_target_outcomes(pipeline):
    table = pipeline["table"]
    assert not table[[*ROW_FEATURES, "item_difficulty", "skill_difficulty"]].isna().any().any()
    assert (table.groupby("student")["position"].diff().dropna() == 1).all()
    first = table[table["position"] == 0]
    assert (first["session_gap"] == 0).all() and (first["total_attempts"] == 0).all()
    model_inputs = set(tabular_columns("time"))
    assert not model_inputs & {
        "correct",
        "hint_count",
        "saw_answer",
        "leaky_gap_seconds",
        "end_time",
    }


def test_changing_held_out_outcomes_leaves_training_features_unchanged(pipeline):
    split = pipeline["split"].copy()
    other = split["split"] != "train"
    split.loc[other, "correct"] = 1 - split.loc[other, "correct"]
    split.loc[other, "hint_count"] = 3
    split.loc[other, "saw_answer"] = True
    encoding = fit_encoding(split[~other], pipeline["items"], pipeline["item_skills"])
    changed = build_feature_table(split, encoding)
    train = pipeline["table"]["split"] == "train"
    pd.testing.assert_frame_equal(pipeline["table"][train], changed[train])


def test_sequences_shift_history_by_one_step(pipeline):
    seq, table, enc = pipeline["sequences"], pipeline["table"], pipeline["encoding"]
    assert set(seq["split"]) == set(config.SPLITS)
    rows = seq["row"]
    assert (rows >= 0).sum() == len(table) == int(seq["weight"].sum())
    assert sorted(rows[rows >= 0]) == list(range(len(table)))
    np.testing.assert_array_equal(seq["y"][rows >= 0], table["correct"].to_numpy()[rows[rows >= 0]])
    assert not seq["h_inter"][:, 0].any() and not seq["h_num"][:, 0].any()
    for s in (0, 5, len(rows) - 1):
        length = int((rows[s] >= 0).sum())
        prev = table.iloc[rows[s, : length - 1]]
        skills = enc.item_skills[prev["item"].to_numpy()]
        expected = np.where(
            skills > 0, skills + enc.n_skills * prev["correct"].to_numpy()[:, None], 0
        )
        np.testing.assert_array_equal(seq["h_inter"][s, 1:length], expected)
        np.testing.assert_array_equal(seq["h_gap"][s, 1:length], prev["session_gap"])
        np.testing.assert_allclose(seq["h_num"][s, 1:length, 3], prev["saw_answer"])
        now = table.iloc[rows[s, :length]]
        np.testing.assert_array_equal(seq["q_cat"][s, :length, 1], now["skill_gap"])
        np.testing.assert_array_equal(seq["q_skills"][s, :length], enc.item_skills[now["item"]])


def test_every_history_array_is_the_previous_step_for_all_students(pipeline):
    seq, enc = pipeline["sequences"], pipeline["encoding"]
    valid = seq["weight"][:, 1:] > 0
    previous_y = seq["y"][:, :-1].astype(int)
    np.testing.assert_array_equal(seq["h_num"][:, 1:, :2][valid], seq["q_num"][:, :-1][valid])
    np.testing.assert_array_equal(seq["h_gap"][:, 1:][valid], seq["q_cat"][:, :-1, 0][valid])
    expected_item = seq["q_item"][:, :-1] + (enc.n_items + 1) * previous_y
    np.testing.assert_array_equal(seq["h_item"][:, 1:][valid], expected_item[valid])
    skills = seq["q_skills"][:, :-1]
    expected = np.where(skills > 0, skills + enc.n_skills * previous_y[..., None], 0)
    np.testing.assert_array_equal(seq["h_inter"][:, 1:][valid], expected[valid])
    for name in ("h_inter", "h_num", "h_gap", "h_item"):
        assert not seq[name][:, 0].any()


def test_count_bucket():
    assert list(count_bucket([0, 1, 2, 3, 7, 1000])) == [0, 1, 1, 2, 3, config.MAX_COUNT_BUCKET]


def test_pipeline_is_deterministic():
    a, b = run_pipeline(make_raw(3)), run_pipeline(make_raw(3))
    pd.testing.assert_frame_equal(a["table"], b["table"])
    assert build_feature_table(a["split"], a["encoding"]).equals(a["table"])
