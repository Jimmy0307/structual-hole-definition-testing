"""M2 x pilot selection probe (adoption readiness). Runs on the synthetic sidecar environment with M2 fixture support.

The M2 guard sits in shb_bindings.lane_of / verify_lane_row, i.e. on QUEUE ROWS. prepare_cells may also add the group's
pilot window as a pilot-only cell WITHOUT a queue row (live: index.pilot_window; C1: the configured pilot window when
the queue holds no raw-settled row for it). A cell whose queue row the M2 view settles (NOT_APPLICABLE_DOMAIN /
EQUIVALENCE_SIDECAR / ACCEPTED_VIA_EXTENSION) is raw BLOCKED, so neither rule skips it, and the guard never sees it.

The probe marks the 2016 row of one group NOT_APPLICABLE_DOMAIN in a fixture sidecar and checks that prepare does not
prepare a cell for that window. Live prepare_cells: expected to FAIL (strict xfail). C1 R2 prepare_cells never picks a pilot-only window, so
with C1 overlaid the test must PASS (the xfail marker is conditional on C1's shb_pilot_contract.py being absent).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import m2_fixture  # noqa: E402
import sidecar_env as sc  # noqa: E402
from test_harness_sidecar_p3 import _cells, _prepare  # noqa: E402

GROUP = "dummy_layer_dir@citation_directed"
# C1 R2 (staged prepare_cells + shb_pilot_contract): a pilot is always a queue-row window, so the gap is closed there
C1_PREPARE = (Path(__file__).resolve().parents[1] / "harness" / "shb_pilot_contract.py").is_file()
NAD_ROW = "FX|dummy_layer_dir|citation_directed|2016"


def _env_with_nad_pilot_row(tmp_path):
    env = sc.build(tmp_path, plugins=("dummy_layer_dir",))
    cfg = m2_fixture.attach(env["cfg"], {NAD_ROW: {"effective_status": m2_fixture.NAD, "reason_code": "PROBE_R4"}})
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    env["cfg"] = cfg
    return env


def test_fixture_sidecar_marks_the_row_and_the_guard_refuses_it(tmp_path):
    env = _env_with_nad_pilot_row(tmp_path)
    import shb_bindings as bind
    import shb_effective_status as m2

    m2._CACHE.clear()
    cfg = sc.load_cfg(env)
    queue, _ = bind.load_queue(cfg)
    row = next(r for r in queue if r["queue_id"] == NAD_ROW)
    assert m2.row_verdict(cfg, row) == (False, "M2_EFFECTIVE_STATUS_NOT_APPLICABLE_DOMAIN")
    assert bind.lane_of(cfg, row) is None
    sibling = next(r for r in queue if r["queue_id"] == "FX|dummy_layer_dir|citation_directed|year_2017")
    assert bind.lane_of(cfg, sibling) is not None


@pytest.mark.xfail(condition=not C1_PREPARE, strict=True, raises=AssertionError,
                   reason="live prepare_cells: the pilot-only cell path bypasses the row-level M2 guard (closed by C1 R2)")
def test_pilot_only_cell_is_not_prepared_on_an_m2_settled_window(tmp_path):
    env = _env_with_nad_pilot_row(tmp_path)
    cells = _cells(_prepare(env))
    probe = cells.get((GROUP, "year_2016"))
    assert probe is None or probe.get("state") not in ("MANIFEST", "PREPARED"), probe
