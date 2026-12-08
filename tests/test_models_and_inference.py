import json
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from neuroretain import config
from neuroretain.export import export_model, load_networks, onnx_difference
from neuroretain.inference import Predictor
from neuroretain.models import build_networks
from neuroretain.train import network_inputs, train_run

FAST = {"hidden": 16, "embed_dim": 16, "epochs": 2, "batch_size": 8, "patience": 2}


def arrays_of(pipeline) -> dict:
    encoding = pipeline["encoding"]
    return {**pipeline["sequences"], "n_skills": encoding.n_skills, "n_items": encoding.n_items}


@pytest.fixture(scope="module")
def trained(pipeline, tmp_path_factory):
    out = tmp_path_factory.mktemp("run")
    record = train_run(
        {**FAST, "level": "time"},
        arrays_of(pipeline),
        out,
        {"code_version": "test", "data_sha256": "test"},
    )
    return out, record


@pytest.mark.parametrize(
    "options",
    [
        {"level": "skill", "cell": "simple_rnn"},
        {"level": "item", "cell": "lstm"},
        {"level": "time", "cell": "gru"},
        {"level": "time", "cell": "gru", "head": "monotone"},
        {"level": "time", "cell": "gru", "item_id": True},
        {"level": "time", "cell": "attention"},
    ],
)
def test_prediction_at_t_cannot_see_inputs_after_t(pipeline, options):
    arrays = arrays_of(pipeline)
    net, infer_net = build_networks(
        arrays["n_skills"],
        arrays["n_items"],
        hidden=16,
        embed_dim=16,
        seq_len=arrays["y"].shape[1],
        **options,
    )
    rows = np.arange(4)
    x = network_inputs(net, arrays, rows)
    base = net.predict(x, verbose=0)
    t = 9
    changed = {name: values.copy() for name, values in x.items()}
    for values in changed.values():
        values[:, t + 1 :] = np.roll(values[:, t + 1 :], 1, axis=0)  # semua input setelah t
    after = net.predict(changed, verbose=0)
    np.testing.assert_allclose(base[:, : t + 1], after[:, : t + 1], atol=1e-6)
    assert not np.allclose(base[:, t + 1 :], after[:, t + 1 :])

    # Kueri di posisi lain tidak boleh memengaruhi prediksi posisi t.
    other = {name: values.copy() for name, values in x.items()}
    for name, values in other.items():
        if name.startswith("q_"):
            keep = values[:, t].copy()
            values[:] = np.roll(values, 1, axis=0)
            values[:, t] = keep
    np.testing.assert_allclose(base[:, t], net.predict(other, verbose=0)[:, t], atol=1e-6)

    # Jaringan inferensi (riwayat sampai t, satu kueri) = jaringan latih di posisi t.
    if infer_net is not None:
        single = {
            name: values[:, : t + 1] if name.startswith("h_") else values[:, t : t + 1]
            for name, values in x.items()
        }
        twin = infer_net.predict(single, verbose=0)[:, 0]
        np.testing.assert_allclose(base[:, t, 0], twin, atol=1e-6)


def test_monotone_head_never_rises_with_the_skill_gap(pipeline):
    arrays = arrays_of(pipeline)
    net, _ = build_networks(
        arrays["n_skills"], arrays["n_items"], head="monotone", hidden=16, embed_dim=16
    )
    x = network_inputs(net, arrays, np.arange(6))
    previous = None
    for bucket in range(1, config.N_SKILL_GAP_BUCKETS):
        x["q_cat"] = x["q_cat"].copy()
        x["q_cat"][..., 1] = bucket
        p = net.predict(x, verbose=0)
        if previous is not None:
            assert (p <= previous + 1e-7).all()
        previous = p


def test_test_rows_cannot_change_the_trained_model(pipeline, trained, tmp_path):
    arrays = {name: np.array(values) for name, values in arrays_of(pipeline).items()}
    test_rows = np.flatnonzero(np.isin(arrays["split"], ["test", "test_future"]))
    rng = np.random.default_rng(0)
    for name in ("y", "h_inter", "h_num", "h_gap", "q_skills", "q_num", "q_cat"):
        arrays[name][test_rows] = rng.permutation(arrays[name][test_rows], axis=1)
    record = train_run(
        {**FAST, "level": "time"}, arrays, tmp_path, {"code_version": "t", "data_sha256": "t"}
    )
    assert record["metrics"] == trained[1]["metrics"]
    np.testing.assert_array_equal(
        np.load(tmp_path / "predictions.npz")["val_p"],
        np.load(trained[0] / "predictions.npz")["val_p"],
    )


def test_run_record_and_weights_reload(pipeline, trained):
    out, record = trained
    assert set(record["metrics"]) == {"train", "val"}  # metrik uji tidak dihitung saat latih
    assert record["epochs_run"] == len(record["history"]["val_auc"]) >= 1
    assert json.loads((out / "run.json").read_text())["config"]["level"] == "time"
    arrays = arrays_of(pipeline)
    build_networks(
        arrays["n_skills"], arrays["n_items"], level="skill"
    )  # menggeser penamaan lapisan
    net, _, _ = load_networks(out, arrays["n_skills"], arrays["n_items"])
    saved = np.load(out / "predictions.npz")
    rows = np.flatnonzero(arrays["split"] == "val")
    p = net.predict(network_inputs(net, arrays, rows), verbose=0)[..., 0]
    np.testing.assert_allclose(p[arrays["weight"][rows] > 0], saved["val_p"], atol=1e-6)
    np.testing.assert_array_equal(arrays["row"][rows][arrays["weight"][rows] > 0], saved["val_row"])
    held_out = np.concatenate([saved[f"{name}_row"] for name in ("val", "test", "test_future")])
    table = pipeline["table"]
    assert set(table["split"].to_numpy()[held_out]) == {"val", "test", "test_future"}
    assert len(held_out) == (table["split"] != "train").sum()


@pytest.fixture(scope="module")
def exported(pipeline, trained, tmp_path_factory):
    out, record = trained
    arrays = arrays_of(pipeline)
    _, infer_net, _ = load_networks(out, arrays["n_skills"], arrays["n_items"])
    model_dir = tmp_path_factory.mktemp("models") / "neuroretain-test"
    names = pd.DataFrame(
        {
            "skill_id": pipeline["item_skills"]["skill_id"],
            "node_code": pipeline["item_skills"]["node_code"],
            "node_name": pipeline["item_skills"]["node_name"],
        }
    )
    export_model(
        model_dir,
        infer_net,
        pipeline["encoding"],
        names,
        record,
        {"temperature": 1.3, "threshold": 0.5},
        {},
        {},
    )
    return model_dir, infer_net


def history_of(pipeline, student: int, n: int) -> list[dict]:
    rows = pipeline["table"].query("student == @student").head(n)
    return [
        {
            "problem_id": int(r.problem_id),
            "correct": int(r.correct),
            "hint_count": int(r.hint_count),
            "saw_answer": bool(r.saw_answer),
            "end_time": r.end_time.isoformat(),
        }
        for r in rows.itertuples()
    ]


def test_onnx_matches_keras_on_synthetic_inputs(pipeline, exported):
    model_dir, infer_net = exported
    arrays = arrays_of(pipeline)
    for history_len, n_queries in [(1, 1), (12, 7), (25, 40)]:
        inputs = {}
        for name in infer_net.input:
            length = history_len if name.startswith("h_") else n_queries
            inputs[name] = arrays[name][2:3, :length].astype(
                "float32" if "num" in name else "int32"
            )
        assert onnx_difference(infer_net, model_dir / "model.onnx", inputs) < 1e-5


def test_inference_encoding_reproduces_the_training_arrays(pipeline, exported):
    predictor = Predictor(exported[0])
    seq = pipeline["sequences"]
    for s in (0, 7, len(seq["student"]) - 1):
        length = int(seq["weight"][s].sum())
        arrays, _ = predictor.encode_history(history_of(pipeline, int(seq["student"][s]), length))
        for name in ("h_inter", "h_num", "h_gap"):
            np.testing.assert_allclose(arrays[name][0, :length], seq[name][s, :length], atol=1e-6)
        # Posisi terakhir (yang dibaca jaringan inferensi) = interaksi terakhir siswa.
        enc, y = pipeline["encoding"], int(seq["y"][s, length - 1])
        skills = seq["q_skills"][s, length - 1]
        expected = np.where(skills > 0, skills + enc.n_skills * y, 0)
        np.testing.assert_array_equal(arrays["h_inter"][0, length], expected)
        np.testing.assert_allclose(arrays["h_num"][0, length, :2], seq["q_num"][s, length - 1])
        assert arrays["h_gap"][0, length] == seq["q_cat"][s, length - 1, 0]


def test_predict_mastery_end_to_end(pipeline, exported):
    predictor = Predictor(exported[0])
    student = int(pipeline["sequences"]["student"][3])
    history = history_of(pipeline, student, 15)
    result = predictor.predict_mastery(history)
    assert len(result) == pipeline["encoding"].n_skills
    for skill in result:
        assert set(skill["mastery"]) == {str(d) for d in config.HORIZONS_DAYS}
        skill_index = predictor.skill_index
        in_bank = any(
            not item["unseen"] and skill_index[skill["skill_id"]] in item["skill_indices"]
            for item in predictor.manifest["items"]
        )
        values = skill["mastery"].values()
        assert all(0 < p < 1 for p in values) if in_bank else all(p is None for p in values)
    assert sum(skill["n_practice"] > 0 for skill in result) > 0
    assert predictor.predict_mastery(history[::-1]) == result  # urutan masukan tidak penting
    assert len(predictor.predict_mastery([])) == len(result)  # siswa baru tanpa riwayat
    outside = history + [
        {"skill_ids": [101], "correct": 1, "end_time": "2030-01-01T00:00:00+00:00"}
    ]
    assert predictor.predict_mastery(outside) != result


def test_inference_does_not_import_tensorflow():
    code = (
        "import sys, neuroretain.inference; "
        "print(any(m in sys.modules for m in ('tensorflow', 'keras', 'pandas', 'sklearn')))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
