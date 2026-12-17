"""Maintainer tool: copy the original engine (code, settings, reports) into original_engine/ for provenance.

The archive documents how the accepted results were made. It is not needed for, or used by, run.py.
Usage: python tools/archive_original.py <STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202 folder>
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "original_engine"
ENGINE = "revision_20261203/implementation_inventory_20261204/offline_engineering_20261207/offline_supervisor_20261208"
RUN = f"{ENGINE}/v4_disagreement/runs/v4_20261214_r2"
CODE, TEXT = {".py", ".ps1", ".yaml", ".yml", ".toml"}, {".md"}
SKIP = {"__pycache__", "backup", "staging", "literature", "logs", "state", "checkpoints", "attempts", "cells", "accepted"}
# (source folder, target folder, suffixes, look in subfolders)
FOLDERS = [
    (f"{ENGINE}/methods", "engine/methods", CODE | TEXT, True), (f"{ENGINE}/harness", "engine/harness", CODE | TEXT, True),
    (f"{ENGINE}/supervisor", "engine/supervisor", CODE | TEXT, True), (f"{ENGINE}/networks/builders", "engine/network_builders", CODE, True),
    (f"{ENGINE}/networks", "engine/network_builders", TEXT | {".csv"}, False), (f"{ENGINE}/tests", "engine/tests", CODE | TEXT, True),
    (f"{ENGINE}/docs", "engine/docs", TEXT, True), (f"{ENGINE}/p4_definitions", "engine/definitions", TEXT, True),
    (f"{ENGINE}/methods_decisions", "engine/method_decisions", TEXT, False), (f"{ENGINE}/registry/scripts", "engine/registry_scripts", CODE, True),
    (f"{RUN}/scripts", "comparison_v4/scripts", CODE, True), (f"{RUN}/config", "comparison_v4/config", CODE | {".json"}, True),
    (f"{RUN}/tests", "comparison_v4/tests", CODE, True),
    (RUN, "comparison_v4/reports", TEXT, False), ("revision_20261203", "first_version/code", CODE, True), ("revision_20261203", "first_version/reports", TEXT, False),
    (".", "first_version/protocol", TEXT, False)]
FILES = {f"{ENGINE}/p4_report/P4_STAGE_REPORT_V3_4_1_ZH.md": "engine/docs", f"{RUN}/V4_TEMPORAL_ROBUSTNESS.csv": "comparison_v4/tables",
         f"{RUN}/V4_DEGREE_SENSITIVITY.csv": "comparison_v4/tables", f"{RUN}/V4_FAMILY_SIMILARITY.csv": "comparison_v4/tables",
         f"{RUN}/V4_METHOD_BINDING_AUDIT.csv": "comparison_v4/tables", f"{RUN}/V4_NETWORK_VARIANT_SCOPE.csv": "comparison_v4/tables"}


def main(source: Path) -> None:
    if OUT.exists() and any(p.name != "README.md" for p in OUT.iterdir()):
        raise SystemExit(f"{OUT} already has content; empty it first")
    count = 0
    for folder, target, suffixes, deep in FOLDERS:
        root = source / folder
        for path in root.rglob("*") if deep else root.glob("*"):
            relative = path.relative_to(root)
            inner = folder == "revision_20261203" and relative.parts[0] == "implementation_inventory_20261204" and len(relative.parts) > 2
            if path.is_file() and path.suffix in suffixes and not SKIP & set(relative.parts) and not inner:
                destination = OUT / target / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, destination)
                count += 1
    for file, target in FILES.items():
        (OUT / target).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / file, OUT / target / Path(file).name)
    print(count + len(FILES), "files")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
