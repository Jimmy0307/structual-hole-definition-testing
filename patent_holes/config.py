"""Windows, folders and fixed parameters shared by every step."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
ANNUAL = ROOT / "data" / "annual"
REFERENCE = ROOT / "reference"
RESULTS = ROOT / "results"

YEARS = tuple(range(2016, 2026))
LAYERS = ("technology", "assignee")
MAIN_WINDOWS = ("year_2017", "pooled_2016_2025")
RAW_FILES = ("g_patent.tsv.zip", "g_cpc_current.tsv.zip", "g_assignee_disambiguated.tsv.zip")

# Analyst choices, fixed before the runs. Changing any of them changes HIS, MaxD or SHCE.
LOUVAIN_SEED = 20261203
LOUVAIN_RESOLUTION = 1.0
PAGERANK_DAMPING = 0.85
HIS_ALPHA = 0.3
SHCE_DELTA = 0.9
SHCE_DMAX = 10
BYPASS_RHO = 0.5
WALK_BETA_SHARE = 0.5
DENSE_LIMIT = 6000  # largest component for which SHCE, Q_bypass and Q_walk are solved (about 3 GB)


def window_years(window: str) -> tuple[int, ...]:
    """Years covered by a window id such as year_2017, rolling3_2016_2018 or pooled_2016_2025."""
    parts = window.split("_")
    first, last = int(parts[1]), int(parts[-1])
    years = tuple(range(first, last + 1))
    expected = {"year": 1, "rolling3": 3, "rolling5": 5, "pooled": len(YEARS)}.get(parts[0])
    if len(years) != expected or not set(years) <= set(YEARS):
        raise ValueError(f"unknown window: {window}")
    return years


def all_windows() -> list[str]:
    """The 25 windows of the study: 10 single years, 8 three-year, 6 five-year, 1 pooled."""
    out = [f"year_{y}" for y in YEARS]
    for span in (3, 5):
        out += [f"rolling{span}_{y}_{y + span - 1}" for y in YEARS if y + span - 1 <= YEARS[-1]]
    return [*out, f"pooled_{YEARS[0]}_{YEARS[-1]}"]
