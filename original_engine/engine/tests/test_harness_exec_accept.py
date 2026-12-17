"""Harness tests: cell_exec (chunked/resumable, exit codes, receipts) and accept_cells (pilot x2, write-once, pruning)."""
from __future__ import annotations

import gzip
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import synthetic_env as se  # noqa: E402

PASS, ORACLE_FAIL, GATE_FAIL, RESOURCE, TRANSIENT = 0, 2, 3, 4, 5


def _prepare(env):
    proc = se.run_script(env, "prepare_cells.py")
    assert proc.returncode == 0, proc.stdout + proc.stderr


def _exec(env, method, window, run_index=0, *extra, extra_env=None):
    manifest_path = se.latest_manifest(env, method, window)
    run_id = se.read(manifest_path)["run_ids"][run_index]
    proc = se.run_script(env, "cell_exec.py", "--manifest", str(manifest_path), "--run-id", run_id, *extra, extra_env=extra_env)
    return proc, env["root"] / "attempts" / method / window / run_id


def _accept(env, method, window):
    return se.run_script(env, "accept_cells.py", "--manifest", str(se.latest_manifest(env, method, window)))


def _accept_pilot(env, method):
    for i in (0, 1):
        proc, _ = _exec(env, method, "year_2016", i)
        assert proc.returncode == PASS, proc.stdout + proc.stderr
    proc = _accept(env, method, "year_2016")
    assert proc.returncode == PASS, proc.stdout + proc.stderr


@pytest.fixture()
def env(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree", "dummy_oraclefail", "dummy_pairs"))
    env["upstream_digest"] = se.tree_digest(env["upstream"])
    _prepare(env)
    yield env
    assert se.tree_digest(env["upstream"]) == env["upstream_digest"]  # protected inputs never modified


def test_harness_exec_resume_receipt_and_canonical_hashes(env):
    proc, attempt = _exec(env, "dummy_degree", "year_2016", 0, "--max-chunks-this-process", "1")
    assert proc.returncode == TRANSIENT, proc.stdout + proc.stderr
    assert not (attempt / "EXECUTION_RECEIPT.json").exists()
    commits_before = sorted(p.name for p in (attempt / "checkpoints").rglob("commit-*.json"))
    assert len(commits_before) == 1
    proc, attempt = _exec(env, "dummy_degree", "year_2016", 0)
    assert proc.returncode == PASS, proc.stdout + proc.stderr
    receipt = se.read(attempt / "EXECUTION_RECEIPT.json")
    assert receipt["status"] == "PASS_PLUGIN_CELL_EXECUTION"
    assert receipt["oracle"]["status"] == "PASS"
    assert receipt["resource_usage"]["peak_rss_bytes"] > 0
    assert se.read(receipt["oracle_report"]["path"])["oracle"]["status"] == "PASS"
    kinds = {o["kind"]: o for o in receipt["output_hashes"]}
    assert set(kinds) == {"rows_jsonl_gz", "result_parquet"}
    gz = kinds["rows_jsonl_gz"]
    raw = Path(gz["path"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == gz["sha256"]
    assert hashlib.sha256(gzip.decompress(raw)).hexdigest() == gz["canonical_content_sha256"]
    rows = [json.loads(line) for line in gzip.decompress(raw).decode("utf-8").splitlines()]
    assert len(rows) == 14 and len({r["node_id"] for r in rows}) == 14
    # second, uninterrupted run is bit-identical to the resumed run
    proc, attempt_b = _exec(env, "dummy_degree", "year_2016", 1)
    assert proc.returncode == PASS, proc.stdout + proc.stderr
    kinds_b = {o["kind"]: o for o in se.read(attempt_b / "EXECUTION_RECEIPT.json")["output_hashes"]}
    for kind in kinds:
        assert (kinds[kind]["sha256"], kinds[kind]["canonical_content_sha256"]) == (kinds_b[kind]["sha256"], kinds_b[kind]["canonical_content_sha256"])


def test_harness_pilot_acceptance_prune_and_no_overwrite(env):
    _accept_pilot(env, "dummy_degree")
    root = env["root"]
    pilot_records = list((root / "accepted" / "dummy_degree" / "_pilot").rglob("PILOT_ACCEPTANCE.json"))
    assert len(pilot_records) == 1
    record_bytes = pilot_records[0].read_bytes()
    record = json.loads(record_bytes)
    assert record["status"] == "ACCEPTED_PILOT_REPRODUCIBILITY"
    data = [o for o in record["accepted_outputs"] if o["kind"] in ("rows_jsonl_gz", "result_parquet")]
    assert len(data) == 2 and all(o["canonical_content_sha256"] for o in data)
    assert any(o["kind"] == "oracle_report" for o in record["accepted_outputs"])
    # checkpoints of the accepted cell are pruned; receipts and outputs remain
    for attempt in (root / "attempts" / "dummy_degree" / "year_2016").iterdir():
        assert not (attempt / "checkpoints").exists()
        assert (attempt / "EXECUTION_RECEIPT.json").is_file()
    # re-accept is idempotent and never rewrites
    proc = _accept(env, "dummy_degree", "year_2016")
    assert proc.returncode == PASS and "ALREADY_ACCEPTED" in proc.stdout
    assert pilot_records[0].read_bytes() == record_bytes
    # C1 R2: the pilot window holds a queue row, so the pilot acceptance is also its (write-once) production record
    production = root / "accepted" / "dummy_degree" / "year_2016" / "ACCEPTED_PRODUCTION_RESULT.json"
    assert json.loads(production.read_text(encoding="utf-8"))["reproducibility"]["status"] == "PASS_IDENTICAL_OUTPUT_HASHES"


def test_harness_pilot_requires_two_runs(env):
    proc, _ = _exec(env, "dummy_degree", "year_2016", 0)
    assert proc.returncode == PASS
    proc = _accept(env, "dummy_degree", "year_2016")
    assert proc.returncode == GATE_FAIL, proc.stdout


def test_harness_production_requires_accepted_pilot(env):
    proc, _ = _exec(env, "dummy_degree", "year_2017")
    assert proc.returncode == PASS, proc.stdout + proc.stderr
    proc = _accept(env, "dummy_degree", "year_2017")
    assert proc.returncode == GATE_FAIL and "PILOT_NOT_ACCEPTED" in proc.stdout
    _accept_pilot(env, "dummy_degree")
    proc = _accept(env, "dummy_degree", "year_2017")
    assert proc.returncode == PASS, proc.stdout + proc.stderr
    accepted = env["root"] / "accepted" / "dummy_degree" / "year_2017" / "ACCEPTED_PRODUCTION_RESULT.json"
    record = se.read(accepted)
    assert record["status"] == "ACCEPTED_PRODUCTION_RESULT"
    assert record["queue_cell_id"] == "FX|dummy_degree|assignee_projection|year_2017"
    for output in record["accepted_outputs"]:
        assert hashlib.sha256(Path(output["path"]).read_bytes()).hexdigest() == output["sha256"]
        if output["kind"] != "oracle_report":
            assert output["canonical_content_sha256"]


def test_harness_pair_plugin_graph_level_and_attached_inputs(env):
    _accept_pilot(env, "dummy_pairs")
    proc, attempt = _exec(env, "dummy_pairs", "year_2018")
    assert proc.returncode == PASS, proc.stdout + proc.stderr
    receipt = se.read(attempt / "EXECUTION_RECEIPT.json")
    assert receipt["unit_level"] == "pair" and receipt["total_chunks"] == 1
    expected = hashlib.sha256(Path(env["attach"]).read_bytes()).hexdigest()
    assert any(rec["sha256"] == expected for rec in receipt["attached_domain_inputs"])
    assert _accept(env, "dummy_pairs", "year_2018").returncode == PASS


def test_harness_attached_input_tamper_is_gate_fail(env):
    Path(env["attach"]).write_bytes(b"tampered\n")
    proc, _ = _exec(env, "dummy_pairs", "year_2016")
    assert proc.returncode == GATE_FAIL, proc.stdout + proc.stderr
    env["upstream_digest"] = se.tree_digest(env["upstream"])  # this test changed it on purpose


def test_harness_plugin_tamper_is_gate_fail(env):
    plugin = env["root"] / "methods" / "dummy_degree.py"
    plugin.write_text(plugin.read_text(encoding="utf-8") + "\n# tampered after prepare\n", encoding="utf-8")
    proc, attempt = _exec(env, "dummy_degree", "year_2016")
    assert proc.returncode == GATE_FAIL, proc.stdout + proc.stderr
    assert not (attempt / "EXECUTION_RECEIPT.json").exists()


def test_harness_output_tamper_blocks_acceptance(env):
    proc, attempt = _exec(env, "dummy_degree", "year_2016", 0)
    assert proc.returncode == PASS
    proc, _ = _exec(env, "dummy_degree", "year_2016", 1)
    assert proc.returncode == PASS
    parquet = attempt / "results" / "RESULT.parquet"
    parquet.write_bytes(parquet.read_bytes() + b"x")
    proc = _accept(env, "dummy_degree", "year_2016")
    assert proc.returncode == GATE_FAIL, proc.stdout
    assert not list((env["root"] / "accepted").rglob("PILOT_ACCEPTANCE.json"))


def test_harness_oracle_fail_exit_2_and_not_acceptable(env):
    proc, attempt = _exec(env, "dummy_oraclefail", "year_2016", 0)
    assert proc.returncode == ORACLE_FAIL, proc.stdout + proc.stderr
    failure = se.read(sorted(attempt.glob("FAILURE_RECEIPT_*.json"))[-1])
    assert failure["exit_code"] == ORACLE_FAIL
    assert (attempt / "results" / "ORACLE_REPORT.json").is_file()
    assert _accept(env, "dummy_oraclefail", "year_2016").returncode == GATE_FAIL
    assert not (env["root"] / "accepted" / "dummy_oraclefail").exists()


def test_harness_rss_cap_exit_4(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",), extra={"caps": {"max_rss_bytes": 400 * 1024 * 1024}})
    _prepare(env)
    proc, attempt = _exec(env, "dummy_degree", "year_2016", extra_env={"SHB_TEST_ALLOC_MB": "700"})
    assert proc.returncode == RESOURCE, proc.stdout + proc.stderr
    failure = se.read(sorted(attempt.glob("FAILURE_RECEIPT_*.json"))[-1])
    assert failure["exit_code"] == RESOURCE and "RSS" in json.dumps(failure)
    assert not (attempt / "EXECUTION_RECEIPT.json").exists()
