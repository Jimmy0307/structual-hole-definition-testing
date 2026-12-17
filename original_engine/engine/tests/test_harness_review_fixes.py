"""Regression tests for the independent-review defects (atomic write-once, corrupt commits, peak RSS, acceptance
defence in depth, pilot key, transient classification, relative native code paths, invalid plugins never omitted)."""
from __future__ import annotations

import copy
import errno
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import synthetic_env as se  # noqa: E402
import shb_cells as cells  # noqa: E402
import shb_io  # noqa: E402

PASS, GATE_FAIL, RESOURCE, TRANSIENT = 0, 3, 4, 5


def _prepare(env, cwd=None):
    proc = se.run_script(env, "prepare_cells.py")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _exec(env, method, window, run_index=0, *extra, extra_env=None):
    manifest_path = se.latest_manifest(env, method, window)
    run_id = se.read(manifest_path)["run_ids"][run_index]
    proc = se.run_script(env, "cell_exec.py", "--manifest", str(manifest_path), "--run-id", run_id, *extra, extra_env=extra_env)
    return proc, env["root"] / "attempts" / method / window / run_id


def _accept(env, method, window, config=None):
    args = ["--manifest", str(se.latest_manifest(env, method, window))]
    if config:
        cmd = [se.PYTHON, "-B", str(se.HARNESS / "accept_cells.py"), *args, "--config", str(config)]
        return subprocess.run(cmd, capture_output=True, text=True, env=se.child_env(env), timeout=300)
    return se.run_script(env, "accept_cells.py", *args)


def _pilot_runs(env, method="dummy_degree"):
    attempts = []
    for i in (0, 1):
        proc, attempt = _exec(env, method, "year_2016", i)
        assert proc.returncode == PASS, proc.stdout + proc.stderr
        attempts.append(attempt)
    return attempts


@pytest.fixture()
def env(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree", "dummy_pairs"))
    _prepare(env)
    return env


# -- 1. atomic write-once -------------------------------------------------------------------------------------------

def test_harness_write_once_is_atomic_and_exclusive(tmp_path, monkeypatch):
    target = tmp_path / "R.json"
    real_link = os.link

    def crash_before_publish(src, dst):
        raise KeyboardInterrupt("simulated crash between temp write and publish")

    monkeypatch.setattr(os, "link", crash_before_publish)
    with pytest.raises(KeyboardInterrupt):
        shb_io.write_once_bytes(target, b'{"a": 1}\n')
    assert not target.exists()  # never a truncated/partial file under the final name
    monkeypatch.setattr(os, "link", real_link)
    assert shb_io.write_once_bytes(target, b"one\n") is True
    assert shb_io.write_once_bytes(target, b"one\n") is False
    with pytest.raises(shb_io.GateFail):
        shb_io.write_once_bytes(target, b"two\n")
    assert target.read_bytes() == b"one\n"
    assert not list(tmp_path.glob("*.tmp-*"))

    def no_hardlinks(src, dst):
        raise OSError(errno.EPERM, "hard links unsupported")

    monkeypatch.setattr(os, "link", no_hardlinks)  # FAT/exFAT fallback stays exclusive
    assert shb_io.write_once_bytes(tmp_path / "F.json", b"x\n") is True
    with pytest.raises(shb_io.GateFail):
        shb_io.write_once_bytes(tmp_path / "F.json", b"y\n")


# -- 2. truncated commit on resume ------------------------------------------------------------------------------------

def test_harness_truncated_commit_is_quarantined_and_recomputed(env):
    proc, attempt = _exec(env, "dummy_degree", "year_2016", 0, "--max-chunks-this-process", "2")
    assert proc.returncode == TRANSIENT, proc.stdout + proc.stderr
    commit = attempt / "checkpoints" / "commit-000001.json"
    commit.write_bytes(commit.read_bytes()[:17])  # crash under an older non-atomic writer
    proc, attempt = _exec(env, "dummy_degree", "year_2016", 0)
    assert proc.returncode == PASS, proc.stdout + proc.stderr
    receipt = se.read(attempt / "EXECUTION_RECEIPT.json")
    quarantined = receipt["checkpoint_files_quarantined"]
    assert len(quarantined) == 1 and quarantined[0]["path"] == str(commit)
    assert Path(quarantined[0]["moved_to"]).is_file()  # kept, not deleted
    proc, attempt_b = _exec(env, "dummy_degree", "year_2016", 1)
    assert proc.returncode == PASS
    out_a = {o["kind"]: o["sha256"] for o in receipt["output_hashes"]}
    out_b = {o["kind"]: o["sha256"] for o in se.read(attempt_b / "EXECUTION_RECEIPT.json")["output_hashes"]}
    assert out_a == out_b


# -- 3. peak RSS --------------------------------------------------------------------------------------------------------

PEAK_SCRIPT = """
import sys
sys.path.insert(0, sys.argv[1])
import cell_exec
import psutil
base = psutil.Process().memory_info().rss
g = cell_exec.Guard({"max_wall_seconds": 100, "max_cpu_seconds": 100, "max_rss_bytes": base + 150 * 1024 * 1024}, lambda r: None)
blob = b"\\x01" * (400 * 1024 * 1024)
del blob  # current RSS falls back below the limit; the peak working set does not
reason = g.breach()
assert reason and reason.startswith("MAX_RSS_BYTES"), (reason, psutil.Process().memory_info())
print("OK")
"""


def test_harness_breach_uses_peak_working_set(tmp_path):
    script = tmp_path / "peak.py"
    script.write_text(PEAK_SCRIPT, encoding="utf-8")
    proc = subprocess.run([se.PYTHON, "-B", str(script), str(se.HARNESS)], capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0 and "OK" in proc.stdout, proc.stdout + proc.stderr


@pytest.mark.parametrize("field", ["peak_rss_bytes", "wall_seconds", "cpu_seconds"])
def test_harness_accept_rejects_recorded_usage_above_limits(env, field):
    attempts = _pilot_runs(env)
    path = attempts[0] / "EXECUTION_RECEIPT.json"
    receipt = se.read(path)
    if field == "peak_rss_bytes":
        receipt["resource_usage"][field] = receipt["resource_usage"]["limits"]["max_rss_bytes"] + 1
    else:
        receipt["timings"][field] = 1e9
    path.write_text(json.dumps(receipt), encoding="utf-8")
    proc = _accept(env, "dummy_degree", "year_2016")
    assert proc.returncode == RESOURCE and "RECORDED_RESOURCE_USAGE_ABOVE_MANIFEST_LIMITS" in proc.stdout, proc.stdout
    assert not list((env["root"] / "accepted").rglob("PILOT_ACCEPTANCE.json"))


# -- 4. acceptance defence in depth --------------------------------------------------------------------------------------

def test_harness_accept_rechecks_manifest_gates(env):
    _pilot_runs(env)
    path = se.latest_manifest(env, "dummy_degree", "year_2016")
    manifest = se.read(path)
    manifest["gates"]["domain"] = "FAIL"  # gates are outside the binding core; accept must still refuse
    path.write_text(json.dumps(manifest), encoding="utf-8")
    proc = _accept(env, "dummy_degree", "year_2016")
    assert proc.returncode == GATE_FAIL and "MANIFEST_GATE_NOT_PASS" in proc.stdout, proc.stdout


def test_harness_accept_rechecks_registry_gate(env, tmp_path):
    _pilot_runs(env)
    cfg = json.loads(Path(env["config"]).read_text(encoding="utf-8"))
    cfg["registry_gate"] = {"closure_validation_status": "SOMETHING_ELSE"}
    other = tmp_path / "config_strict_registry.json"
    other.write_text(json.dumps(cfg), encoding="utf-8")
    proc = _accept(env, "dummy_degree", "year_2016", config=other)
    assert proc.returncode == GATE_FAIL and "METHOD_REGISTRY_GATE_FAIL" in proc.stdout, proc.stdout


@pytest.mark.parametrize("field", ["network_fingerprint_sha256", "cohort_fingerprint_sha256"])
def test_harness_accept_rechecks_receipt_fingerprints(env, field):
    attempts = _pilot_runs(env)
    path = attempts[1] / "EXECUTION_RECEIPT.json"
    receipt = se.read(path)
    receipt[field] = "0" * 64
    path.write_text(json.dumps(receipt), encoding="utf-8")
    proc = _accept(env, "dummy_degree", "year_2016")
    assert proc.returncode == GATE_FAIL and "EXECUTION_FINGERPRINT_MISMATCH" in proc.stdout, proc.stdout


# -- 5. pilot key ------------------------------------------------------------------------------------------------------

def test_harness_pilot_key_binds_code_binding_and_attached_inputs(env):
    for method in ("dummy_degree", "dummy_pairs"):
        _pilot_runs(env, method)
        assert _accept(env, method, "year_2016").returncode == PASS
    root = env["root"]
    pilot = se.read(se.latest_manifest(env, "dummy_pairs", "year_2016"))
    production = se.read(se.latest_manifest(env, "dummy_pairs", "year_2017"))
    assert cells.pilot_accepted(root, pilot) is not None
    assert cells.pilot_accepted(root, production, pilot) is not None
    assert cells.pilot_accepted(root, production) is None  # a production manifest is never its own pilot
    changed_code = copy.deepcopy(pilot)
    changed_code["code_hashes"][-1]["sha256"] = "f" * 64
    assert cells.pilot_accepted(root, changed_code) is None
    changed_binding = copy.deepcopy(pilot)
    changed_binding["binding_sha256"] = "e" * 64
    assert cells.pilot_accepted(root, changed_binding) is None
    assert cells.pilot_accepted(root, production, changed_binding) is None
    changed_inputs = copy.deepcopy(pilot)
    changed_inputs["attached_domain_inputs"] = [{"path": "x", "sha256": "d" * 64}]
    assert cells.pilot_accepted(root, changed_inputs) is None
    prod_changed_code = copy.deepcopy(production)
    prod_changed_code["code_hashes"][-1]["sha256"] = "f" * 64
    assert cells.pilot_accepted(root, prod_changed_code, pilot) is None
    # C1 R2: a pilot holds a queue row, so its acceptance is also that window's production record
    assert (root / "accepted" / "dummy_pairs" / "year_2016" / "ACCEPTED_PRODUCTION_RESULT.json").is_file()


def test_harness_code_change_forces_fresh_pilot(env):
    _pilot_runs(env)
    assert _accept(env, "dummy_degree", "year_2016").returncode == PASS
    helper = env["root"] / "methods" / "_dummy_common.py"
    helper.write_text(helper.read_text(encoding="utf-8") + "\n# helper code changed\n", encoding="utf-8")
    _prepare(env)  # new code hashes -> new manifest versions for every unaccepted window
    # C1 (round 8 + R2): the accepted year_2016 is never re-prepared; the fresh pilot is the first unaccepted queue-row
    # window (year_2017), and year_2018 waits for it
    assert se.latest_manifest(env, "dummy_degree", "year_2016").parent.name == "v001"
    fresh = se.read(se.latest_manifest(env, "dummy_degree", "year_2017"))
    assert se.latest_manifest(env, "dummy_degree", "year_2017").parent.name == "v002" and fresh["cell_kind"] == "PILOT"
    assert se.latest_manifest(env, "dummy_degree", "year_2018").parent.name == "v002"
    proc, _ = _exec(env, "dummy_degree", "year_2018")
    assert proc.returncode == PASS, proc.stdout + proc.stderr
    proc = _accept(env, "dummy_degree", "year_2018")
    assert proc.returncode == GATE_FAIL and "PILOT_NOT_ACCEPTED" in proc.stdout, proc.stdout


# -- 7. transient classification -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("exc, expected", [
    (PermissionError(errno.EACCES, "sharing violation"), TRANSIENT),
    (OSError(errno.EBUSY, "busy"), TRANSIENT),
    (OSError(errno.EAGAIN, "again"), TRANSIENT),
    (FileExistsError(errno.EEXIST, "checkpoint race"), TRANSIENT),
    (OSError(errno.EIO, "io error"), GATE_FAIL),
    (OSError(errno.ENOSPC, "disk full"), GATE_FAIL),
    (OSError(errno.EINVAL, "invalid"), GATE_FAIL),
    (FileNotFoundError(errno.ENOENT, "missing"), GATE_FAIL),
])
def test_harness_transient_classification_is_narrow(exc, expected):
    assert shb_io.classify_exception(exc)[0] == expected


@pytest.mark.skipif(sys.platform != "win32", reason="winerror attribute is Windows-only")
def test_harness_windows_sharing_violation_is_transient():
    exc = OSError(None, "sharing violation", None, 32)
    assert shb_io.classify_exception(exc)[0] == TRANSIENT


# -- 10. relative native code path; invalid plugins never omitted -------------------------------------------------------

def _plugin_with_native(rel: str, sha: str, method_id: str) -> str:
    text = (se.PLUGINS / "dummy_degree.py").read_text(encoding="utf-8")
    text = text.replace('METHOD_ID = "dummy_degree"', f'METHOD_ID = "{method_id}"')
    return text.replace("SOURCE = C.SOURCE", f'SOURCE = {{**C.SOURCE, "native_code_sha256": {{{rel!r}: {sha!r}}}}}')


def test_harness_relative_native_path_resolved_against_native_base(tmp_path):
    native_base = tmp_path / "revision_like"
    native = native_base / "implementation_inventory_x" / "closure_x" / "native_fake.py"
    native.parent.mkdir(parents=True)
    native.write_text("def f():\n    return 1\n", encoding="utf-8")
    sha = hashlib.sha256(native.read_bytes()).hexdigest()
    env = se.build(tmp_path, plugins=("dummy_degree",), extra={"native_code_base": str(native_base)})
    rel = "implementation_inventory_x/closure_x/native_fake.py"
    (env["root"] / "methods" / "dummy_degree.py").write_text(_plugin_with_native(rel, sha, "dummy_degree"), encoding="utf-8")
    _prepare(env)  # run_script uses cwd=tmp, which is NOT the native base
    manifest = se.read(se.latest_manifest(env, "dummy_degree", "year_2017"))
    assert any(Path(r["path"]) == native and r["sha256"] == sha for r in manifest["code_hashes"])


def test_harness_invalid_plugin_is_counted_as_blocked_cells(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    (env["root"] / "methods" / "dummy_oraclefail.py").write_text(
        _plugin_with_native("missing/native_missing.py", "a" * 64, "dummy_oraclefail"), encoding="utf-8")
    summary = _prepare(env)
    assert summary["counts"]["blocked_new"] == 3 and summary["counts"]["blocked_total"] == 3
    assert summary["counts"]["plugins_invalid"] == 1
    import sv_planner  # noqa: PLC0415

    blocked = sv_planner.blocked_cells_summary(env["root"])  # this list is what progress.json shows
    assert sorted(b["window_id"] for b in blocked if b["method_id"] == "dummy_oraclefail") == list(se.WINDOWS)
    assert all(b["status"] == "BLOCKED_PLUGIN_INVALID" and b["codes"] == ["PLUGIN_NATIVE_CODE_MISSING"]
               for b in blocked if b["method_id"] == "dummy_oraclefail")
    again = _prepare(env)  # idempotent: kept, not re-created
    assert again["counts"]["blocked_new"] == 0 and again["counts"]["blocked_total"] == 3
