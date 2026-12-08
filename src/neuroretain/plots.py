"""Gaya gambar bersama untuk semua notebook, supaya laporan tampak seragam."""

from pathlib import Path

import matplotlib.pyplot as plt
from cycler import cycler

from neuroretain import config

# Urutan warna kategori tetap; warna mengikuti entitas, bukan peringkatnya.
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SEQUENTIAL = "Blues"
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"


def use_style() -> None:
    """Apply the shared matplotlib style."""
    plt.rcParams.update(
        {
            "axes.prop_cycle": cycler(color=COLORS),
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.edgecolor": "#c2c2c2",
            "axes.labelcolor": MUTED,
            "axes.titlecolor": INK,
            "axes.titlesize": 11,
            "axes.titleweight": "bold",
            "axes.titlelocation": "left",
            "axes.grid": True,
            "axes.axisbelow": True,
            "grid.color": GRID,
            "grid.linewidth": 0.8,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "lines.linewidth": 2,
            "lines.markersize": 6,
            "legend.frameon": False,
            "figure.dpi": 110,
            "savefig.dpi": 200,
            "savefig.bbox": "tight",
        }
    )


def save(fig, name: str) -> Path:
    """Save a figure under ``reports/figures`` and return its path."""
    config.FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    path = config.FIGURES_DIR / f"{name}.png"
    fig.savefig(path)
    return path
