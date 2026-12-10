"""Pelatihan jaringan sekuensial. Kode yang sama berjalan lokal dan di VM Colab."""

import hashlib
import json
import time
from pathlib import Path

import keras
import numpy as np
from sklearn.metrics import log_loss, roc_auc_score

from neuroretain import config
from neuroretain.models import build_networks


def arrays_sha256(arrays) -> str:
    """Return a SHA-256 of array contents (stable across re-saves, unlike a file hash)."""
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


def train_run(run: dict, arrays: dict, out_dir: Path) -> dict:
    """Train one configuration and return its record; a finished run is loaded instead.

    Writes ``model.weights.h5``, ``predictions.npz`` (rows and probabilities of
    every split) and ``run.json`` into ``out_dir``. A record trained on other
    data or another configuration is an error, never a silent cache hit.
    """
    cfg = {**config.TRAIN_DEFAULTS, **run}
    stamp = {"config": cfg, "data_sha256": arrays_sha256(arrays)}
    record_path = out_dir / "run.json"
    if record_path.exists():
        record = json.loads(record_path.read_text())
        if any(record[key] != value for key, value in stamp.items()):
            raise ValueError(f"{out_dir} dilatih dengan data atau konfigurasi lain; hapus dulu.")
        return record

    out_dir.mkdir(parents=True, exist_ok=True)
    keras.utils.set_random_seed(cfg["seed"])
    net, _ = build_networks(int(arrays["n_skills"]), **cfg)
    net.compile(
        optimizer=keras.optimizers.Adam(cfg["learning_rate"]),
        # Rata-rata atas langkah asli saja; bawaan Keras ikut membagi dengan posisi padding.
        loss=keras.losses.BinaryCrossentropy(reduction="mean_with_sample_weight"),
        weighted_metrics=[
            keras.metrics.AUC(num_thresholds=1000, name="auc"),
            keras.metrics.BinaryAccuracy(name="accuracy"),
        ],
    )
    rows = {name: np.flatnonzero(arrays["split"] == name) for name in config.SPLITS}

    def batch(name):
        idx = rows[name]
        return network_inputs(net, arrays, idx), arrays["y"][idx][..., None], arrays["weight"][idx]

    started = time.time()
    x_train, y_train, w_train = batch("train")
    history = net.fit(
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
        ],
    ).history
    net.save_weights(out_dir / "model.weights.h5")

    predictions, metrics = {}, {}
    for name in config.SPLITS:
        x, y, w = batch(name)
        p = net.predict(x, batch_size=256, verbose=0)[..., 0]
        mask = w > 0
        predictions[f"{name}_row"] = arrays["row"][rows[name]][mask]
        predictions[f"{name}_p"] = p[mask].astype(np.float32)
        # Metrik uji sengaja tidak dihitung di sini: data uji dinilai sekali, di notebook.
        if name in ("train", "val"):
            metrics[name] = {
                "auc": float(roc_auc_score(y[..., 0][mask], p[mask])),
                "log_loss": float(log_loss(y[..., 0][mask], p[mask].astype(np.float64))),
            }
    np.savez_compressed(out_dir / "predictions.npz", **predictions)

    record = {
        "name": out_dir.name,
        **stamp,
        "n_params": int(net.count_params()),
        "metrics": metrics,
        "epochs_run": len(history["loss"]),
        "seconds": round(time.time() - started, 1),
        "history": {key: [float(v) for v in values] for key, values in history.items()},
    }
    record_path.write_text(json.dumps(record, indent=2))
    return record
