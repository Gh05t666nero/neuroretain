"""Satu kelas sintetis untuk demo web; tidak ada data siswa asli di sini."""

import numpy as np

from neuroretain import config
from neuroretain.inference import DAY, Predictor

MINUTE = 60.0


def build_class(
    predictor: Predictor, now: float, prefer: frozenset[int] = frozenset(), seed: int = config.SEED
) -> dict[str, list[dict]]:
    """Simulate a class's answer histories ending before ``now`` (POSIX seconds).

    Each student gets a general ability and a per-skill offset; an answer is
    correct with probability sigmoid(ability + offset - item difficulty).
    ``prefer`` narrows the class curriculum to those skill indices (the ones that have
    practice items). Returns student id -> events in time order, as ``Predictor`` reads.
    """
    rng = np.random.default_rng(seed)
    by_skill: dict[int, list[dict]] = {}
    for item in predictor.manifest["items"]:
        if not item["unseen"]:
            for index in item["skill_indices"]:
                by_skill.setdefault(index, []).append(item)
    by_elemen: dict[str, list[int]] = {}
    for skill in predictor.skills:
        if skill["skill_index"] in by_skill and (not prefer or skill["skill_index"] in prefer):
            by_elemen.setdefault(skill["elemen"], []).append(skill["skill_index"])
    # Kurikulum kelas: paling banyak lima skill per elemen, supaya tiap elemen terwakili.
    curriculum = [s for skills in by_elemen.values() for s in rng.permutation(skills)[:5]]

    students = {}
    for number in range(1, config.DEMO_STUDENTS + 1):
        ability = rng.normal(0.3, 0.9)
        offset = {s: rng.normal(0, 0.7) for s in curriculum}
        events = []
        for days_ago in sorted(rng.uniform(0.2, 28, size=rng.integers(5, 11)), reverse=True):
            time = now - days_ago * DAY
            for skill in rng.choice(curriculum, size=min(2, len(curriculum)), replace=False):
                for _ in range(rng.integers(3, 8)):
                    item = by_skill[skill][rng.integers(len(by_skill[skill]))]
                    p = 1 / (1 + np.exp(-(ability + offset[skill] - item["difficulty"])))
                    correct = bool(rng.random() < p)
                    time += rng.uniform(1, 4) * MINUTE
                    events.append(
                        {
                            "problem_id": item["problem_id"],
                            "correct": correct,
                            "end_time": float(round(min(time, now))),
                            "hint_count": 0 if correct else int(rng.integers(0, 3)),
                            "saw_answer": bool(not correct and rng.random() < 0.2),
                        }
                    )
        students[f"stu_{number:03d}"] = sorted(events, key=lambda e: e["end_time"])
    return students
