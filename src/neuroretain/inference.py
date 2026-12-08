"""Antarmuka inferensi: riwayat seorang siswa -> peluang penguasaan per skill.

Hanya membutuhkan NumPy dan ONNX Runtime, supaya lapisan web bisa memakainya
tanpa memasang TensorFlow. Semua aturan encoding dibaca dari manifest.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import onnxruntime as ort

from neuroretain import config
from neuroretain.features import StudentState, count_bucket

DAY = 24 * config.HOUR


def _seconds(value) -> float:
    """Convert an ISO 8601 string, a datetime or POSIX seconds to POSIX seconds."""
    if isinstance(value, int | float):
        return float(value)
    moment = datetime.fromisoformat(value) if isinstance(value, str) else value
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.timestamp()


class Predictor:
    """Load an exported model directory and answer mastery queries."""

    def __init__(self, model_dir: str | Path) -> None:
        """Read ``manifest.json`` and open the ONNX model next to it."""
        model_dir = Path(model_dir)
        self.manifest = json.loads((model_dir / "manifest.json").read_text(encoding="utf-8"))
        self.session = ort.InferenceSession(str(model_dir / self.manifest["model"]["file"]))
        self.skills = self.manifest["skills"]
        self.n_skills = len(self.skills)
        self.skill_index = {s["skill_id"]: s["skill_index"] for s in self.skills}
        self.items = {item["problem_id"]: item for item in self.manifest["items"]}
        self.temperature = self.manifest["calibration"]["temperature"]

    def _item(self, event: dict) -> tuple[tuple[int, ...], float, float]:
        """Return (skill indices, difficulty, unseen flag) for a history event."""
        known = self.items.get(event.get("problem_id"))
        if known:
            return tuple(known["skill_indices"]), known["difficulty"], float(known["unseen"])
        # Soal di luar bank soal: cukup sebut skill-nya; kesulitannya diambil dari skill.
        skills = tuple(self.skill_index[s] for s in event["skill_ids"])
        difficulty = float(np.mean([self.skills[s - 1]["difficulty"] for s in skills]))
        return skills, difficulty, 1.0

    def encode_history(self, history: list[dict]) -> tuple[dict[str, np.ndarray], StudentState]:
        """Encode a history into the model's ``h_*`` inputs and the student's state.

        Position 0 of every array is the empty-history token; position t
        describes the t-th interaction in time order.
        """
        events = sorted(history, key=lambda e: _seconds(e["end_time"]))
        steps = len(events) + 1
        arrays = {
            "h_inter": np.zeros((1, steps, config.MAX_SKILLS_PER_ITEM), np.int32),
            "h_num": np.zeros((1, steps, 4), np.float32),
            "h_gap": np.zeros((1, steps), np.int32),
        }
        state = StudentState()
        for t, event in enumerate(events, start=1):
            skills, difficulty, unseen = self._item(event)
            time, correct = _seconds(event["end_time"]), int(event["correct"])
            hint, saw = int(event.get("hint_count", 0)), int(event.get("saw_answer", False))
            arrays["h_gap"][0, t] = state.features(skills, time)[0]
            arrays["h_inter"][0, t, : len(skills)] = [s + self.n_skills * correct for s in skills]
            arrays["h_num"][0, t] = (
                difficulty,
                unseen,
                min(hint, config.MAX_HINT_COUNT) / config.MAX_HINT_COUNT,
                saw,
            )
            state.update(skills, correct, hint, saw, time)
        return arrays, state

    def predict_mastery(
        self,
        history: list[dict],
        horizons_days: tuple[float, ...] = config.HORIZONS_DAYS,
        now=None,
    ) -> list[dict]:
        """Estimate mastery of every skill now and after each horizon.

        Args:
            history: one dict per finished interaction with ``problem_id`` (or
                ``skill_ids`` for an item outside the item bank), ``correct``
                (0/1), ``end_time`` (ISO 8601 or POSIX seconds) and optionally
                ``hint_count`` and ``saw_answer``.
            horizons_days: days after ``now`` at which to estimate mastery.
            now: reference time; defaults to the last interaction's end time.

        Returns:
            One dict per skill: identifiers, ``n_practice``,
            ``days_since_practice`` and ``mastery`` (horizon -> probability of
            a correct first attempt, averaged over the skill's known items;
            ``None`` when the item bank has no train-seen item for the skill).
            A skill with ``n_practice == 0`` has only a prior estimate.
        """
        arrays, state = self.encode_history(history)
        now = _seconds(now) if now is not None else (state.last_time or 0.0)
        bank = [item for item in self.items.values() if not item["unseen"]]
        q_skills = np.zeros((len(bank), config.MAX_SKILLS_PER_ITEM), np.int32)
        for row, item in enumerate(bank):
            q_skills[row, : len(item["skill_indices"])] = item["skill_indices"]
        q_num = np.array([[item["difficulty"], 0.0] for item in bank], np.float32)
        mastery = np.zeros((len(horizons_days), self.n_skills + 1))
        for h, horizon in enumerate(horizons_days):
            feats = np.array(
                [state.features(item["skill_indices"], now + horizon * DAY)[:3] for item in bank]
            )
            q_cat = np.column_stack([feats[:, 0], feats[:, 1], count_bucket(feats[:, 2])])
            arrays.update(q_skills=q_skills[None], q_num=q_num[None], q_cat=q_cat[None])
            feed = {}
            for spec in self.session.get_inputs():
                values = arrays[spec.name]
                if spec.name == "h_num":
                    values = values[..., : spec.shape[-1]]
                feed[spec.name] = values.astype(np.int32 if "int" in spec.type else np.float32)
            p = np.clip(self.session.run(None, feed)[0][0], 1e-6, 1 - 1e-6)
            p = 1 / (1 + np.exp(-np.log(p / (1 - p)) / self.temperature))
            total, count = np.zeros(self.n_skills + 1), np.zeros(self.n_skills + 1)
            for slot in range(config.MAX_SKILLS_PER_ITEM):
                np.add.at(total, q_skills[:, slot], p)
                np.add.at(count, q_skills[:, slot], 1)
            mastery[h] = total / np.maximum(count, 1)
        known = count > 0  # skill tanpa soal dikenal tidak punya perkiraan

        result = []
        for skill in self.skills:
            k = skill["skill_index"]
            last = state.skill_last.get(k)
            result.append(
                {
                    **{key: skill[key] for key in ("skill_id", "node_code", "node_name", "elemen")},
                    "n_practice": state.skill_attempts.get(k, 0),
                    "days_since_practice": None if last is None else (now - last) / DAY,
                    "mastery": {
                        str(d): float(mastery[h, k]) if known[k] else None
                        for h, d in enumerate(horizons_days)
                    },
                }
            )
        return result
