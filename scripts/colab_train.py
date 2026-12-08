"""Job pelatihan di VM Colab: pasang wheel proyek, lalu jalankan neuroretain.train.

Dikirim dengan colab_job.py dan berjalan terlepas dari koneksi. Masukan ada di
/content/in (wheel, sequences.npz, runs.json), hasil ditulis ke /content/out.
Aman dijalankan ulang: run yang sudah selesai dilewati.
"""

import glob
import subprocess
import sys

EXPECTED = {"tensorflow": "2.21.0", "keras": "3.15.1", "numpy": "2.4.6", "sklearn": "1.6.1"}


def main() -> None:
    wheel = sorted(glob.glob("/content/in/neuroretain-*.whl"))[-1]
    # --no-deps: pustaka pelatihan sudah ada di VM; versinya dicek di bawah, bukan diganti.
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--force-reinstall", wheel],
        check=True,
    )

    import importlib

    for name, expected in EXPECTED.items():
        found = importlib.import_module(name).__version__
        print(f"{name} {found}", flush=True)
        assert found == expected, f"{name} {found} berbeda dari versi lokal {expected}"
    import tensorflow as tf

    print(
        "Python",
        sys.version.split()[0],
        "| GPU:",
        tf.config.list_physical_devices("GPU"),
        flush=True,
    )

    code_version = sys.argv[1] if len(sys.argv) > 1 else "unknown"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "neuroretain.train",
            "--data",
            "/content/in/sequences.npz",
            "--runs",
            "/content/in/runs.json",
            "--out",
            "/content/out",
            "--code-version",
            code_version,
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
