"""The published annual tables still describe the same patents and networks."""
from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from patent_holes import build_annual as build
from patent_holes.config import ANNUAL
from patent_holes.holes import hole_pairs
from patent_holes.networks import load

SIZES = {("technology", "year_2017"): (664, 44570, 169066), ("technology", "pooled_2016_2025"): (679, 88160, 141196),
         ("assignee", "year_2017"): (46260, 7754, 76439), ("assignee", "pooled_2016_2025"): (215981, 52252, 1713380)}


@pytest.mark.parametrize(("layer", "window"), SIZES)
def test_network_size(layer: str, window: str) -> None:
    net = load(layer, window)
    assert (len(net.ids), net.adj.nnz // 2, len(hole_pairs(net))) == SIZES[layer, window]


def test_cohort() -> None:
    cohort = pd.read_csv(ANNUAL / "cohort.csv").set_index("year")
    assert cohort.patents.sum() == 3_247_494
    assert cohort.patent_id_sha256[2017] == "773b0b84916d8dcebdcaf6e8ebad260f48dc260ad4af46f6decf4e84412cacc3"


def write(folder: Path, name: str, text: str) -> None:
    with zipfile.ZipFile(folder / name, "w") as z:
        z.writestr(name.removesuffix(".zip"), text)


def test_build_from_tiny_raw_files(tmp_path: Path) -> None:
    """Withdrawn, design and out-of-range patents are dropped; repeated codes count once; 1/(s-1) weights add up."""
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    write(raw, "g_patent.tsv.zip", "patent_id\tpatent_type\tpatent_date\twithdrawn\n1\tutility\t2016-01-05\t0\n2\tutility\t2017-03-07\t0\n"
          "3\tdesign\t2017-03-07\t0\n4\tutility\t2017-03-07\t1\n5\tutility\t2015-12-29\t0\n")
    write(raw, "g_cpc_current.tsv.zip", "patent_id\tcpc_group\n1\tA01B1/00\n1\tA01B1/02\n1\tB60L3/00\n2\tA01B1/00\n2\tB60L3/00\n2\tH04L9/00\n3\tG06F1/00\n")
    write(raw, "g_assignee_disambiguated.tsv.zip", "patent_id\tassignee_id\tdisambig_assignee_organization\n1\tx\tACME\n1\ty\t\n2\tx\tACME\n4\tz\tGONE\n")
    assert build.build(raw, out) == {"patents": 2, "technology_edges": 4, "assignee_memberships": 3, "assignees": 2}
    edges = pd.read_parquet(out / "technology_edges.parquet").set_index(["year", "u", "v"])
    assert edges.fractional_weight[2016, "A01B", "B60L"] == 1 and edges.fractional_weight[2017, "A01B", "B60L"] == 0.5
    assert load("assignee", "pooled_2016_2025", out).adj.nnz == 2
    assert list(pd.read_parquet(out / "assignee_names.parquet").name) == ["ACME", "(個人)"]
    assert np.array_equal(pd.read_csv(out / "cohort.csv").patents[:2], [1, 1])


def test_missing_raw_files_are_named(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="g_patent.tsv.zip"):
        build.build(tmp_path, tmp_path / "out")
