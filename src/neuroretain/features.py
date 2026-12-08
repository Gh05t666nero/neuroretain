"""Encoding dan fitur. Satu implementasi dipakai pelatihan dan inferensi.

Aturan dasar: fitur untuk interaksi ke-t hanya boleh bergantung pada interaksi
sebelum t, ditambah identitas soal t dan ember kasar jeda menuju t. Hasil
interaksi t sendiri (benar/salah, hint, lihat jawaban, lama pengerjaan) tidak
pernah menjadi fiturnya.
"""

from bisect import bisect_right
from dataclasses import dataclass

import numpy as np

from neuroretain import config

SESSION_EDGES = [h * config.HOUR for h in config.SESSION_GAP_EDGES_HOURS]
SKILL_EDGES = [h * config.HOUR for h in config.SKILL_GAP_EDGES_HOURS]
SESSION_GAP = config.SESSION_GAP_HOURS * config.HOUR

ROW_FEATURES = (
    "session_gap",
    "skill_gap",
    "skill_attempts",
    "skill_correct",
    "total_attempts",
    "total_correct",
    "recent5",
    "recent20",
    "prev_hint",
    "prev_saw_answer",
    "total_hint",
    "total_saw_answer",
    "skill_gap_strict",
)

# Fitur tabular kumulatif per tingkat informasi (lihat config.FEATURE_LEVELS).
TABULAR_FEATURES = {
    "skill": [
        "skill_difficulty",
        "n_skills",
        "log_total_correct",
        "log_total_wrong",
        "log_skill_correct",
        "log_skill_wrong",
        "recent5",
        "recent20",
    ],
    "item": ["item_difficulty", "item_unseen"],
    "time": [
        "session_gap",
        "skill_gap",
        "prev_hint",
        "prev_saw_answer",
        "log_total_hint",
        "log_total_saw_answer",
    ],
}


def tabular_columns(level: str) -> list[str]:
    """Return the tabular feature names available at an information level."""
    levels = config.FEATURE_LEVELS[: config.FEATURE_LEVELS.index(level) + 1]
    return [name for lv in levels for name in TABULAR_FEATURES[lv]]


@dataclass
class Encoding:
    """Everything fitted on the training split that the encoders need."""

    problem_ids: np.ndarray  # item_index - 1 -> problem_id
    skill_ids: np.ndarray  # skill_index - 1 -> skill_id
    item_skills: np.ndarray  # [n_items + 1, MAX_SKILLS_PER_ITEM], 0 = kosong
    item_difficulty: np.ndarray  # [n_items + 1], -logit proporsi benar tersusut
    item_unseen: np.ndarray  # [n_items + 1], 1 = soal tidak ada di data latih
    skill_difficulty: np.ndarray  # [n_skills + 1]
    global_mean: float

    @property
    def n_items(self) -> int:
        """Number of known items (index 0 is reserved for padding)."""
        return len(self.problem_ids)

    @property
    def n_skills(self) -> int:
        """Number of known skills (index 0 is reserved for padding)."""
        return len(self.skill_ids)

    def to_arrays(self) -> dict[str, np.ndarray]:
        """Return the encoding as plain arrays for ``np.savez``."""
        return {**self.__dict__, "global_mean": np.float64(self.global_mean)}

    @classmethod
    def from_arrays(cls, arrays) -> "Encoding":
        """Rebuild an encoding saved with :meth:`to_arrays`."""
        fields = {name: np.asarray(arrays[name]) for name in cls.__dataclass_fields__}
        return cls(**{**fields, "global_mean": float(fields["global_mean"])})


def _logit(p):
    return np.log(p / (1.0 - p))


def fit_encoding(train, items, item_skills) -> Encoding:
    """Fit item/skill indices and train-only difficulty statistics.

    Args:
        train: training-split interactions with ``problem_id`` and ``correct``.
        items: one row per problem (``problem_id``).
        item_skills: one row per (``problem_id``, ``skill_id``) pair.
    """
    prior = config.DIFFICULTY_PRIOR_COUNT
    problem_ids = np.sort(items["problem_id"].unique())
    skill_ids = np.sort(item_skills["skill_id"].unique())
    item_index = {p: i + 1 for i, p in enumerate(problem_ids)}
    skill_index = {s: i + 1 for i, s in enumerate(skill_ids)}

    table = np.zeros((len(problem_ids) + 1, config.MAX_SKILLS_PER_ITEM), dtype=np.int16)
    for problem_id, group in item_skills.groupby("problem_id")["skill_id"]:
        indices = sorted(skill_index[s] for s in group)[: config.MAX_SKILLS_PER_ITEM]
        table[item_index[problem_id], : len(indices)] = indices

    rows = np.array([item_index[p] for p in train["problem_id"]])
    correct = train["correct"].to_numpy(float)
    global_mean = float(correct.mean())

    skill_sum = np.zeros(len(skill_ids) + 1)
    skill_n = np.zeros(len(skill_ids) + 1)
    for slot in range(config.MAX_SKILLS_PER_ITEM):
        np.add.at(skill_sum, table[rows, slot], correct)
        np.add.at(skill_n, table[rows, slot], 1.0)
    skill_p = (skill_sum + prior * global_mean) / (skill_n + prior)

    has_skill = table > 0
    item_prior = (skill_p[table] * has_skill).sum(1) / np.maximum(has_skill.sum(1), 1)
    item_prior[~has_skill.any(1)] = global_mean
    item_sum = np.bincount(rows, weights=correct, minlength=len(table))
    item_n = np.bincount(rows, minlength=len(table))
    item_p = (item_sum + prior * item_prior) / (item_n + prior)

    return Encoding(
        problem_ids=problem_ids,
        skill_ids=skill_ids,
        item_skills=table,
        item_difficulty=-_logit(item_p),
        item_unseen=(item_n == 0).astype(np.float32),
        skill_difficulty=-_logit(skill_p),
        global_mean=global_mean,
    )


class StudentState:
    """Running state of one student; yields leak-free features for the next item."""

    def __init__(self) -> None:
        """Start with an empty history."""
        self.last_time: float | None = None
        self.skill_last: dict[int, float] = {}
        self.skill_attempts: dict[int, int] = {}
        self.skill_correct: dict[int, int] = {}
        self.total_attempts = 0
        self.total_correct = 0
        self.total_hint = 0
        self.total_saw_answer = 0
        self.prev_hint = 0
        self.prev_saw_answer = 0
        self.recent: list[int] = []

    def features(self, skills, time: float) -> tuple:
        """Return ROW_FEATURES for an item with ``skills`` answered at ``time`` (seconds)."""
        if self.last_time is None:
            session_gap, reference = 0, time
        else:
            gap = time - self.last_time
            session_gap = 1 + bisect_right(SESSION_EDGES, gap)
            # Dalam sesi yang sama, waktu acuan adalah akhir interaksi sebelumnya,
            # supaya lama pengerjaan soal ini tidak ikut terhitung.
            reference = time if gap >= SESSION_GAP else self.last_time
        gaps = [reference - self.skill_last[s] for s in skills if s in self.skill_last]
        skill_gap = 1 + bisect_right(SKILL_EDGES, max(min(gaps), 0.0)) if gaps else 0
        # Kontrol saja (bukan input model): jeda skill yang sama sekali tidak memakai
        # waktu selesai soal ini, untuk mengukur sisa rembesan pada skill_gap.
        strict = [self.last_time - self.skill_last[s] for s in skills if s in self.skill_last]
        skill_gap_strict = 1 + bisect_right(SKILL_EDGES, max(min(strict), 0.0)) if strict else 0
        n = max(len(skills), 1)
        recent = self.recent
        return (
            session_gap,
            skill_gap,
            sum(self.skill_attempts.get(s, 0) for s in skills) / n,
            sum(self.skill_correct.get(s, 0) for s in skills) / n,
            self.total_attempts,
            self.total_correct,
            sum(recent[-5:]) / len(recent[-5:]) if recent else np.nan,
            sum(recent) / len(recent) if recent else np.nan,
            self.prev_hint,
            self.prev_saw_answer,
            self.total_hint,
            self.total_saw_answer,
            skill_gap_strict,
        )

    def update(self, skills, correct: int, hint_count: int, saw_answer: int, time: float) -> None:
        """Record a finished interaction."""
        for s in skills:
            self.skill_last[s] = time
            self.skill_attempts[s] = self.skill_attempts.get(s, 0) + 1
            self.skill_correct[s] = self.skill_correct.get(s, 0) + correct
        self.total_attempts += 1
        self.total_correct += correct
        self.total_hint += hint_count > 0
        self.total_saw_answer += saw_answer
        self.prev_hint = min(hint_count, config.MAX_HINT_COUNT)
        self.prev_saw_answer = saw_answer
        self.last_time = time
        self.recent = (self.recent + [correct])[-20:]


def encode_student(time, item, correct, hint_count, saw_answer, encoding: Encoding) -> np.ndarray:
    """Return a [n_rows, len(ROW_FEATURES)] array for one student's ordered history."""
    state = StudentState()
    out = np.empty((len(item), len(ROW_FEATURES)))
    skills_of = [tuple(int(s) for s in row if s) for row in encoding.item_skills]
    for t in range(len(item)):
        skills = skills_of[item[t]]
        out[t] = state.features(skills, time[t])
        state.update(skills, int(correct[t]), int(hint_count[t]), int(saw_answer[t]), time[t])
    return out


def count_bucket(attempts):
    """Bucket a practice count as floor(log2(n + 1)), capped."""
    bucket = np.floor(np.log2(np.asarray(attempts, dtype=float) + 1.0))
    return np.minimum(bucket, config.MAX_COUNT_BUCKET).astype(np.int8)


def build_feature_table(interactions, encoding: Encoding):
    """Add every row-level feature to split interactions (sorted by student, time).

    Also carries columns that exist only to demonstrate or bound leakage and
    are never model inputs: ``leaky_gap_seconds`` (difference of the target's
    own end time), ``lag_gap`` (the previous step's session-gap bucket) and
    ``skill_gap_strict`` (skill gap that never uses the target's end time).
    """
    index_of = {p: i + 1 for i, p in enumerate(encoding.problem_ids)}
    df = interactions.copy()
    df["item"] = df["problem_id"].map(index_of).astype("int32")
    seconds = df["end_time"].dt.as_unit("ns").astype("int64").to_numpy() / 1e9
    blocks = []
    for _, idx in df.groupby("student", sort=False).indices.items():
        blocks.append(
            encode_student(
                seconds[idx],
                df["item"].to_numpy()[idx],
                df["correct"].to_numpy()[idx],
                df["hint_count"].to_numpy()[idx],
                df["saw_answer"].to_numpy()[idx],
                encoding,
            )
        )
    features = np.concatenate(blocks)
    for column, name in enumerate(ROW_FEATURES):
        df[name] = features[:, column]
    df[["recent5", "recent20"]] = df[["recent5", "recent20"]].fillna(encoding.global_mean)
    for name in ("session_gap", "skill_gap", "skill_gap_strict", "prev_hint", "prev_saw_answer"):
        df[name] = df[name].astype("int8")

    item = df["item"].to_numpy()
    skills = encoding.item_skills[item]
    df["n_skills"] = (skills > 0).sum(1).astype("int8")
    df["skill_difficulty"] = (encoding.skill_difficulty[skills] * (skills > 0)).sum(1) / np.maximum(
        df["n_skills"], 1
    )
    df["item_difficulty"] = encoding.item_difficulty[item]
    df["item_unseen"] = encoding.item_unseen[item]
    df["log_total_correct"] = np.log1p(df["total_correct"])
    df["log_total_wrong"] = np.log1p(df["total_attempts"] - df["total_correct"])
    df["log_skill_correct"] = np.log1p(df["skill_correct"])
    df["log_skill_wrong"] = np.log1p(df["skill_attempts"] - df["skill_correct"])
    df["log_total_hint"] = np.log1p(df["total_hint"])
    df["log_total_saw_answer"] = np.log1p(df["total_saw_answer"])
    df["count_bucket"] = count_bucket(df["skill_attempts"])
    df["position"] = df.groupby("student", sort=False).cumcount().astype("int32")

    same_student = df["student"].eq(df["student"].shift())
    df["leaky_gap_seconds"] = df["end_time"].diff().dt.total_seconds().where(same_student)
    df["lag_gap"] = df["session_gap"].shift().where(same_student, 0).astype("int8")
    return df.reset_index(drop=True)


def build_sequences(table, encoding: Encoding) -> dict[str, np.ndarray]:
    """Turn the feature table into padded per-student arrays for the sequence models.

    ``q_*`` arrays describe the interaction to predict at each position;
    ``h_*`` arrays describe the interaction just before it (zeros at position
    0), so a recurrent state at position t has seen interactions < t only.
    """
    students = table["student"].to_numpy()
    starts = np.flatnonzero(np.r_[True, students[1:] != students[:-1]])
    lengths = np.diff(np.r_[starts, len(table)])
    n, length = len(starts), int(lengths.max())
    position = table["position"].to_numpy()
    seq = np.repeat(np.arange(n), lengths)

    def pad(values, dtype, shift=False):
        values = np.asarray(values)
        out = np.zeros((n, length, *values.shape[1:]), dtype=dtype)
        if shift:
            keep = position < length - 1
            out[seq[keep], position[keep] + 1] = values[keep]
        else:
            out[seq, position] = values
        return out

    item = table["item"].to_numpy()
    correct = table["correct"].to_numpy(np.int64)  # int8 meluap saat dikali jumlah skill
    skills = encoding.item_skills[item]
    numeric = table[["item_difficulty", "item_unseen"]].to_numpy()
    history_numeric = np.column_stack(
        [
            numeric,
            table["hint_count"].clip(upper=config.MAX_HINT_COUNT) / config.MAX_HINT_COUNT,
            table["saw_answer"],
        ]
    )
    category = table[["session_gap", "skill_gap", "count_bucket"]].to_numpy()
    # Token interaksi = skill x benar/salah; soal multi-skill dirata-rata di model.
    interaction = np.where(skills > 0, skills + encoding.n_skills * correct[:, None], 0)
    return {
        "student": students[starts].astype(np.int32),
        "split": table["split"].to_numpy()[starts].astype(str),
        "row": pad(np.arange(len(table)) + 1, np.int32) - 1,  # -1 = padding
        "y": pad(correct, np.float32),
        "weight": pad(np.ones(len(table)), np.float32),
        "q_skills": pad(skills, np.int16),
        "q_item": pad(item, np.int16),
        "q_num": pad(numeric, np.float32),
        "q_cat": pad(category, np.int8),
        "h_inter": pad(interaction, np.int16, shift=True),
        "h_item": pad(item + (encoding.n_items + 1) * correct, np.int16, shift=True),
        "h_num": pad(history_numeric, np.float32, shift=True),
        "h_gap": pad(table["session_gap"].to_numpy(), np.int8, shift=True),
    }
