"""Harness tests: prepare_cells (manifests, BLOCKED domain, registry gate, preflight caps, idempotent versioning)."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import synthetic_env as se  # noqa: E402

ALL = ("dummy_degree", "dummy_domainfail", "dummy_ineligible", "dummy_pairs")


def _prepare(env):
    proc = se.run_script(env, "prepare_cells.py")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_harness_prepare_manifests_blocked_and_ineligible(tmp_path):
    env = se.build(tmp_path, plugins=ALL)
    before = se.tree_digest(env["upstream"])
    _prepare(env)
    root = env["root"]
    for window in se.WINDOWS:
        manifest = se.read(se.latest_manifest(env, "dummy_degree", window))
        assert manifest["unit_level"] == "node"
        assert set(manifest["gates"]) >= {"source", "cohort", "network", "method", "domain", "resource", "pre_run", "queue"}
        limits = manifest["resource_limits"]
        assert limits["max_rss_bytes"] == 4 * 1024 ** 3 and limits["max_wall_seconds"] == 1800
        assert limits["max_cpu_seconds"] == 1800 and limits["parallel_workers"] == 1
        vdir = se.latest_manifest(env, "dummy_degree", window).parent
        assert se.read(vdir / "RESOURCE_PREFLIGHT.json")["status"] == "PASS_BOUNDED_RESOURCE_PREFLIGHT"
        assert se.read(vdir / "PRE_RUN_CONTRACT.json")["status"] == "PASS_PRE_RUN_CONTRACT"
    pilot = se.read(se.latest_manifest(env, "dummy_degree", "year_2016"))
    assert pilot["cell_kind"] != se.read(se.latest_manifest(env, "dummy_degree", "year_2017"))["cell_kind"]
    # failed domain_check -> BLOCKED receipt with the plugin's code, no manifest
    blocked = list((root / "cells" / "dummy_domainfail").rglob("BLOCKED_RECEIPT.json"))
    assert len(blocked) == 3
    for path in blocked:
        record = se.read(path)
        assert record["status"] == "BLOCKED_DOMAIN"
        assert any(code.startswith("DOMAIN_INPUT_NOT_AVAILABLE") for code in record["codes"])
        assert not (path.parent / "CELL_MANIFEST.json").exists()
    # registry gate: ineligible method gets no cell, decision recorded
    assert not (root / "cells" / "dummy_ineligible").exists()
    decisions = next((root / "registry").glob("LANE_METHOD_DECISIONS_*.csv"))
    rows = {r["method_id"]: r for r in csv.DictReader(decisions.open(encoding="utf-8"))}
    assert "dummy_ineligible" in rows
    assert se.tree_digest(env["upstream"]) == before  # protected upstream untouched


def test_harness_prepare_attach_domain_inputs_recorded(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_pairs",))
    _prepare(env)
    manifest = se.read(se.latest_manifest(env, "dummy_pairs", "year_2017"))
    assert manifest["unit_level"] == "pair"
    attached = manifest["attached_domain_inputs"]
    expected = hashlib.sha256(Path(env["attach"]).read_bytes()).hexdigest()
    assert any(rec["sha256"] == expected and Path(rec["path"]) == Path(env["attach"]) for rec in attached)


def test_harness_prepare_attach_missing_is_blocked(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_pairs",))
    proc = se.run_script(env, "prepare_cells.py", extra_env={"SHB_TEST_ATTACH_FILE": str(tmp_path / "missing.bin")})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    blocked = list((env["root"] / "cells" / "dummy_pairs").rglob("BLOCKED_RECEIPT.json"))
    assert blocked and all(se.read(p)["status"] == "BLOCKED_DOMAIN" for p in blocked)


def test_harness_prepare_idempotent_then_new_version(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    first = _prepare(env)
    assert first["counts"]["created"] == 3
    v1 = se.latest_manifest(env, "dummy_degree", "year_2017")
    v1_bytes = v1.read_bytes()
    second = _prepare(env)
    assert second["counts"]["created"] == 0 and second["counts"]["kept"] == 3
    assert se.latest_manifest(env, "dummy_degree", "year_2017") == v1
    plugin = env["root"] / "methods" / "dummy_degree.py"
    plugin.write_text(plugin.read_text(encoding="utf-8") + "\n# changed input\n", encoding="utf-8")
    third = _prepare(env)
    assert third["counts"]["created"] == 3
    v2 = se.latest_manifest(env, "dummy_degree", "year_2017")
    assert v2 != v1 and v2.parent.name == "v002"
    assert v1.read_bytes() == v1_bytes  # never overwritten


def test_harness_prepare_preflight_fails_over_cap(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",), extra={"caps": {"max_rss_bytes": 10_000_000}})
    _prepare(env)
    cell = env["root"] / "cells" / "dummy_degree" / "year_2017"
    preflight = next(cell.rglob("RESOURCE_PREFLIGHT.json"))
    assert se.read(preflight)["status"].startswith("FAIL")
    assert next(cell.rglob("BLOCKED_RECEIPT.json"))
    assert not list(cell.rglob("CELL_MANIFEST.json"))
