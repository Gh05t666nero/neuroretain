"""Keluaran notebook tidak boleh memuat teks soal, jawaban siswa, atau ID asli siswa.

Pengujian ini membaca kolom teks data mentah hanya untuk mencocokkan; pesan
kegagalannya menyebut jumlah dan nama notebook saja, bukan teksnya.
"""

import json
import re

import pandas as pd
import pytest

from neuroretain import config

NOTEBOOKS = sorted((config.ROOT / "notebooks").glob("*.ipynb"))
assert NOTEBOOKS, "tidak ada notebook untuk dipindai"


def output_text(path) -> str:
    """Return every text output of a notebook as one lowercase string."""
    chunks = []
    for cell in json.loads(path.read_text(encoding="utf-8"))["cells"]:
        for output in cell.get("outputs", []):
            chunks.append("".join(output.get("text", [])))
            for kind, value in output.get("data", {}).items():
                if kind.startswith("text/"):
                    chunks.append("".join(value))
    return re.sub(r"\s+", " ", " ".join(chunks)).lower()


@pytest.fixture(scope="module")
def raw_text():
    if not (config.RAW_DIR / "Interactions.csv").exists():
        pytest.skip("data mentah tidak ada di mesin ini")
    interactions = pd.read_csv(
        config.RAW_DIR / "Interactions.csv", usecols=["answer_text", "user_id"]
    )
    bodies = pd.read_csv(config.RAW_DIR / "Problems.csv", usecols=["Problem Body"])["Problem Body"]
    plain = (
        bodies.dropna()
        .str.replace(r"<[^>]+>", " ", regex=True)
        .str.replace(r"\s+", " ", regex=True)
    )
    answers = interactions["answer_text"].dropna().astype(str).str.strip()
    answers = answers[(answers.str.len() >= 15) & answers.str.contains("[A-Za-z]{4}")].unique()
    return {
        "teks soal": {t.strip().lower()[:40] for t in plain if len(t.strip()) >= 40},
        "jawaban siswa": {a.lower() for a in answers},
        "ID asli siswa": {str(u).lower() for u in interactions["user_id"].unique()},
    }


@pytest.mark.parametrize("notebook", NOTEBOOKS, ids=lambda p: p.stem)
def test_outputs_contain_no_raw_text(notebook, raw_text):
    text = output_text(notebook)
    for kind, needles in raw_text.items():
        hits = sum(needle in text for needle in needles)
        assert hits == 0, f"{notebook.name}: {hits} potongan {kind} muncul di keluaran"
