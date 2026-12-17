"""V3.4.1 hotfix: the prepare context cache is keyed by the method-specific input-binding identity.

Production defect (2026-12-12, V3.4 R2 live): every citation S_OR method prepared after HIS in one prepare run reused
HIS's cached window context, so its manifest recorded network_binding.input_layer_binding.method_id = "HIS" and exec
failed closed with WINDOW_BINDING_CHANGED_SINCE_PREPARE.  These tests reproduce that shape on the synthetic sidecar env
(three methods bound to ONE input network key on the same windows, prepared in ONE run) and cover the round-13 release
gates: multi-method prepare, cache hit / miss both ways, binding version change, crash / resume, re-prepare of stale
foreign-binding manifests (old jobs superseded / kept blocked, never reused) and accepted cells never re-prepared.
Synthetic env only.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import m2_fixture  # noqa: E402,F401
import sidecar_env as sc  # noqa: E402
import synthetic_env as se  # noqa: E402

import shb_bindings as bind  # noqa: E402
import shb_cells as cells  # noqa: E402
import shb_input_binding as inbind  # noqa: E402
from shb_io import GateFail, canonical_sha256  # noqa: E402
from sv_planner import plan  # noqa: E402
from sv_store import BLOCKED, PENDING, JobStore  # noqa: E402
from test_v34_integration_harness import BASE, BIND_ROW, KEY, _sha, _variant_network, _write_bindings, _write_shard  # noqa: E402

METHODS = ("dummy_layer_und", "dummy_layer_und_b", "dummy_layer_und_c")
WINDOWS = ("year_2017", "year_2018")  # BASE has no 2016 network in the fixture
PILOT = "year_2017"

# Runs the production prepare CLI in a child process with one patch: CRASH_AFTER=n hard-kills the process (os._exit)
# right after creating the version directory of the (n+1)-th bound cell (torn write, nothing recorded);
# V34_CACHE_KEY=1 restores the V3.4 R2 (defective) context-cache key to reproduce the production manifests.
DRIVER = r'''
import os, sys
sys.path.insert(0, os.environ["SHB_HARNESS_DIR"])
import prepare_cells as pc
from shb_io import GateFail

bound = set(os.environ["BOUND_GROUPS"].split(","))
crash_after = int(os.environ.get("CRASH_AFTER", "-1"))
calls = [0]
original = pc.prepare_cell

def crashing(cfg, module, core, graph_cache, disk):
    if core["cell_group"] in bound:
        if 0 <= crash_after <= calls[0]:
            root = pc.root(cfg)
            version = pc.cells.next_version(root, core["cell_group"], core["window_id"])
            pc.cells.version_dir(root, core["cell_group"], core["window_id"], version).mkdir(parents=True)
            os._exit(9)
        calls[0] += 1
    return original(cfg, module, core, graph_cache, disk)

def v34_get(self, group, window_id):  # V3.4 R2 key: (sidecar_lane, input_key, window_id) -- no binding identity
    sidecar_lane = pc.bind.is_sidecar(group["lane"])
    input_key = group.get("input_key") or group["layer"]
    key = (sidecar_lane, input_key if sidecar_lane else "", window_id)
    if key not in self.cache:
        try:
            if sidecar_lane:
                self.cache[key] = pc.bind.build_sidecar_context(self.cfg, self.index, input_key, window_id, group.get("input_binding"))
            else:
                self.cache[key] = pc.bind.build_window_context(self.cfg, window_id, None)
        except GateFail as exc:
            self.cache[key] = exc
    value = self.cache[key]
    if isinstance(value, GateFail):
        raise value
    return value

pc.prepare_cell = crashing
if os.environ.get("V34_CACHE_KEY") == "1":
    pc.ContextCache.get = v34_get
sys.exit(pc.main(sys.argv[1:]))
'''


def _gid(method: str) -> str:
    return cells.cell_group(method, BASE, True)


def _env(tmp_path: Path) -> dict:
    """Sidecar env + 2 extra copies of dummy_layer_und; all three bound to ONE variant key on BASE (citation S_OR shape)."""
    rows = {**sc.ROWS, **{m: [(BASE, w) for w in WINDOWS] for m in METHODS[1:]}}
    env = sc.build(tmp_path, rows=rows)
    root = Path(env["root"])
    source = (root / "methods" / "dummy_layer_und.py").read_text(encoding="utf-8")
    for method in METHODS[1:]:
        (root / "methods" / f"{method}.py").write_text(
            source.replace('METHOD_ID = "dummy_layer_und"', f'METHOD_ID = "{method}"'), encoding="utf-8")
    registry = Path(env["cfg"]["registry_path"])
    with registry.open("a", newline="", encoding="utf-8") as stream:
        for method in METHODS[1:]:
            stream.write(f"{method},IMPLEMENTED_VALIDATED,VERIFIED,PASS_METHOD_SPECIFIC\n")
    _write_shard(root, [_variant_network(root, w) for w in WINDOWS])
    cfg = {**env["cfg"], "registry_sha256": _sha(registry),
           "input_layer_bindings": _write_bindings(root, [{**BIND_ROW, "method_id": m} for m in METHODS])}
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    cfg["registry_addendum_sha256"] = sc.write_addendum({**env, "cfg": cfg}, [sc.addendum_row({**env, "cfg": cfg})])
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    return {**env, "cfg": cfg}


def _prepare(env: dict, **extra: str) -> subprocess.CompletedProcess:
    if not extra:
        result = se.run_script(env, "prepare_cells.py")
        assert result.returncode == 0, result.stdout + result.stderr
        return result
    driver = Path(env["tmp"]) / "prepare_driver.py"
    driver.write_text(DRIVER, encoding="utf-8")
    child = se.child_env(env, SHB_HARNESS_DIR=str(se.HARNESS), BOUND_GROUPS=",".join(_gid(m) for m in METHODS), **extra)
    return subprocess.run([se.PYTHON, "-B", str(driver), "--config", str(env["config"])], capture_output=True, text=True,
                          env=child, timeout=300, cwd=str(env["tmp"]))


def _manifests(root: Path) -> dict[tuple[str, str], list[tuple[int, dict]]]:
    """(method, window) -> [(version, manifest)] of every COMPLETE manifest of the bound groups."""
    out: dict[tuple[str, str], list[tuple[int, dict]]] = {}
    for method in METHODS:
        for window in WINDOWS:
            for version, vdir in cells.version_dirs(root, _gid(method), window):
                if (vdir / cells.MANIFEST_NAME).is_file():
                    manifest = json.loads((vdir / cells.MANIFEST_NAME).read_text(encoding="utf-8"))
                    out.setdefault((method, window), []).append((version, manifest))
    return out


def _latest(root: Path, method: str, window: str) -> tuple[int, Path, dict]:
    latest = cells.latest_complete(root, _gid(method), window)
    assert latest is not None and latest[2] == "MANIFEST", (method, window, latest)
    return latest[0], latest[1] / cells.MANIFEST_NAME, json.loads((latest[1] / cells.MANIFEST_NAME).read_text(encoding="utf-8"))


def _recorded_binding(manifest: dict) -> dict:
    return manifest["network_binding"][inbind.CORE_KEY]


def _queue_row(cfg: dict, manifest: dict) -> dict | None:
    queue = {r["queue_id"]: r for r in bind.load_queue(cfg)[0]}
    return queue.get(manifest["queue_binding"].get("queue_cell_id"))


def _assert_own_binding(cfg: dict, method: str, manifest: dict) -> None:
    current = inbind.resolve(cfg, method, BASE)
    assert manifest["method_id"] == method
    assert _recorded_binding(manifest)["method_id"] == method
    assert _recorded_binding(manifest) == inbind.contract_view(current) == inbind.contract_view(manifest[inbind.CORE_KEY])
    bind.verify_window_context(cfg, manifest, _queue_row(cfg, manifest))  # the exec / accept gate


# ---------------------------------------------------------------------------------------------------------------------
# unit level: key identity, hit / miss both ways, binding version change, foreign context refused
# ---------------------------------------------------------------------------------------------------------------------
def _fake_cache(monkeypatch):
    import prepare_cells as pc  # noqa: PLC0415

    built: list[tuple[str, str, str | None]] = []

    def fake_build(cfg, index, layer, window_id, binding=None):
        built.append((layer, window_id, (binding or {}).get("method_id")))
        return {"window_id": window_id, "network_binding": ({inbind.CORE_KEY: inbind.contract_view(binding)} if binding else {})}

    monkeypatch.setattr(pc.bind, "build_sidecar_context", fake_build)
    return pc, pc.ContextCache({}, None), built


def _binding(method: str, **row: str) -> dict:
    full = {**BIND_ROW, "method_id": method, **row}
    return {"schema": inbind.SCHEMA, **{c: full[c] for c in inbind.COLUMNS}, "row_sha256": canonical_sha256(full),
            "bindings_path": "x", "bindings_sha256": "0" * 64}


def _group(method: str, binding: dict | None) -> dict:
    return {"group": _gid(method), "method_id": method, "layer": BASE, "input_key": KEY if binding else None,
            "input_binding": binding, "lane": {"lane_id": "SIDECAR_NETWORK_P3", "network_source": bind.SIDECAR_LANE_SOURCE}}


def test_v341_cache_key_is_the_method_specific_binding_identity():
    import prepare_cells as pc  # noqa: PLC0415

    a, b = _binding("HIS"), _binding("efficiency")
    assert a["input_network_key"] == b["input_network_key"]  # same shared input network (citation S_OR shape)
    assert pc.binding_identity(a) != pc.binding_identity(b)  # ... but never the same key
    assert pc.binding_identity(a) == pc.binding_identity({**a, "bindings_path": "elsewhere", "bindings_sha256": "1" * 64})
    assert pc.binding_identity(None) is None
    assert pc.binding_identity(_binding("HIS", binding_kind="CHANGED")) != pc.binding_identity(a)  # version change


def test_v341_context_cache_hit_and_miss_both_ways(monkeypatch):
    pc, cache, built = _fake_cache(monkeypatch)
    a, b = _binding("HIS"), _binding("efficiency")
    first = cache.get(_group("HIS", a), "year_2016")  # miss
    assert cache.get(_group("HIS", a), "year_2016") is first  # hit: same method, same window
    other = cache.get(_group("efficiency", b), "year_2016")  # miss: same input key + window, other method
    assert other is not first and _recorded_binding(other)["method_id"] == "efficiency"
    assert cache.get(_group("HIS", a), "year_2016") is first  # hit again: back to the first method, never the other
    assert cache.get(_group("efficiency", b), "year_2016") is other
    cache.get(_group("HIS", a), "year_2017")  # miss: other window
    cache.get(_group("dummy_layer_und", None), "year_2016")  # miss: unbound group, own key (identity None)
    assert (cache.hits, cache.misses) == (3, 4)
    assert built == [(KEY, "year_2016", "HIS"), (KEY, "year_2016", "efficiency"), (KEY, "year_2017", "HIS"),
                     (BASE, "year_2016", None)]


def test_v341_binding_version_change_invalidates_cached_context(monkeypatch):
    _pc, cache, built = _fake_cache(monkeypatch)
    old = _binding("HIS")
    new = _binding("HIS", binding_kind="CHANGED")
    first = cache.get(_group("HIS", old), "year_2016")
    second = cache.get(_group("HIS", new), "year_2016")  # same method / key / window, new row sha -> rebuilt
    assert len(built) == 2 and second is not first
    assert _recorded_binding(second)["row_sha256"] == new["row_sha256"] != old["row_sha256"]


def test_v341_foreign_context_in_cache_is_refused(monkeypatch):
    pc, cache, _built = _fake_cache(monkeypatch)
    a, b = _binding("HIS"), _binding("efficiency")
    foreign = cache.get(_group("HIS", a), "year_2016")
    key = (True, KEY, "year_2016", pc.binding_identity(b))
    cache.cache[key] = foreign  # a defect elsewhere must still fail closed, never write a foreign binding
    with pytest.raises(GateFail) as exc:
        cache.get(_group("efficiency", b), "year_2016")
    assert exc.value.code == "CONTEXT_CACHE_FOREIGN_BINDING"


# ---------------------------------------------------------------------------------------------------------------------
# integration: production CLIs on the synthetic env
# ---------------------------------------------------------------------------------------------------------------------
def test_v341_multi_method_prepare_one_run_then_exec_twice_and_accept_each(tmp_path):
    env = _env(tmp_path)
    root = Path(env["root"])
    result = _prepare(env)  # ONE prepare run, all three bound groups on the same windows
    summary = json.loads(Path(json.loads(result.stdout.strip().splitlines()[-1])["summary_path"]).read_text(encoding="utf-8"))
    assert summary["context_cache"]["misses"] >= len(METHODS) * len(WINDOWS)
    cfg = sc.load_cfg(env)
    identities = set()
    for method in METHODS:
        for window in WINDOWS:
            _version, _path, manifest = _latest(root, method, window)
            _assert_own_binding(cfg, method, manifest)
            identities.add((window, _recorded_binding(manifest)["row_sha256"]))
    assert len(identities) == len(METHODS) * len(WINDOWS)  # no two methods share a recorded binding
    for method in METHODS:  # exec both pilot runs through cell_exec's gate verification, then accept
        _version, path, manifest = _latest(root, method, PILOT)
        assert manifest["cell_kind"] == cells.KIND_PILOT
        for run_id in manifest["run_ids"]:
            proc = se.run_script(env, "cell_exec.py", "--manifest", str(path), "--run-id", run_id)
            assert proc.returncode == 0, (method, run_id, proc.stdout + proc.stderr)
        proc = se.run_script(env, "accept_cells.py", "--manifest", str(path))
        assert proc.returncode == 0, (method, proc.stdout + proc.stderr)
        assert (cells.accepted_cell_dir(root, _gid(method), PILOT) / cells.ACCEPTED_NAME).is_file()


def test_v341_crash_mid_group_then_resume_writes_no_stale_or_duplicate_manifest(tmp_path):
    env = _env(tmp_path)
    root = Path(env["root"])
    crashed = _prepare(env, CRASH_AFTER="3")  # 4th bound cell: the second window of the second bound group
    assert crashed.returncode == 9, crashed.stdout + crashed.stderr
    before = _manifests(root)
    assert sum(len(v) for v in before.values()) == 3  # two groups started, one torn version directory left behind
    torn = [(m, w) for m in METHODS for w in WINDOWS
            if any(not (vdir / cells.MANIFEST_NAME).is_file() and not (vdir / cells.BLOCKED_NAME).is_file()
                   for _v, vdir in cells.version_dirs(root, _gid(m), w))]
    assert len(torn) == 1
    _prepare(env)  # resume
    cfg = sc.load_cfg(env)
    after = _manifests(root)
    for method in METHODS:
        for window in WINDOWS:
            versions = after[(method, window)]
            assert len(versions) == 1, (method, window, [v for v, _m in versions])  # no duplicate manifest
            _assert_own_binding(cfg, method, versions[0][1])
    result = _prepare(env)  # idempotent: nothing new
    counts = json.loads(result.stdout.strip().splitlines()[-1])["counts"]
    assert _manifests(root) == after and counts["created"] == 0


def test_v341_stale_foreign_binding_manifests_are_reprepared_and_old_jobs_never_run(tmp_path):
    env = _env(tmp_path)
    root = Path(env["root"])
    cfg = sc.load_cfg(env)
    buggy = _prepare(env, V34_CACHE_KEY="1")  # reproduce the V3.4 R2 production manifests
    assert buggy.returncode == 0, buggy.stdout + buggy.stderr
    owners = {}
    for method in METHODS:
        _v, _p, manifest = _latest(root, method, PILOT)
        owners[method] = _recorded_binding(manifest)["method_id"]
    first = next(m for m in METHODS if owners[m] == m)  # the group prepared first owns the cached context
    foreign = [m for m in METHODS if owners[m] != m]
    assert len(foreign) == len(METHODS) - 1 and all(owners[m] == first for m in foreign)
    for method in foreign:  # the production symptom
        _v, path, manifest = _latest(root, method, PILOT)
        with pytest.raises(GateFail) as exc:
            bind.verify_window_context(cfg, manifest, _queue_row(cfg, manifest))
        assert exc.value.code == "WINDOW_BINDING_CHANGED_SINCE_PREPARE"
        proc = se.run_script(env, "cell_exec.py", "--manifest", str(path), "--run-id", manifest["run_ids"][0])
        assert proc.returncode == 3, proc.stdout + proc.stderr  # GATE_FAIL, as in the live receipts
    store = JobStore(Path(env["tmp"]) / "queue.sqlite")
    plan(cfg, store, lambda *a, **k: None, wait_for_prepare=False)
    old = {j["job_id"]: j for j in store.all() if j["kind"] != "prepare"}
    blocked_v1 = f"pilot_run_1|{_gid(foreign[0])}|{PILOT}|v001"
    pending_v1 = f"pilot_run_1|{_gid(foreign[1])}|{PILOT}|v001"
    assert old[blocked_v1]["state"] == PENDING and old[pending_v1]["state"] == PENDING
    store.update(blocked_v1, state=BLOCKED, blocked_code="GATE_FAIL")  # as live: already failed at exec

    result = _prepare(env)  # the fixed prepare
    by_cell = {(r["cell_group"], r["window_id"]): r for r in
               json.loads(Path(json.loads(result.stdout.strip().splitlines()[-1])["summary_path"]).read_text(encoding="utf-8"))["cells"]
               if r.get("cell_group") in {_gid(m) for m in METHODS}}
    for method in METHODS:
        for window in WINDOWS:
            version, _path, manifest = _latest(root, method, window)
            _assert_own_binding(cfg, method, manifest)
            if method == first:
                assert by_cell[(_gid(method), window)]["action"] == "KEPT" and version == 1  # correct binding: kept
            else:
                assert by_cell[(_gid(method), window)]["action"] == "CREATED" and version == 2  # never reused
    plan(cfg, store, lambda *a, **k: None, wait_for_prepare=False)
    jobs = {j["job_id"]: j for j in store.all() if j["kind"] != "prepare"}
    assert jobs[blocked_v1]["state"] == BLOCKED and jobs[blocked_v1]["blocked_code"] == "GATE_FAIL"  # stays blocked
    assert jobs[pending_v1]["state"] == BLOCKED and jobs[pending_v1]["blocked_code"] == "SUPERSEDED_BY_MANIFEST_V002"
    for method in foreign:  # the corrected manifests are re-piloted under new job ids
        for kind in ("pilot_run_1", "pilot_run_2", "accept"):
            assert jobs[f"{kind}|{_gid(method)}|{PILOT}|v002"]["state"] == PENDING
    runnable_v1 = [j for j in jobs.values() if j["state"] == PENDING and j["job_id"].endswith("|v001")
                   and any(f"|{_gid(m)}|" in j["job_id"] for m in foreign)]
    assert runnable_v1 == []  # no foreign-binding manifest can be dispatched any more
    assert all(jobs[f"{k}|{_gid(first)}|{PILOT}|v001"]["state"] == PENDING for k in ("pilot_run_1", "pilot_run_2"))


def test_v341_accepted_cells_are_never_reprepared_or_redispatched(tmp_path):
    env = _env(tmp_path)
    root = Path(env["root"])
    _prepare(env)
    for method in METHODS[:2]:
        _v, path, manifest = _latest(root, method, PILOT)
        for run_id in manifest["run_ids"]:
            assert se.run_script(env, "cell_exec.py", "--manifest", str(path), "--run-id", run_id).returncode == 0
        assert se.run_script(env, "accept_cells.py", "--manifest", str(path)).returncode == 0
    accepted_before = se.tree_digest(root / "accepted")
    cells_before = {m: [v for v, _d in cells.version_dirs(root, _gid(m), PILOT)] for m in METHODS}
    result = _prepare(env)
    summary = json.loads(Path(json.loads(result.stdout.strip().splitlines()[-1])["summary_path"]).read_text(encoding="utf-8"))
    actions = {(r["cell_group"], r["window_id"]): r["action"] for r in summary["cells"] if r.get("cell_group")}
    for method in METHODS[:2]:
        assert actions[(_gid(method), PILOT)] == "ALREADY_ACCEPTED"
    assert se.tree_digest(root / "accepted") == accepted_before  # nothing overwritten
    assert {m: [v for v, _d in cells.version_dirs(root, _gid(m), PILOT)] for m in METHODS} == cells_before
    store = JobStore(Path(env["tmp"]) / "queue_acc.sqlite")
    plan(sc.load_cfg(env), store, lambda *a, **k: None, wait_for_prepare=False)
    for job in store.all():
        if job["kind"] in ("pilot_run_1", "pilot_run_2", "run") and job["window_id"] == PILOT:
            assert job["method_id"] not in {_gid(m) for m in METHODS[:2]}, job["job_id"]  # never re-dispatched
