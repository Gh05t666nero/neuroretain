"""Tulis daftar run pelatihan (JSON) untuk neuroretain.train.

Tahap 1: python scripts/make_runs.py 1 > runs.json
Tahap 2: python scripts/make_runs.py 2 --cell gru --hidden 128 --dropout 0.2 > runs.json
Pilihan tahap 2 diambil dari AUC validasi tahap 1 (lihat notebook 04).
"""

import argparse
import json

SEEDS = (42, 43, 44)


def run(level, cell="gru", head="mlp", item_id=False, hidden=128, dropout=0.2, seed=42) -> dict:
    name = f"{level}_{cell}_{head}{'_id' if item_id else ''}_h{hidden}_d{dropout}_s{seed}"
    return {
        "name": name, "level": level, "cell": cell, "head": head, "item_id": item_id,
        "hidden": hidden, "dropout": dropout, "seed": seed,
    }  # fmt: skip


def phase1() -> list[dict]:
    # Perbandingan sel pada tingkat "skill" (DKT klasik), tiga seed per sel.
    runs = [run("skill", cell=c, seed=s) for c in ("simple_rnn", "lstm", "gru") for s in SEEDS]
    # Pencarian kecil pada tingkat "item": hidden x dropout, satu seed.
    runs += [run("item", hidden=h, dropout=d) for h in (64, 128) for d in (0.0, 0.2)]
    return runs


def phase2(cell: str, hidden: int, dropout: float) -> list[dict]:
    chosen = {"cell": cell, "hidden": hidden, "dropout": dropout}
    runs = []
    for seed in SEEDS:
        runs += [
            run("item", seed=seed, **chosen),
            run("time", seed=seed, **chosen),
            run("time", head="monotone", seed=seed, **chosen),
            run("time", item_id=True, seed=seed, **chosen),
            run("time", seed=seed, **{**chosen, "cell": "attention"}),
        ]
    return runs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", type=int, choices=(1, 2))
    parser.add_argument("--cell", default="gru")
    parser.add_argument("--hidden", type=int, default=128)
    parser.add_argument("--dropout", type=float, default=0.2)
    args = parser.parse_args()
    runs = phase1() if args.phase == 1 else phase2(args.cell, args.hidden, args.dropout)
    print(json.dumps(runs, indent=1))
