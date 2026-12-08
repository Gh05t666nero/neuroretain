"""Data sintetis untuk semua pengujian; data asli tidak pernah dipakai di sini."""

import numpy as np
import pandas as pd
import pytest

from neuroretain import config
from neuroretain.data import clean_interactions, clean_problems
from neuroretain.export import export_model, load_networks
from neuroretain.features import build_feature_table, build_sequences, fit_encoding
from neuroretain.splits import split_interactions
from neuroretain.train import train_run

CUTOFF = "2022-08-01"


def make_raw(seed: int = 0):
    """Build raw-shaped frames with duplicates, missing values, multi-skill and unseen items."""
    rng = np.random.default_rng(seed)
    skills = pd.DataFrame(
        [
            (p, 101 + (p - 1) % 6, f"6.NS.C.{(p - 1) % 6}", f"skill {(p - 1) % 6}")
            for p in range(1, 21)
        ]
        + [(p, 101 + p % 6, f"6.NS.C.{p % 6}", f"skill {p % 6}") for p in (13, 14, 15, 16, 17)]
        + [(17, 106, "6.NS.C.5", "skill 5")],
        columns=["problem_id", "skill_id", "node_code", "node_name"],
    ).drop_duplicates(["problem_id", "skill_id"])
    problems = pd.DataFrame(
        {
            "problem_id": list(range(1, 21)) + [3],  # satu problem_id ganda
            "Problem Set Id": [f"PS{p // 2}" for p in range(1, 21)] + ["PS1"],
            "Problem Part": 1,
            "Problem Type": "Fill-in-the-blank(s)",
            "Problem Body": "teks soal rahasia",
        }
    )
    rows, next_id = [], 1
    for s in range(38):
        late = s >= 30
        time = pd.Timestamp("2023-01-10" if late else "2021-03-01", tz="UTC")
        if s == 0:
            time = pd.Timestamp("2022-07-25", tz="UTC")  # siswa yang melintasi batas
        for _ in range(25):
            minutes = rng.choice([1, 3, 20, 60 * 30, 60 * 24 * 4], p=[0.4, 0.2, 0.1, 0.2, 0.1])
            time += pd.Timedelta(minutes=int(minutes), seconds=int(rng.integers(1, 50)))
            correct = int(rng.random() < 0.6)
            rows.append(
                {
                    "id": next_id,
                    "problem_id": int(rng.integers(1, 21 if late else 18)),
                    "hint_count": 0 if correct else int(rng.integers(0, 4)),
                    "answer_text": "jawaban rahasia",
                    "saw_answer": bool(not correct and rng.random() < 0.5),
                    "discrete_score": float(correct),
                    "end_time": time.isoformat(),
                    "user_id": f"user-{s:02d}",
                }
            )
            next_id += 1
    interactions = pd.DataFrame(rows)
    interactions = pd.concat([interactions, interactions.iloc[:5]], ignore_index=True)
    interactions.loc[10:12, "end_time"] = None
    interactions.loc[20:21, "discrete_score"] = np.nan
    return interactions.sample(frac=1, random_state=seed).reset_index(drop=True), problems, skills


@pytest.fixture(scope="session")
def raw():
    return make_raw()


def run_pipeline(raw_frames):
    """Run cleaning, splitting, encoding and feature building on raw-shaped frames."""
    interactions, problems, skills = raw_frames
    clean, clean_report = clean_interactions(interactions, config.SEED)
    items, item_skills = clean_problems(problems, skills)
    split, split_report = split_interactions(clean, CUTOFF, config.SPLIT_FRACTIONS, config.SEED)
    encoding = fit_encoding(split[split["split"] == "train"], items, item_skills)
    table = build_feature_table(split, encoding)
    return {
        "clean": clean,
        "clean_report": clean_report,
        "items": items,
        "item_skills": item_skills,
        "split": split,
        "split_report": split_report,
        "encoding": encoding,
        "table": table,
        "sequences": build_sequences(table, encoding),
    }


@pytest.fixture(scope="session")
def pipeline(raw):
    return run_pipeline(raw)


FAST = {"hidden": 16, "embed_dim": 16, "epochs": 2, "batch_size": 8, "patience": 2}


def arrays_of(pipeline) -> dict:
    encoding = pipeline["encoding"]
    return {**pipeline["sequences"], "n_skills": encoding.n_skills, "n_items": encoding.n_items}


@pytest.fixture(scope="session")
def trained(pipeline, tmp_path_factory):
    out = tmp_path_factory.mktemp("run")
    record = train_run(
        {**FAST, "level": "time"},
        arrays_of(pipeline),
        out,
        {"code_version": "test", "data_sha256": "test"},
    )
    return out, record


@pytest.fixture(scope="session")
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
