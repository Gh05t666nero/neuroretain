"""Pelatihan jaringan sekuensial. Kode yang sama berjalan lokal dan di Colab.

Pemakaian: python -m neuroretain.train --data sequences.npz --runs runs.json --out DIR
Run yang catatannya sudah ada dilewati, sehingga job yang terputus bisa dilanjutkan.
"""

import argparse
import csv
import hashlib
import json
import platform
import time
from pathlib import Path

import keras
import numpy as np
import tensorflow as tf
from sklearn.metrics import log_loss, roc_auc_score

from neuroretain import config
from neuroretain.models import build_networks

PREDICTION_SPLITS = ("val", "test", "test_future")


def file_sha256(path: Path) -> str:
    """Return the SHA-256 of a file."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 22), b""):
            digest.update(chunk)
    return digest.hexdigest()


def arrays_sha256(arrays) -> str:
    """Return a SHA-256 of array contents (stable across re-saves, unlike the file hash)."""
    digest = hashlib.sha256()
    for name in sorted(arrays):
        value = np.ascontiguousarray(arrays[name])
        digest.update(f"{name}|{value.dtype}|{value.shape}|".encode())
        digest.update(value.tobytes())
    return digest.hexdigest()


def network_inputs(net: keras.Model, arrays: dict, rows) -> dict[str, np.ndarray]:
    """Select the arrays a network needs, trimmed to its information level."""
    inputs = {}
    for name, tensor in net.input.items():
        values = arrays[name][rows]
        inputs[name] = values[..., : tensor.shape[-1]] if name == "h_num" else values
    return inputs


def train_run(run: dict, arrays: dict, out_dir: Path, provenance: dict) -> dict:
    """Train one configuration, save weights, predictions and a JSON run record."""
    cfg = {**config.TRAIN_DEFAULTS, **run}
    out_dir.mkdir(parents=True, exist_ok=True)
    if not (out_dir / "backup").exists():  # mulai dari nol: buang riwayat run yang gagal
        (out_dir / "history.csv").unlink(missing_ok=True)
    keras.utils.set_random_seed(cfg["seed"])
    net, _ = build_networks(
        int(arrays["n_skills"]), int(arrays["n_items"]), seq_len=arrays["y"].shape[1], **cfg
    )
    net.compile(
        optimizer=keras.optimizers.Adam(cfg["learning_rate"]),
        # Rata-rata atas langkah asli saja; bawaan Keras ikut membagi dengan posisi padding.
        loss=keras.losses.BinaryCrossentropy(reduction="mean_with_sample_weight"),
        weighted_metrics=[keras.metrics.AUC(num_thresholds=1000, name="auc")],
    )
    rows = {name: np.flatnonzero(arrays["split"] == name) for name in config.SPLITS}

    def batch(name):
        idx = rows[name]
        return network_inputs(net, arrays, idx), arrays["y"][idx][..., None], arrays["weight"][idx]

    started = time.time()
    x_train, y_train, w_train = batch("train")
    net.fit(
        x_train,
        y_train,
        sample_weight=w_train,
        validation_data=batch("val"),
        epochs=cfg["epochs"],
        batch_size=cfg["batch_size"],
        verbose=2,
        callbacks=[
            keras.callbacks.EarlyStopping(
                monitor="val_auc",
                mode="max",
                patience=cfg["patience"],
                min_delta=cfg["min_delta"],
                restore_best_weights=True,
            ),
            keras.callbacks.ReduceLROnPlateau(
                monitor="val_auc", mode="max", factor=0.5, patience=2, min_lr=1e-5
            ),
            # shortcut: setelah dilanjutkan dari checkpoint, EarlyStopping menghitung
            # kesabarannya dari awal lagi; cukup untuk run yang hanya beberapa menit.
            keras.callbacks.BackupAndRestore(str(out_dir / "backup")),
            keras.callbacks.CSVLogger(str(out_dir / "history.csv"), append=True),
        ],
    )
    net.save_weights(out_dir / "model.weights.h5")

    predictions, metrics = {}, {}
    for name in ("train", *PREDICTION_SPLITS):
        x, y, w = batch(name)
        p = net.predict(x, batch_size=256, verbose=0)[..., 0]
        mask = w > 0
        if name != "train":
            predictions[f"{name}_row"] = arrays["row"][rows[name]][mask]
            predictions[f"{name}_p"] = p[mask].astype(np.float32)
        # Metrik uji sengaja tidak dihitung di sini: evaluasi uji dilakukan sekali,
        # di notebook evaluasi, dari prediksi yang disimpan.
        if name in ("train", "val"):
            metrics[name] = {
                "auc": float(roc_auc_score(y[..., 0][mask], p[mask])),
                "log_loss": float(log_loss(y[..., 0][mask], p[mask].astype(np.float64))),
            }
    np.savez_compressed(out_dir / "predictions.npz", **predictions)

    with open(out_dir / "history.csv", newline="") as handle:
        history = list(csv.DictReader(handle))
    record = {
        "name": out_dir.name,
        "config": cfg,
        **provenance,
        "n_params": int(net.count_params()),
        "versions": {
            "python": platform.python_version(),
            "keras": keras.__version__,
            "numpy": np.__version__,
            "backend": keras.backend.backend(),
        },
        "gpu": bool(tf.config.list_physical_devices("GPU")),
        "metrics": metrics,
        "epochs_run": len(history),
        "seconds": round(time.time() - started, 1),
        "history": {key: [float(row[key]) for row in history] for key in history[0]},
    }
    (out_dir / "run.json").write_text(json.dumps(record, indent=2))
    return record


def main() -> None:
    """Train every run listed in a JSON file, skipping the ones already finished."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--code-version", default="unknown")
    args = parser.parse_args()

    arrays = dict(np.load(args.data))
    provenance = {"code_version": args.code_version, "data_sha256": arrays_sha256(arrays)}
    runs = json.loads(args.runs.read_text())
    for number, run in enumerate(runs, start=1):
        out_dir = args.out / run["name"]
        if (out_dir / "run.json").exists():
            print(f"[{number}/{len(runs)}] {run['name']}: sudah selesai, dilewati", flush=True)
            continue
        print(f"[{number}/{len(runs)}] {run['name']}: mulai", flush=True)
        config_only = {key: value for key, value in run.items() if key != "name"}
        record = train_run(config_only, arrays, out_dir, provenance)
        print(
            f"[{number}/{len(runs)}] {run['name']}: selesai dalam {record['seconds']} dtk, "
            f"AUC validasi {record['metrics']['val']['auc']:.4f}",
            flush=True,
        )
    print("SEMUA RUN SELESAI", flush=True)


if __name__ == "__main__":
    main()
