"""Gaya gambar bersama untuk notebook, supaya semua gambar tampak seragam."""

from pathlib import Path

import matplotlib.pyplot as plt
from cycler import cycler
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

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
    """Save a figure under ``docs/figures`` and return its path."""
    config.FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    path = config.FIGURES_DIR / f"{name}.png"
    fig.savefig(path)
    return path


def num(value: float, digits: int = 3) -> str:
    """Format a number the Indonesian way: decimal comma, thousands dot."""
    return f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))


def box(ax, x, y, text, width=2.2, height=0.8, color=COLORS[0], fill="white") -> None:
    """Draw a labelled block centred at (x, y) for a diagram."""
    ax.add_patch(
        FancyBboxPatch(
            (x - width / 2, y - height / 2),
            width,
            height,
            boxstyle="round,pad=0.02,rounding_size=0.08",
            facecolor=fill,
            edgecolor=color,
            linewidth=1.4,
        )
    )
    ax.text(x, y, text, ha="center", va="center", fontsize=9, color=INK)


def arrow(ax, start, end, text="", color=MUTED, bend=0.0, offset=(0.0, 0.14)) -> None:
    """Draw an arrow from ``start`` to ``end`` with an optional label near its middle."""
    ax.add_patch(
        FancyArrowPatch(
            start,
            end,
            connectionstyle=f"arc3,rad={bend}",
            arrowstyle="-|>",
            mutation_scale=13,
            color=color,
            linewidth=1.3,
        )
    )
    if text:
        x, y = (start[0] + end[0]) / 2 + offset[0], (start[1] + end[1]) / 2 + offset[1]
        ax.text(x, y, text, ha="center", va="center", fontsize=8, color=INK)
