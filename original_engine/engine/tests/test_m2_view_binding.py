"""Round 10 item 5 (end to end on the synthetic P0-lane environment with M2 fixture support): prepare records the pinned
effective-status view in every manifest; after the pin changes, exec and accept of an already prepared cell fail closed
with M2_EFFECTIVE_STATUS_VIEW_CHANGED_SINCE_PREPARE, the dispatcher check refuses the job, and a re-prepare binds the
new version so the cell runs again.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import m2_fixture  # noqa: E402
import synthetic_env as se  # noqa: E402

import shb_effective_status as m2  # noqa: E402  (harness on sys.path via synthetic_env)

UNRELATED = "FX|dummy_pairs|assignee_projection|year_2017"  # no plugin installed: never prepared


def _prepare(env) -> dict:
    result = se.run_script(env, "prepare_cells.py")
    assert result.returncode == 0, result.stdout + result.stderr
    return se.read(json.loads(result.stdout.strip().splitlines()[-1])["summary_path"])


def _pilot_manifest_path(env, summary) -> Path:
    """The group's latest PILOT manifest (live prepare: pilot-only year_2016; C1 R2: a queue-row window)."""
    import shb_cells as cells  # noqa: PLC0415

    found = []
    for window in se.WINDOWS:
        latest = cells.latest_complete(Path(env["root"]), "dummy_degree", window)
        if latest is not None and latest[2] == "MANIFEST":
            manifest = se.read(latest[1] / cells.MANIFEST_NAME)
            if manifest["cell_kind"] == cells.KIND_PILOT:
                found.append(latest[1] / cells.MANIFEST_NAME)
    assert len(found) == 1, (found, summary.get("counts"))
    return found[0]


def _repin(env) -> dict:
    cfg = m2_fixture.attach(env["cfg"], {UNRELATED: {"effective_status": m2_fixture.NAD, "reason_code": "R3_TEST"}})
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    env["cfg"] = cfg
    return cfg


def _last_json(proc) -> dict:
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_prepare_records_view_binding_and_stale_cells_fail_closed_until_reprepared(tmp_path):
    env = se.build(tmp_path, plugins=("dummy_degree",))
    old_pins = dict(env["cfg"][m2.CFG_KEY])
    summary = _prepare(env)
    path = _pilot_manifest_path(env, summary)
    manifest = se.read(path)
    binding = manifest["network_binding"][m2.MANIFEST_KEY]
    assert binding["view_sha256"] == old_pins["view_sha256"] and binding["sidecar_sha256"] == old_pins["sidecar_sha256"]
    assert binding["queue_sha256"] == env["cfg"]["queue_sha256"]

    new_cfg = _repin(env)
    assert new_cfg[m2.CFG_KEY]["view_sha256"] != old_pins["view_sha256"]
    run_id = manifest["run_ids"][0]
    proc = se.run_script(env, "cell_exec.py", "--manifest", str(path), "--run-id", run_id)
    assert proc.returncode != 0 and _last_json(proc)["code"] == m2.CODE_VIEW_CHANGED, proc.stdout + proc.stderr
    proc = se.run_script(env, "accept_cells.py", "--manifest", str(path))
    assert proc.returncode != 0 and m2.CODE_VIEW_CHANGED in proc.stdout, proc.stdout + proc.stderr
    m2._CACHE.clear()
    import shb_config  # noqa: PLC0415

    cfg_now = shb_config.load_config(env["config"])
    assert m2.dispatch_block_code(cfg_now, {"kind": "pilot_run_1", "manifest_path": str(path)}) == m2.CODE_VIEW_CHANGED

    summary2 = _prepare(env)  # the binding is part of the manifest core -> a new manifest version
    path2 = _pilot_manifest_path(env, summary2)
    manifest2 = se.read(path2)
    assert path2 != path and manifest2["manifest_version"] > manifest["manifest_version"]
    assert manifest2["network_binding"][m2.MANIFEST_KEY]["view_sha256"] == new_cfg[m2.CFG_KEY]["view_sha256"]
    assert m2.dispatch_block_code(cfg_now, {"kind": "pilot_run_1", "manifest_path": str(path2)}) is None
    if (Path(se.HARNESS) / "shb_pilot_contract.py").is_file():  # C1 overlaid: a re-pin is not a pilot-contract change
        import shb_pilot_contract as contract  # noqa: PLC0415

        assert contract.contract_key(manifest2) == contract.contract_key(manifest)
        assert contract.network_input_sha256(manifest2) == contract.network_input_sha256(manifest)
    proc = se.run_script(env, "cell_exec.py", "--manifest", str(path2), "--run-id", manifest2["run_ids"][0])
    assert proc.returncode == 0, proc.stdout + proc.stderr
