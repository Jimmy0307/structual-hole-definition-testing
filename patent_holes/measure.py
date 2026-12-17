"""Step 3: run every measure on every requested window, in parallel, one parquet file per window."""
from __future__ import annotations

import logging
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from .config import ANNUAL, RESULTS
from .ego_measures import ego_table
from .global_measures import global_table
from .networks import load

LOG = logging.getLogger(__name__)
SCORES = RESULTS / "scores"


def measure_window(layer: str, window: str) -> Path:
    net = load(layer, window)
    table = ego_table(net).merge(global_table(net), on="node_id")
    if layer == "assignee":
        table = table[table.degree > 0]  # assignees that never share a patent have no contacts and no holes
    out = SCORES / layer / f"{window}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(out, compression="zstd", index=False)
    return out


def run(layers: tuple[str, ...], windows: list[str], workers: int) -> None:
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ.setdefault(name, "2")
    if not (ANNUAL / "cohort.csv").is_file():
        raise FileNotFoundError("data/annual is missing; clone the full repository or run the 'raw' step")
    for layer in layers:
        for w in windows:
            (SCORES / layer / f"{w}.parquet").unlink(missing_ok=True)  # never verify scores from an earlier setting
    with ProcessPoolExecutor(workers) as pool:
        jobs = {pool.submit(measure_window, layer, w): (layer, w) for layer in layers for w in windows}
        for job in as_completed(jobs):
            if job.exception():
                pool.shutdown(wait=False, cancel_futures=True)
            job.result()
            LOG.info("measured %s %s", *jobs[job])


def scores(layer: str, window: str) -> pd.DataFrame:
    path = SCORES / layer / f"{window}.parquet"
    if not path.is_file():
        raise FileNotFoundError(f"{path} is missing; run the 'measure' step first")
    return pd.read_parquet(path)
