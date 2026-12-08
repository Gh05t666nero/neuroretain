"""Ekspor model terlatih ke ONNX beserta manifest yang menjelaskan cara memakainya."""

import json
from datetime import UTC, datetime
from pathlib import Path

import keras
import numpy as np
import onnxruntime as ort

from neuroretain import config
from neuroretain.data import map_fase_d
from neuroretain.features import Encoding
from neuroretain.models import build_networks
from neuroretain.train import file_sha256


def load_networks(
    run_dir: Path, n_skills: int, n_items: int, seq_len: int | None = None
) -> tuple[keras.Model, keras.Model | None, dict]:
    """Rebuild the networks of a finished run and load its trained weights."""
    record = json.loads((run_dir / "run.json").read_text())
    train_net, infer_net = build_networks(n_skills, n_items, seq_len=seq_len, **record["config"])
    train_net.load_weights(run_dir / "model.weights.h5")
    return train_net, infer_net, record


def onnx_difference(infer_net: keras.Model, onnx_path: Path, inputs: dict) -> float:
    """Return the largest absolute difference between Keras and ONNX Runtime outputs."""
    session = ort.InferenceSession(str(onnx_path))
    feed = {spec.name: inputs[spec.name] for spec in session.get_inputs()}
    reference = infer_net.predict(inputs, verbose=0)
    return float(np.abs(session.run(None, feed)[0] - reference).max())


def export_model(
    model_dir: Path,
    infer_net: keras.Model,
    encoding: Encoding,
    skill_names,
    record: dict,
    calibration: dict,
    metrics: dict,
    provenance: dict,
) -> dict:
    """Write ``model.onnx`` and ``manifest.json`` into ``model_dir``.

    Args:
        model_dir: versioned target directory, e.g. ``models/neuroretain-v1``.
        infer_net: inference network (history + queries -> probabilities).
        encoding: train-fitted item and skill tables.
        skill_names: frame with ``skill_id``, ``node_code``, ``node_name``.
        record: run record of the exported model.
        calibration: ``temperature`` and decision ``threshold`` fitted on validation.
        metrics: evaluation metrics to ship with the model.
        provenance: where the training data came from (hashes, split, cutoff).
    """
    model_dir.mkdir(parents=True, exist_ok=True)
    onnx_path = model_dir / "model.onnx"
    # Keras hanya mau mengekspor model yang sudah pernah dipanggil.
    infer_net({k: np.zeros((1, 1, *v.shape[2:]), v.dtype) for k, v in infer_net.input.items()})
    infer_net.export(str(onnx_path), format="onnx", verbose=False)
    session = ort.InferenceSession(str(onnx_path))

    names = skill_names.drop_duplicates("skill_id").set_index("skill_id").loc[encoding.skill_ids]
    elemen = map_fase_d(list(names["node_code"]))
    skills = [
        {
            "skill_index": k + 1,
            "skill_id": int(skill_id),
            "node_code": names["node_code"].iloc[k],
            "node_name": names["node_name"].iloc[k],
            "elemen": elemen["elemen"].iloc[k],
            "fase": elemen["fase"].iloc[k],
            "difficulty": float(encoding.skill_difficulty[k + 1]),
        }
        for k, skill_id in enumerate(encoding.skill_ids)
    ]
    items = [
        {
            "item_index": i + 1,
            "problem_id": int(problem_id),
            "skill_indices": [int(s) for s in encoding.item_skills[i + 1] if s],
            "difficulty": float(encoding.item_difficulty[i + 1]),
            "unseen": bool(encoding.item_unseen[i + 1]),
        }
        for i, problem_id in enumerate(encoding.problem_ids)
    ]
    manifest = {
        "name": model_dir.name,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": {
            "file": onnx_path.name,
            "format": "onnx",
            "sha256": file_sha256(onnx_path),
            "inputs": [
                {
                    "name": i.name,
                    "dtype": i.type,
                    "shape": [d if isinstance(d, int) else None for d in i.shape],
                }
                for i in session.get_inputs()
            ],
            "outputs": [
                {"name": o.name, "dtype": o.type, "shape": [1, None]} for o in session.get_outputs()
            ],
            "config": record["config"],
        },
        "encoding": {
            "description": {
                "layout": "Sumbu 0 = satu siswa. Input h_* sepanjang riwayat + 1: posisi 0 nol "
                "(riwayat kosong), posisi t menggambarkan interaksi ke-t. Input q_* sepanjang "
                "jumlah kueri. Output: satu peluang benar pada percobaan pertama per kueri.",
                "h_inter": "untuk tiap skill soal: skill_index + n_skills * correct; 0 = kosong",
                "h_num": "[difficulty, unseen, min(hint_count, max_hint_count) / max_hint_count, "
                "saw_answer]",
                "h_gap": "ember jeda sesi interaksi itu saat dikerjakan",
                "q_skills": "skill_index tiap skill soal yang ditanyakan; 0 = kosong",
                "q_num": "[difficulty, unseen]",
                "q_cat": "[ember jeda sesi, ember jeda skill, ember hitungan latihan]",
                "session_gap": "0 = belum ada riwayat; selain itu 1 + jumlah batas (jam) yang "
                "<= jeda sejak interaksi terakhir",
                "skill_gap": "0 = skill belum pernah dilatih; selain itu 1 + jumlah batas (jam) "
                "yang <= jeda terkecil sejak skill soal itu dilatih. Waktu acuan: waktu kueri bila "
                "jeda sesi >= session_gap_hours, selain itu akhir interaksi terakhir",
                "count_bucket": "min(floor(log2(rata-rata latihan lampau pada skill soal + 1)), "
                "max_count_bucket)",
                "difficulty": "-logit proporsi benar di data latih, disusutkan ke rata-rata skill",
            },
            "n_skills": encoding.n_skills,
            "n_items": encoding.n_items,
            "max_skills_per_item": config.MAX_SKILLS_PER_ITEM,
            "session_gap_hours": config.SESSION_GAP_HOURS,
            "session_gap_edges_hours": list(config.SESSION_GAP_EDGES_HOURS),
            "skill_gap_edges_hours": list(config.SKILL_GAP_EDGES_HOURS),
            "max_count_bucket": config.MAX_COUNT_BUCKET,
            "max_hint_count": config.MAX_HINT_COUNT,
            "difficulty_prior_count": config.DIFFICULTY_PRIOR_COUNT,
            "global_mean": encoding.global_mean,
        },
        "calibration": calibration,
        "horizons_days": list(config.HORIZONS_DAYS),
        "metrics": metrics,
        "provenance": {
            **provenance,
            "run": record["name"],
            "code_version": record["code_version"],
            "data_sha256": record["data_sha256"],
            "versions": record["versions"],
        },
        "skills": skills,
        "items": items,
    }
    (model_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    return manifest
