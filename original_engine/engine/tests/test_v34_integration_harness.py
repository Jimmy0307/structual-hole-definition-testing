"""V3.4 integration (candidate): harness changes merged from R12-RES, R12-B2 (citation input binding) and R12-B3 (network
variant layer) -- input-layer binding (fail closed), variant-aware NetworkIndex / receipt check, addendum row selection by
the current plugin sha256, prepare-process RSS risk block and the explicit pilot-contract keys.  Synthetic env only.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import m2_fixture  # noqa: E402,F401
import sidecar_env as sc  # noqa: E402
import synthetic_env as se  # noqa: E402

import shb_bindings as bind  # noqa: E402
import shb_cells as cells  # noqa: E402
import shb_graph_sidecar as sidecar  # noqa: E402
import shb_input_binding as inbind  # noqa: E402
import shb_pilot_contract as contract  # noqa: E402
from shb_io import GateFail  # noqa: E402

BASE = "CPC_group_projection"
KEY = BASE + "__frac_s_minus_1_v1"
VARIANT = "TEST_VARIANT_V1"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _variant_network(root: Path, window: str, variant_id: str | None = VARIANT) -> dict:
    """A copy of the synthetic base network re-labelled as a variant (receipt keeps the BASE layer)."""
    row = sc.write_network(root, BASE, window, sc.cohort_fp(window), n=14, subdir="variant")
    path = Path(row["receipt_path"])
    receipt = json.loads(path.read_text(encoding="utf-8"))
    if variant_id:
        receipt["network_variant"] = {"network_variant_id": variant_id}
    receipt["network_fingerprint_sha256"] = hashlib.sha256(("variant:" + window).encode()).hexdigest()
    path.write_text(json.dumps(receipt, indent=1), encoding="utf-8")
    return {**row, "network_layer": KEY, "receipt_sha256": _sha(path),
            "network_fingerprint_sha256": receipt["network_fingerprint_sha256"],
            "receipt_network_layer": BASE, "network_variant_id": variant_id or ""}


def _write_shard(root: Path, rows: list[dict], name: str = "variant") -> Path:
    path = root / "networks" / f"NETWORK_MANIFEST_{name}.csv"
    cols = sc.MANIFEST_COLUMNS + ["receipt_network_layer", "network_variant_id"]
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=cols, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path


def _write_bindings(root: Path, rows: list[dict]) -> dict:
    path = root / "methods_decisions" / "INPUT_LAYER_BINDINGS_TEST.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(inbind.COLUMNS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return {"path": str(path), "sha256": _sha(path)}


BIND_ROW = {"method_id": "dummy_layer_und", "queue_network_layer": BASE, "input_network_key": KEY,
            "input_graph_layer": BASE, "input_graph_type": "one_mode_undirected", "binding_kind": "TEST_VARIANT",
            "decision_ref": "test"}


def _env_with_variant(tmp_path: Path) -> dict:
    env = sc.build(tmp_path)
    root = Path(env["root"])
    _write_shard(root, [_variant_network(root, w) for w in ("year_2017", "year_2018")])
    cfg = {**env["cfg"], "input_layer_bindings": _write_bindings(root, [BIND_ROW])}
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    return {**env, "cfg": cfg}


def test_input_binding_resolution_is_fail_closed(tmp_path):
    root = tmp_path
    spec = _write_bindings(root, [BIND_ROW])
    cfg = {"input_layer_bindings": spec}
    rec = inbind.resolve(cfg, "dummy_layer_und", BASE)
    assert rec["input_network_key"] == KEY and rec["bindings_sha256"] == spec["sha256"]
    assert inbind.resolve(cfg, "dummy_layer_und", "inventor_projection") is None  # unbound pair: queue layer
    assert inbind.resolve({}, "dummy_layer_und", BASE) is None  # not configured = V3.3 behaviour
    with pytest.raises(GateFail) as exc:
        inbind.resolve({"input_layer_bindings": {**spec, "sha256": "0" * 64}}, "dummy_layer_und", "inventor_projection")
    assert exc.value.code == "INPUT_LAYER_BINDINGS_SHA256_MISMATCH"  # every lookup fails, bound or not
    dup = _write_bindings(root, [BIND_ROW, BIND_ROW])
    with pytest.raises(GateFail) as exc:
        inbind.resolve({"input_layer_bindings": dup}, "x", "y")
    assert exc.value.code == "INPUT_LAYER_BINDING_NOT_UNIQUE_OR_INCOMPLETE"
    assert inbind.contract_view(rec) == {k: rec[k] for k in ("schema", *inbind.COLUMNS, "row_sha256")}


def test_variant_rows_index_under_own_key_and_receipt_keeps_base_layer(tmp_path):
    env = sc.build(tmp_path)
    root = Path(env["root"])
    good = _variant_network(root, "year_2017")
    _write_shard(root, [good])
    cfg = sc.load_cfg(env)
    index = sidecar.NetworkIndex(cfg)
    assert index.graph_layer(KEY, "year_2017") == BASE
    assert index.graph_layer(BASE, "year_2017") == BASE
    verified = index.verified(KEY, "year_2017")
    assert verified["receipt"]["network_layer"] == BASE
    # base row (no variant columns) pointing at a variant receipt: refused
    with pytest.raises(GateFail) as exc:
        sidecar.verify_receipt(cfg, {k: v for k, v in good.items() if k not in ("receipt_network_layer", "network_variant_id")}
                               | {"network_layer": BASE})
    assert exc.value.code == "SIDECAR_NETWORK_RECEIPT_CONTENT_MISMATCH"
    # variant row whose receipt names another / no variant id: refused
    for bad in ({**good, "network_variant_id": "OTHER"}, {**good, "receipt_network_layer": ""},
                {**good, "receipt_network_layer": KEY}):
        with pytest.raises(GateFail) as exc:
            sidecar.verify_receipt(cfg, bad)
        assert exc.value.code == "SIDECAR_NETWORK_RECEIPT_CONTENT_MISMATCH"


def test_prepare_binds_variant_and_exec_rechecks_binding(tmp_path):
    env = _env_with_variant(tmp_path)
    result = se.run_script(env, "prepare_cells.py")
    assert result.returncode == 0, result.stdout + result.stderr
    root = Path(env["root"])
    cfg = sc.load_cfg(env)
    bound, unbound = [], []
    for path in sorted((root / "cells").rglob(cells.MANIFEST_NAME)):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest["method_id"] != "dummy_layer_und":
            continue
        (bound if manifest["network_layer"] == BASE else unbound).append(manifest)
    assert bound and unbound
    queue = {r["queue_id"]: r for r in bind.load_queue(cfg)[0]}
    row_of = lambda m: queue.get(m["queue_binding"].get("queue_cell_id"))  # noqa: E731
    for manifest in bound:
        assert manifest[inbind.CORE_KEY]["input_network_key"] == KEY
        assert manifest["graph_expectation"]["network_layer"] == BASE
        assert manifest["network_binding"]["network_index_key"] == KEY
        assert manifest["network_fingerprint_sha256"] == hashlib.sha256(("variant:" + manifest["window_id"]).encode()).hexdigest()
        assert "input_layer_binding" in contract.contract_components(manifest)["binding_contract"]
        bind.verify_window_context(cfg, manifest, row_of(manifest))
    for manifest in unbound:  # unbound groups: V3.3 core shape (no new keys)
        assert inbind.CORE_KEY not in manifest and "network_index_key" not in manifest["network_binding"]
    # binding row changed after prepare -> exec / accept refuse
    changed = {**cfg, "input_layer_bindings": _write_bindings(root, [{**BIND_ROW, "binding_kind": "CHANGED"}])}
    with pytest.raises(GateFail) as exc:
        bind.verify_window_context(changed, bound[0], row_of(bound[0]))
    assert exc.value.code == "INPUT_LAYER_BINDING_CHANGED_SINCE_PREPARE"


def test_bound_key_not_built_is_not_admitted_no_fallback(tmp_path):
    env = sc.build(tmp_path)
    root = Path(env["root"])
    cfg = {**env["cfg"], "input_layer_bindings": _write_bindings(root, [BIND_ROW])}  # no variant shard at all
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    result = se.run_script(env, "prepare_cells.py")
    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(Path(json.loads(result.stdout.strip().splitlines()[-1])["summary_path"]).read_text(encoding="utf-8"))
    assert summary["rows_not_admitted_by_reason"].get("NETWORK_NOT_PASS:NOT_BUILT", 0) >= 3
    assert not [p for p in (root / "cells").rglob(cells.MANIFEST_NAME)
                if json.loads(p.read_text(encoding="utf-8"))["network_layer"] == BASE
                and json.loads(p.read_text(encoding="utf-8"))["method_id"] == "dummy_layer_und"]


def test_addendum_selects_row_of_current_plugin_sha(tmp_path):
    env = sc.build(tmp_path)
    current = sc.addendum_row(env)
    old = {**current, "plugin_sha256": "a" * 64, "created_utc": "2026-12-01T00:00:00Z"}

    def grant(rows):
        pin = sc.write_addendum(env, rows)
        cfg = {**sc.load_cfg(env), "registry_addendum_sha256": pin}
        return bind.addendum_grant(cfg, bind.load_addendum(cfg), "dummy_addendum", "inventor_projection")

    got, reason = grant([old, current])
    assert reason == "PASS" and got["addendum_row"]["plugin_sha256"] == current["plugin_sha256"]
    assert grant([old, {**old, "created_utc": "x"}]) == (None, "ADDENDUM_PLUGIN_SHA256_MISMATCH")
    assert grant([current, {**current, "created_utc": "x"}]) == (None, "ADDENDUM_ROW_AMBIGUOUS")
    assert grant([old]) == (None, "ADDENDUM_PLUGIN_SHA256_MISMATCH")  # single row: V3.3 path unchanged
    assert grant([current])[1] == "PASS"


def test_contract_keys_absent_keep_v33_hash_and_present_are_contract():
    base = {"plugin": {"sha256": "p", "plugin_version": "1"}, "parameter_sha256": "x", "parameters": {}, "method_id": "m",
            "code_hashes": [], "network_binding": {}}
    assert "execution_mode" not in contract.contract_components(base)["binding_contract"]
    k0 = contract.contract_key(base)
    k1 = contract.contract_key({**base, "execution_mode": {"mode": "STREAMING_PAIR_CHUNKS/1"}})
    k2 = contract.contract_key({**base, "input_layer_binding": {"input_network_key": "k", "bindings_path": "a", "bindings_sha256": "b"}})
    k3 = contract.contract_key({**base, "input_layer_binding": {"input_network_key": "k", "bindings_path": "c", "bindings_sha256": "d"}})
    assert k0["binding_contract_sha256"] != k1["binding_contract_sha256"] != k2["binding_contract_sha256"]
    assert k2 == k3  # bindings file location / sha are version identity only
    assert contract.unclassified_core_keys({**base, "execution_mode": 1, "input_layer_binding": 1}) == sorted(
        contract.unclassified_core_keys(base))


def test_prepare_rss_risk_block_matches_method_layer_window_class():
    import prepare_cells as pc  # noqa: PLC0415

    cfg = {"prepare_rss_risk_blocks": [{"method_id": "strength", "network_layer": BASE, "window_classes": ["rolling3", "pooled"],
                                        "evidence": "E"}]}
    core = {"method_id": "strength", "network_layer": BASE, "window_id": "rolling3_2016_2018"}
    assert pc._prepare_rss_risk(cfg, core) == "BLOCKED_RESOURCE:PREPARE_PROCESS_RSS_RISK:E"
    assert pc._prepare_rss_risk(cfg, {**core, "window_id": "year_2016"}) is None
    assert pc._prepare_rss_risk(cfg, {**core, "method_id": "degree"}) is None
    assert pc._prepare_rss_risk({}, core) is None
    coded = {"prepare_rss_risk_blocks": [{**cfg["prepare_rss_risk_blocks"][0], "code": "DECISION_X"}]}
    assert pc._prepare_rss_risk(coded, core) == "BLOCKED_RESOURCE:DECISION_X:E"


def test_v34_config_keeps_decision_resource_blocks():
    from shb_config import DEFAULTS  # noqa: PLC0415

    blocks: dict = {}
    for b in DEFAULTS["prepare_rss_risk_blocks"]:  # several entries may name one (method, layer): union their classes
        blocks.setdefault((b["method_id"], b["network_layer"]), set()).update(b["window_classes"])
    assert blocks[("strength", "CPC_group_projection")] >= {"rolling3", "rolling5", "pooled"}  # R12-RES Q5
    assert blocks[("tie_concentration_effect", "CPC_group_projection")] >= {"rolling3", "rolling5", "pooled"}  # R12-B5-T 4


def test_optional_v34_core_keys_are_bound_and_v33_core_unchanged(tmp_path):
    """execution_mode / input_layer_binding (written by prepare only when they apply) are part of binding_sha256 when
    present; a V3.3 manifest (keys absent) hashes exactly as before; adding, removing or editing one fails closed."""
    import shb_cells as cells  # noqa: PLC0415
    from shb_io import GateFail  # noqa: PLC0415

    base = {k: f"v-{k}" for k in cells.CORE_KEYS}
    base["schema"] = cells.MANIFEST_SCHEMA
    v33 = {**base, "binding_sha256": cells.binding_sha256(base), "run_ids": ["pilot-a-v001"]}
    assert cells.core_of(v33) == base
    bound_core = {**base, "input_layer_binding": {"input_network_layer": "X", "row_sha256": "a" * 64}}
    bound = {**bound_core, "binding_sha256": cells.binding_sha256(bound_core)}

    def load(manifest: dict) -> dict:
        path = tmp_path / "CELL_MANIFEST.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        return cells.load_manifest(path)

    assert load(v33)["binding_sha256"] == cells.binding_sha256(base)
    assert load(bound)["input_layer_binding"]["input_network_layer"] == "X"
    for tampered in ({**v33, "execution_mode": {"mode": "streaming"}},
                     {k: v for k, v in bound.items() if k != "input_layer_binding"},
                     {**bound, "input_layer_binding": {"input_network_layer": "Y", "row_sha256": "a" * 64}}):
        with pytest.raises(GateFail) as err:
            load(tampered)
        assert err.value.code == "MANIFEST_BINDING_SHA256_MISMATCH"


# ------------------------------------------------------------------------------------------- V3.4 R2 (AUDIT_V3_4 fixes)
UNMEASURED = {"network_layer": BASE, "window_classes": ["year"], "code": "PREPARE_RSS_UNMEASURED", "evidence": "E"}


def _measurement(root: Path, peak: int, **fields) -> dict:
    """V3.4.1 (R2-L-1): an allowlist entry plus its evidence file under ``root`` recording the same fields."""
    entry = {"method_id": "efficiency", "network_layer": BASE, "window_id": "rolling3_2016_2018", "peak_rss_bytes": peak,
             "plugin_sha256": "p" * 64, **fields}
    path = root / "evidence" / f"PREPARE_MEASUREMENT_{entry['method_id']}_{entry['window_id']}_{peak}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entry, indent=1), encoding="utf-8")
    return {**entry, "evidence_path": str(path.relative_to(root)), "evidence_sha256": _sha(path), "evidence": "M"}


def test_r2_prepare_unmeasured_rule_and_measured_allowlist(tmp_path):
    import prepare_cells as pc  # noqa: PLC0415

    budget = {"supervisor": {"prepare_rss_bytes": 6 * 2**30}, "graph_load_precheck": {"prepare_headroom_bytes": 2 * 2**30},
              "root": str(tmp_path)}
    cfg = {**budget, "prepare_unmeasured_blocks": [{**UNMEASURED, "window_classes": ["rolling3", "pooled"]}]}
    core = {"method_id": "efficiency", "network_layer": BASE, "window_id": "rolling3_2016_2018", "plugin": {"sha256": "p" * 64}}
    assert pc._prepare_unmeasured(cfg, core) == "BLOCKED_RESOURCE:PREPARE_RSS_UNMEASURED:E"
    assert pc._prepare_unmeasured(cfg, {**core, "window_id": "pooled_2016_2025"}) is not None
    assert pc._prepare_unmeasured(cfg, {**core, "window_id": "year_2016"}) is None  # annual: per-cell gates decide
    assert pc._prepare_unmeasured(cfg, {**core, "network_layer": "CPC_subclass_projection"}) is None
    assert pc._prepare_unmeasured({**budget}, core) is None
    under = {**cfg, "prepare_measured_under_budget": [_measurement(tmp_path, 4 * 2**30)]}
    over = {**cfg, "prepare_measured_under_budget": [_measurement(tmp_path, 4 * 2**30 + 1)]}  # > budget - headroom
    assert pc._prepare_unmeasured(under, core) is None
    assert pc._prepare_unmeasured(under, {**core, "window_id": "rolling3_2017_2019"}) is not None  # exact window only
    assert pc._prepare_unmeasured(under, {**core, "method_id": "redundancy"}) is not None  # exact method only
    assert pc._prepare_unmeasured(over, core) is not None
    both = {**cfg, "prepare_rss_risk_blocks": [{"method_id": "efficiency", "network_layer": BASE, "window_classes": ["rolling3"],
                                                "evidence": "R"}]}
    assert pc._preload_blocks(both, core) == ["BLOCKED_RESOURCE:PREPARE_PROCESS_RSS_RISK:R",
                                              "BLOCKED_RESOURCE:PREPARE_RSS_UNMEASURED:E"]
    record = {"status": "BLOCKED_RESOURCE_PREFLIGHT", "detail": {"preload_blocks": pc._preload_blocks(cfg, core)}}
    assert not pc._preload_block_cleared(cfg, record, core)
    assert pc._preload_block_cleared(under, record, core)  # a new measurement re-opens exactly that cell
    assert not pc._preload_block_cleared(under, {"status": "BLOCKED_RESOURCE_PREFLIGHT", "detail": {}}, core)


def test_v341_measured_allowlist_entry_requires_verified_evidence(tmp_path):
    """AUDIT_V3_4 R2-L-1: an entry re-opens a refused prepare only with its evidence file verified (sha + fields)."""
    import prepare_cells as pc  # noqa: PLC0415

    cfg = {"supervisor": {"prepare_rss_bytes": 6 * 2**30}, "graph_load_precheck": {"prepare_headroom_bytes": 2 * 2**30},
           "root": str(tmp_path), "prepare_unmeasured_blocks": [{**UNMEASURED, "window_classes": ["rolling3"]}]}
    core = {"method_id": "efficiency", "network_layer": BASE, "window_id": "rolling3_2016_2018", "plugin": {"sha256": "p" * 64}}
    good = _measurement(tmp_path, 2**30)
    allow = lambda entry: pc._prepare_unmeasured({**cfg, "prepare_measured_under_budget": [entry]}, core) is None  # noqa: E731
    assert allow(good)
    outside = tmp_path.parent / f"outside_{tmp_path.name}.json"
    outside.write_bytes((tmp_path / good["evidence_path"]).read_bytes())
    refused = {
        "no_evidence_path": {k: v for k, v in good.items() if k != "evidence_path"},
        "no_evidence_sha": {k: v for k, v in good.items() if k != "evidence_sha256"},
        "wrong_evidence_sha": {**good, "evidence_sha256": "0" * 64},
        "missing_file": {**good, "evidence_path": "evidence/absent.json"},
        "outside_root": {**good, "evidence_path": str(outside)},
        "traversal": {**good, "evidence_path": "../" + outside.name},
        "entry_peak_differs_from_file": {**good, "peak_rss_bytes": 2**30 - 1},
        "entry_plugin_differs_from_cell": {**good, "plugin_sha256": "q" * 64},
        "peak_not_int": {**good, "peak_rss_bytes": str(2**30)},
    }
    for name, entry in refused.items():
        assert not allow(entry), name
    file_mismatch = _measurement(tmp_path, 2**30, window_id="rolling3_2017_2019")  # file names another window
    assert not allow({**file_mismatch, "window_id": "rolling3_2016_2018"})
    corrupt = _measurement(tmp_path, 2**30 + 7)
    (tmp_path / corrupt["evidence_path"]).write_text("{", encoding="utf-8")
    assert not allow({**corrupt, "evidence_sha256": _sha(tmp_path / corrupt["evidence_path"])})  # unreadable JSON
    assert allow(good)  # the good entry still verifies after the negative cases
    assert pc._prepare_unmeasured({**cfg, "prepare_measured_under_budget": [good]}, {**core, "plugin": {}}) is not None


def test_v34_config_blocks_every_cpc_group_rolling_pooled_prepare():
    from shb_config import DEFAULTS  # noqa: PLC0415

    rules = DEFAULTS["prepare_unmeasured_blocks"]
    assert [(r["network_layer"], sorted(r["window_classes"])) for r in rules] == [
        ("CPC_group_projection", ["pooled", "rolling3", "rolling5"])]
    assert "AUDIT_V3_4" in rules[0]["evidence"]
    assert DEFAULTS["prepare_measured_under_budget"] == []  # nothing measured yet: every such prepare is refused
    assert DEFAULTS["supervisor"]["prepare_rss_bytes"] == 6 * 2**30  # caps unchanged by R2
    assert DEFAULTS["supervisor"]["prepare_wall_seconds"] == 7200


def _prepared(root: Path, method: str, layer: str) -> dict[str, tuple[str, dict]]:
    """window -> (kind, record) of the latest complete version of (method@layer)."""
    out = {}
    gid = cells.cell_group(method, layer, True)
    for window in ("year_2016", "year_2017", "year_2018"):
        latest = cells.latest_complete(root, gid, window)
        if latest is not None:
            _version, vdir, kind = latest
            out[window] = (kind, json.loads((vdir / (cells.MANIFEST_NAME if kind == "MANIFEST" else cells.BLOCKED_NAME))
                                            .read_text(encoding="utf-8")))
    return out


def test_r2_unmeasured_prepare_is_refused_before_graph_load_and_reopened_by_measurement(tmp_path):
    env = sc.build(tmp_path)
    root = Path(env["root"])
    cfg = {**env["cfg"], "prepare_unmeasured_blocks": [UNMEASURED]}
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    result = se.run_script(env, "prepare_cells.py")
    assert result.returncode == 0, result.stdout + result.stderr
    blocked = _prepared(root, "dummy_layer_und", BASE)
    assert blocked
    for kind, record in blocked.values():
        assert kind == "BLOCKED" and record["status"] == "BLOCKED_RESOURCE_PREFLIGHT"
        assert "BLOCKED_RESOURCE:PREPARE_RSS_UNMEASURED:E" in record["codes"]
        assert record["detail"]["preload_blocks"] == ["BLOCKED_RESOURCE:PREPARE_RSS_UNMEASURED:E"]
        preflight = json.loads(Path(record["detail"]["resource_preflight"]["path"]).read_text(encoding="utf-8"))
        assert preflight["prepare_process"]["graph_load_seconds"] == 0.0 and preflight["work_estimate"] is None  # no load
    other = _prepared(root, "dummy_layer_und", "inventor_projection")  # other layers unaffected
    assert other and all(kind == "MANIFEST" for kind, _record in other.values())
    # a measurement under budget for the pilot window re-opens exactly that cell on the next prepare
    pilot = sorted(blocked)[0]
    measured = _measurement(root, 1, method_id="dummy_layer_und", window_id=pilot,
                            plugin_sha256=_sha(root / "methods" / "dummy_layer_und.py"))
    unverified = {**measured, "evidence_sha256": "0" * 64}  # V3.4.1 (R2-L-1): an unverified entry re-opens nothing
    Path(env["config"]).write_text(json.dumps({**cfg, "prepare_measured_under_budget": [unverified]}, indent=1), encoding="utf-8")
    result = se.run_script(env, "prepare_cells.py")
    assert result.returncode == 0, result.stdout + result.stderr
    assert _prepared(root, "dummy_layer_und", BASE)[pilot][0] == "BLOCKED"
    cfg = {**cfg, "prepare_measured_under_budget": [measured]}
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    result = se.run_script(env, "prepare_cells.py")
    assert result.returncode == 0, result.stdout + result.stderr
    again = _prepared(root, "dummy_layer_und", BASE)
    assert again[pilot][0] == "MANIFEST"
    for window, (kind, record) in again.items():
        if window != pilot:
            assert kind == "BLOCKED" and "BLOCKED_RESOURCE:PREPARE_RSS_UNMEASURED:E" in record["codes"]


def _lane(cfg: dict, sidecar_lane: bool) -> dict:
    return next(lane for lane in cfg["lanes"] if bind.is_sidecar(lane) == sidecar_lane)


def test_r2_registry_pass_new_layer_requires_record_only_row(tmp_path):
    env = sc.build(tmp_path)
    cfg = {**sc.load_cfg(env), "registry_pass_v33_layers": {"dummy_layer_und": ["inventor_projection"]}}
    registry, registry_sha = bind.load_registry(cfg)
    base_rows = [sc.addendum_row(env)]
    record = sc.addendum_row(env, method_id="dummy_layer_und", network_layer=KEY,
                             closure_validation_status=bind.RECORD_ONLY_STATUS)

    def gate(rows, key, lane=None, config=cfg):
        pin = sc.write_addendum(env, rows)
        c = {**config, "registry_addendum_sha256": pin}
        return bind.method_gate(c, registry, registry_sha, bind.load_addendum(c), "dummy_layer_und",
                                lane or _lane(c, True), BASE, key)

    assert gate(base_rows, KEY) == (None, "ADDENDUM_NO_RECORD_ROW_FOR_NEW_LAYER")
    assert gate(base_rows, None) == (None, "ADDENDUM_NO_RECORD_ROW_FOR_NEW_LAYER")  # unbound: the queue layer is the key
    got, reason = gate(base_rows, "inventor_projection")  # a V3.3 layer needs no record row
    assert reason == "PASS" and "addendum_record" not in got and got["gate_source"] == "REGISTRY"
    got, reason = gate(base_rows + [record], KEY)
    assert reason == "PASS" and got["gate_source"] == "REGISTRY" and got["addendum"] is None  # the row grants nothing
    assert got["addendum_record"]["gate_key"] == KEY
    assert sorted(f["kind"] for f in got["addendum_record"]["verified_files"]) == ["evidence", "test"]
    assert gate(base_rows + [record, record], KEY)[1] == "ADDENDUM_RECORD_ROW_AMBIGUOUS"
    assert gate(base_rows + [{**record, "plugin_sha256": "b" * 64}], KEY)[1] == "ADDENDUM_RECORD_PLUGIN_SHA256_MISMATCH"
    assert gate(base_rows + [{**record, "evidence_sha256": "c" * 64}], KEY)[1] == "ADDENDUM_RECORD_EVIDENCE_SHA256_MISMATCH"
    assert gate(base_rows + [{**record, "test_path": "tests/missing.py"}], KEY)[1] == "ADDENDUM_RECORD_TEST_MISSING"
    assert gate(base_rows + [{**record, "closure_validation_status": "OTHER"}], KEY)[1] == "ADDENDUM_NO_RECORD_ROW_FOR_NEW_LAYER"
    unset = {k: v for k, v in cfg.items() if k != "registry_pass_v33_layers"}
    assert gate(base_rows, KEY, config=unset)[1] == "PASS"  # not configured = V3.3 behaviour
    p0, reason = gate(base_rows, KEY, lane=_lane(cfg, False))  # P0 lane: plain registry binding, unchanged
    assert reason == "PASS" and "gate_source" not in p0 and "addendum_record" not in p0
    # a record row never grants an addendum method: the grant path requires the PASS addendum status
    pin = sc.write_addendum(env, [{**base_rows[0], "closure_validation_status": bind.RECORD_ONLY_STATUS}])
    c = {**cfg, "registry_addendum_sha256": pin}
    assert bind.addendum_grant(c, bind.load_addendum(c), "dummy_addendum", "inventor_projection") == (
        None, "ADDENDUM_STATUS_NOT_PASS")


def test_r2_prepare_records_and_exec_reverifies_record_only_row(tmp_path):
    env = _env_with_variant(tmp_path)
    root = Path(env["root"])
    record = sc.addendum_row(env, method_id="dummy_layer_und", network_layer=KEY,
                             closure_validation_status=bind.RECORD_ONLY_STATUS)
    cfg = {**env["cfg"], "registry_pass_v33_layers": {"dummy_layer_und": ["inventor_projection"]}}
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    result = se.run_script(env, "prepare_cells.py")  # no record row: the bound CPC cells are refused
    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(Path(json.loads(result.stdout.strip().splitlines()[-1])["summary_path"]).read_text(encoding="utf-8"))
    refused = _prepared(root, "dummy_layer_und", BASE)
    assert refused and summary
    for kind, rec in refused.values():
        assert kind == "BLOCKED" and rec["codes"] == ["ADDENDUM_NO_RECORD_ROW_FOR_NEW_LAYER"]
    cfg = {**cfg, "registry_addendum_sha256": sc.write_addendum(env, [sc.addendum_row(env), record])}
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    result = se.run_script(env, "prepare_cells.py")
    assert result.returncode == 0, result.stdout + result.stderr
    manifests = [rec for kind, rec in _prepared(root, "dummy_layer_und", BASE).values() if kind == "MANIFEST"]
    assert manifests
    for manifest in manifests:
        assert manifest["registry_binding"]["addendum_record"]["gate_key"] == KEY
        bind.verify_method_gate(sc.load_cfg(env), manifest)
    # the record row's evidence changes after prepare -> exec / accept refuse
    evidence = root / "methods_decisions" / "evidence" / "dummy_addendum_closure.json"
    evidence.write_text("{}", encoding="utf-8")
    with pytest.raises(GateFail) as exc:
        bind.verify_method_gate(sc.load_cfg(env), manifests[0])
    assert exc.value.code == "METHOD_REGISTRY_GATE_FAIL"


def test_optional_core_keys_refused_under_schema_v1():
    base = {k: f"v-{k}" for k in cells.CORE_KEYS_V1}
    base["schema"] = cells.MANIFEST_SCHEMA_V1
    assert cells.core_of(base) == base
    with pytest.raises(GateFail) as exc:
        cells.core_of({**base, "execution_mode": {"mode": "STREAMING_PAIR_CHUNKS/1"}})
    assert exc.value.code == "MANIFEST_OPTIONAL_CORE_KEY_UNDER_OLD_SCHEMA"
