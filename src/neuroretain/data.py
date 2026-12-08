"""Memuat dan membersihkan data mentah FoundationalASSIST.

Kolom teks bebas (jawaban siswa, isi soal, opsi jawaban) tidak pernah dimuat:
model tidak membutuhkannya dan jawaban siswa bisa memuat data pribadi.
"""

from pathlib import Path

import numpy as np
import pandas as pd

INTERACTION_COLUMNS = [
    "id",
    "problem_id",
    "hint_count",
    "saw_answer",
    "discrete_score",
    "end_time",
    "user_id",
]
PROBLEM_COLUMNS = ["problem_id", "Problem Set Id", "Problem Part", "Problem Type"]
SKILL_COLUMNS = ["problem_id", "skill_id", "node_code", "node_name"]


def map_fase_d(node_codes) -> pd.DataFrame:
    """Map CCSS codes to Fase D elements by longest matching prefix.

    The mapping is an assumption table (``resources/ccss_to_fase_d.csv``) with
    the reason for every row. Returns ``elemen``, ``fase`` and ``alasan`` per code.
    """
    table = pd.read_csv(Path(__file__).parent / "resources" / "ccss_to_fase_d.csv")
    prefixes = sorted(table["prefix"], key=len, reverse=True)
    matched = [next(p for p in prefixes if code.startswith(p)) for code in node_codes]
    out = table.set_index("prefix").loc[matched].reset_index(drop=True)
    return out.set_index(pd.Index(node_codes, name="node_code"))


def load_raw(raw_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Read the three raw CSV files, restricted to the allow-listed columns."""
    interactions = pd.read_csv(raw_dir / "Interactions.csv", usecols=INTERACTION_COLUMNS)
    problems = pd.read_csv(raw_dir / "Problems.csv", usecols=PROBLEM_COLUMNS)
    skills = pd.read_csv(raw_dir / "Skills.csv", usecols=SKILL_COLUMNS)
    return interactions, problems, skills


def clean_interactions(raw: pd.DataFrame, seed: int) -> tuple[pd.DataFrame, dict[str, int]]:
    """Deduplicate, drop unusable rows, pseudonymise students and order rows in time.

    Returns the cleaned frame (one row per interaction, sorted by student then
    time) and a report of the row counts after every step.
    """
    report = {"raw_rows": len(raw)}
    df = raw.drop_duplicates(subset="id")
    report["after_duplicate_id"] = len(df)
    df = df.dropna(subset=["end_time"])
    report["after_missing_end_time"] = len(df)
    df = df.dropna(subset=["discrete_score"])
    report["after_missing_score"] = len(df)

    df = df.assign(end_time=pd.to_datetime(df["end_time"], utc=True, format="mixed"))
    # ID samaran: urutan acak ber-seed, pemetaannya tidak disimpan.
    users = np.sort(df["user_id"].unique())
    pseudonym = dict(zip(users, np.random.default_rng(seed).permutation(len(users)), strict=True))
    df = df.assign(student=df["user_id"].map(pseudonym).astype("int32"))
    df = df.sort_values(["student", "end_time", "id"], kind="stable")

    same_student = df["student"].eq(df["student"].shift())
    report["time_ties"] = int((same_student & df["end_time"].eq(df["end_time"].shift())).sum())
    clean = pd.DataFrame(
        {
            "student": df["student"].to_numpy(),
            "problem_id": df["problem_id"].to_numpy("int64"),
            "correct": df["discrete_score"].to_numpy("int8"),
            "hint_count": df["hint_count"].to_numpy("int8"),
            "saw_answer": df["saw_answer"].to_numpy(bool),
            "end_time": df["end_time"].to_numpy(),
        }
    )
    report["students"] = int(clean["student"].nunique())
    report["problems"] = int(clean["problem_id"].nunique())
    return clean, report


def clean_problems(
    problems: pd.DataFrame, skills: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return one row per problem and one row per (problem, skill) pair."""
    items = problems.drop_duplicates(subset="problem_id").rename(
        columns={
            "Problem Set Id": "problem_set",
            "Problem Part": "problem_part",
            "Problem Type": "problem_type",
        }
    )
    item_skills = skills.drop_duplicates(subset=["problem_id", "skill_id"])
    return items.reset_index(drop=True), item_skills.reset_index(drop=True)
