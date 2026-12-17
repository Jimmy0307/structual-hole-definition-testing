"""Harness tests: write containment (nothing outside the sidecar root; extended-length Windows paths normalised)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import synthetic_env as se  # noqa: E402,F401  (puts harness on sys.path)
from shb_config import ensure_under_root, real_path  # noqa: E402
from shb_io import GateFail  # noqa: E402

EXT = "\\\\?\\"


def test_harness_real_path_strips_extended_prefix(tmp_path):
    plain = real_path(tmp_path)
    assert not str(real_path(EXT + str(plain))).startswith(EXT)
    assert real_path(EXT + str(plain)) == plain


def test_harness_ensure_under_root(tmp_path):
    cfg = {"root": str(tmp_path / "S")}
    inside = ensure_under_root(cfg, EXT + str(real_path(tmp_path / "S" / "attempts" / "x")))
    assert inside == real_path(tmp_path / "S" / "attempts" / "x")
    for bad in (tmp_path / "S_sibling" / "a", tmp_path / "S" / ".." / "p0" / "a", tmp_path):
        with pytest.raises(GateFail):
            ensure_under_root(cfg, bad)
