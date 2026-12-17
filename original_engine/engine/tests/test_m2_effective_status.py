"""M2 state-precedence guard tests (round 9). Run only in a scratch mirror:

  <mirror>/harness/   live harness copy + staged shb_bindings.py, shb_config.py, shb_effective_status.py
  <mirror>/tests/     this file
  <mirror>/p4_staging_m2/  copies of EFFECTIVE_QUEUE_VIEW_V3_3_R2.csv and ADJUDICATION_SIDECAR_V3_3_R2.csv

Production checks read the live tree (read-only) from env SHB_M2_LIVE_ROOT.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import os
import stat
import sys
from pathlib import Path

import pytest

MIRROR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(MIRROR / "harness"))
import shb_bindings as bind  # noqa: E402
import shb_config  # noqa: E402
import shb_effective_status as m2  # noqa: E402
from shb_io import GateFail  # noqa: E402

LIVE = Path(os.environ.get("SHB_M2_LIVE_ROOT", ""))
LIVE_STAGE = LIVE / "p4_staging_m2"
R2_ADDENDUM_SHA = "45bd90935e96f45205da58388e944662c7a5290e55dbbd7aabf7b5b5f0b72cd2"
SHCE_IDS = ["SHCE_GH20_dmax10_eta0_gamma0", "SHCE_GH20_dmax10_eta0_gamma05", "SHCE_GH20_dmax10_eta0_gamma1",
            "SHCE_GH20_dmax10_eta05_gamma0", "SHCE_GH20_dmax10_eta05_gamma05", "SHCE_GH20_dmax10_eta05_gamma1"]
FINAL = [m2.ACC, m2.REUSE, m2.VIA_EXT, m2.NA, m2.NAD, m2.EQS]
QSHA = "q" * 64
VIEW_FIELDS = ["queue_id", "queue_part", "method_id", "network_layer", "window", "raw_status", "effective_research_status",
               "precedence_rule", "matched_candidates"]
SIDE_FIELDS = ["queue_id", "method_id", "network_layer", "window", "effective_status", "reason_code"]
needs_live = pytest.mark.skipif(not (LIVE_STAGE / "EFFECTIVE_QUEUE_VIEW_V3_3_R2.csv").is_file(), reason="SHB_M2_LIVE_ROOT not set")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> str:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader(); w.writerows(rows)
    return sha(path)


def qrow(qid: str, **over: str) -> dict[str, str]:
    row = {"queue_id": qid, "method_id": "m_x", "network_layer": "CPC_patent_incidence", "window": "year_2017",
           "status": "BLOCKED", "status_after_p1": "BLOCKED", "current_blocking_gates": "NETWORK;RESOURCE;EXECUTOR",
           "method_validation_gate": "PASS", "p1_accepted_result_path": ""}
    row.update(over)
    return row


@pytest.fixture()
def synth(tmp_path):
    """Synthetic view: one BLOCKED row plus one row per final status; sidecar carries the N/A-domain and equivalence rows."""
    m2._CACHE.clear()
    statuses = [m2.BLK] + FINAL
    view = [{"queue_id": f"Q_{s}", "queue_part": "BASE", "method_id": "m_x", "network_layer": "CPC_patent_incidence",
             "window": "year_2017", "raw_status": "BLOCKED", "effective_research_status": s, "precedence_rule": "t",
             "matched_candidates": f"{s}>BLOCKED"} for s in statuses]
    side = [{"queue_id": f"Q_{s}", "method_id": "m_x", "network_layer": "CPC_patent_incidence", "window": "year_2017",
             "effective_status": s, "reason_code": "T"} for s in (m2.NAD, m2.EQS)]
    vp, sp = tmp_path / "view.csv", tmp_path / "side.csv"
    cfg = copy.deepcopy(shb_config.DEFAULTS)
    cfg["queue_sha256"] = QSHA
    cfg[m2.CFG_KEY] = {"view_path": str(vp), "view_sha256": write_csv(vp, VIEW_FIELDS, view), "sidecar_path": str(sp),
                       "sidecar_sha256": write_csv(sp, SIDE_FIELDS, side), "queue_sha256": QSHA}
    yield {"cfg": cfg, "view": vp, "side": sp, "view_rows": view, "side_rows": side}
    m2._CACHE.clear()


# ------------------------------------------------------------------------------------------------ precedence
def test_precedence_order_is_the_round9_order():
    assert m2.PRECEDENCE == ("ACCEPTED_PRODUCTION_RESULT", "REUSE_ACCEPTED", "ACCEPTED_VIA_EXTENSION", "NOT_APPLICABLE",
                             "NOT_APPLICABLE_DOMAIN", "EQUIVALENCE_SIDECAR", "BLOCKED")
    assert m2.resolve_precedence([]) == m2.BLK
    assert m2.resolve_precedence([m2.EQS, m2.NAD]) == m2.NAD
    assert m2.resolve_precedence([m2.NAD, m2.NA]) == m2.NA
    assert m2.resolve_precedence([m2.NA, m2.VIA_EXT, m2.REUSE]) == m2.REUSE
    assert m2.resolve_precedence(set(FINAL)) == m2.ACC
    with pytest.raises(GateFail) as exc:
        m2.resolve_precedence(["READY"])
    assert exc.value.code == "M2_EFFECTIVE_STATUS_UNKNOWN_STATUS"


# ------------------------------------------------------------------------------------------------ fail closed
def _blocked_row():
    return qrow("Q_BLOCKED")


def test_not_configured_blocks_everything(synth):
    cfg = synth["cfg"]; cfg.pop(m2.CFG_KEY)
    with pytest.raises(GateFail) as exc:
        bind.lane_of(cfg, _blocked_row())
    assert exc.value.code == "M2_EFFECTIVE_STATUS_NOT_CONFIGURED"


@pytest.mark.parametrize("key", ["view_sha256", "sidecar_sha256", "queue_sha256", "view_path", "sidecar_path"])
def test_missing_pin_blocks_everything(synth, key):
    synth["cfg"][m2.CFG_KEY][key] = ""
    with pytest.raises(GateFail) as exc:
        bind.lane_of(synth["cfg"], _blocked_row())
    assert exc.value.code == "M2_EFFECTIVE_STATUS_NOT_PINNED"


def test_sidecar_sha_mismatch_blocks_every_row_with_clear_code(synth):
    cfg = synth["cfg"]; cfg[m2.CFG_KEY]["sidecar_sha256"] = "0" * 64
    for row in [_blocked_row()] + [qrow(f"Q_{s}") for s in FINAL]:
        with pytest.raises(GateFail) as exc:
            bind.lane_of(cfg, row)
        assert exc.value.code == "M2_EFFECTIVE_STATUS_SIDECAR_SHA_MISMATCH"
        with pytest.raises(GateFail) as exc:
            bind.verify_lane_row(cfg, row, "m_x", "year_2017", "SIDECAR_NETWORK_P3", "CPC_patent_incidence")
        assert exc.value.code == "M2_EFFECTIVE_STATUS_SIDECAR_SHA_MISMATCH"
    with pytest.raises(GateFail):
        bind.lane_rows(cfg, [_blocked_row()])


def test_view_sha_mismatch_blocks_everything(synth):
    synth["cfg"][m2.CFG_KEY]["view_sha256"] = "f" * 64
    with pytest.raises(GateFail) as exc:
        bind.is_lane_row(synth["cfg"], _blocked_row())
    assert exc.value.code == "M2_EFFECTIVE_STATUS_VIEW_SHA_MISMATCH"


def test_missing_files_block_everything(synth):
    synth["side"].unlink()
    with pytest.raises(GateFail) as exc:
        bind.lane_of(synth["cfg"], _blocked_row())
    assert exc.value.code == "M2_EFFECTIVE_STATUS_SIDECAR_MISSING"
    synth["view"].unlink()
    with pytest.raises(GateFail) as exc:
        bind.lane_of(synth["cfg"], _blocked_row())
    assert exc.value.code == "M2_EFFECTIVE_STATUS_VIEW_MISSING"


def test_queue_sha_binding_mismatch(synth):
    synth["cfg"]["queue_sha256"] = "a" * 64
    with pytest.raises(GateFail) as exc:
        bind.lane_of(synth["cfg"], _blocked_row())
    assert exc.value.code == "M2_EFFECTIVE_STATUS_QUEUE_SHA_MISMATCH"


def test_tamper_after_first_load_is_detected(synth):
    cfg = synth["cfg"]
    assert bind.lane_of(cfg, _blocked_row()) is not None
    with synth["side"].open("a", encoding="utf-8", newline="") as fh:
        fh.write("Q_BLOCKED,m_x,CPC_patent_incidence,year_2017,NOT_APPLICABLE_DOMAIN,T\n")
    with pytest.raises(GateFail) as exc:
        bind.lane_of(cfg, _blocked_row())
    assert exc.value.code == "M2_EFFECTIVE_STATUS_SIDECAR_SHA_MISMATCH"


def test_view_sidecar_inconsistency_fails_closed(synth):
    rows = [dict(r) for r in synth["view_rows"]]
    for r in rows:
        if r["queue_id"] == f"Q_{m2.NAD}":
            r["effective_research_status"] = m2.BLK  # view lost the sidecar decision
    cfg = synth["cfg"]; cfg[m2.CFG_KEY]["view_sha256"] = write_csv(synth["view"], VIEW_FIELDS, rows)
    with pytest.raises(GateFail) as exc:
        bind.lane_of(cfg, _blocked_row())
    assert exc.value.code == "M2_EFFECTIVE_STATUS_VIEW_SIDECAR_INCONSISTENT"


def test_malformed_view_status_fails_closed(synth):
    rows = [dict(r) for r in synth["view_rows"]]
    rows[0]["effective_research_status"] = "READY"
    cfg = synth["cfg"]; cfg[m2.CFG_KEY]["view_sha256"] = write_csv(synth["view"], VIEW_FIELDS, rows)
    with pytest.raises(GateFail) as exc:
        bind.lane_of(cfg, _blocked_row())
    assert exc.value.code == "M2_EFFECTIVE_STATUS_VIEW_MALFORMED"


# ------------------------------------------------------------------------------------------------ row level
@pytest.mark.parametrize("status", FINAL)
def test_final_status_rows_are_never_admitted(synth, status):
    row = qrow(f"Q_{status}")  # raw queue fields say BLOCKED + PASS gates: only the guard stands in the way
    assert bind.lane_of(synth["cfg"], row) is None
    assert not bind.is_lane_row(synth["cfg"], row)
    with pytest.raises(GateFail) as exc:
        bind.verify_lane_row(synth["cfg"], row, "m_x", "year_2017", "SIDECAR_NETWORK_P3", "CPC_patent_incidence")
    assert exc.value.code == f"M2_EFFECTIVE_STATUS_{status}"


def test_blocked_row_passes_unchanged(synth):
    lane = bind.lane_of(synth["cfg"], _blocked_row())
    assert lane is not None and lane["lane_id"] == "SIDECAR_NETWORK_P3"
    assert bind.verify_lane_row(synth["cfg"], _blocked_row(), "m_x", "year_2017", "SIDECAR_NETWORK_P3", "CPC_patent_incidence") == lane


def test_blocked_row_still_subject_to_original_lane_predicate(synth):
    assert bind.lane_of(synth["cfg"], qrow("Q_BLOCKED", current_blocking_gates="METHOD;RESOURCE;EXECUTOR")) is None
    with pytest.raises(GateFail) as exc:
        bind.verify_lane_row(synth["cfg"], qrow("Q_BLOCKED", method_validation_gate="BLOCKED"), "m_x", "year_2017",
                             "SIDECAR_NETWORK_P3", "CPC_patent_incidence")
    assert exc.value.code == "QUEUE_METHOD_VALIDATION_GATE_NOT_PASS"


def test_unknown_and_scope_mismatch_rows_refused(synth):
    assert m2.row_verdict(synth["cfg"], qrow("Q_NOT_IN_VIEW")) == (False, "M2_EFFECTIVE_STATUS_ROW_UNKNOWN")
    assert bind.lane_of(synth["cfg"], qrow("Q_NOT_IN_VIEW")) is None
    assert m2.row_verdict(synth["cfg"], qrow("Q_BLOCKED", method_id="m_other")) == (False, "M2_EFFECTIVE_STATUS_ROW_SCOPE_MISMATCH")


@pytest.mark.parametrize("field,value", [("status", "NOT_APPLICABLE"), ("status_after_p1", "REUSE_ACCEPTED"),
                                         ("status_after_offline", "ACCEPTED_PRODUCTION_RESULT")])
def test_raw_final_status_refused_even_when_view_says_blocked(synth, field, value):
    ok, code = m2.row_verdict(synth["cfg"], qrow("Q_BLOCKED", **{field: value}))
    assert not ok and code.startswith("M2_RAW_STATUS_FINAL")


def test_raw_accepted_path_refused(synth):
    assert m2.row_verdict(synth["cfg"], qrow("Q_BLOCKED", p1_accepted_result_path="x")) == (False, "M2_RAW_ROW_HAS_ACCEPTED_RESULT_PATH")


# ------------------------------------------------------------------------------------------------ staged wiring
def test_hook_is_wired_and_hashed():
    src = (MIRROR / "harness" / "shb_bindings.py").read_text(encoding="utf-8")
    assert "m2_status.is_admissible(cfg, row)" in src
    assert "m2_status.assert_admissible(cfg, row, allow_accepted=existing_acceptance)" in src
    assert any(p.name == "shb_effective_status.py" for p in shb_config.harness_code_paths())
    assert m2.CFG_KEY in shb_config.DEFAULTS


# ------------------------------------------------------------------------------------------------ production artefacts
@needs_live
def test_staged_pins_match_artefacts_and_live_copies():
    pins = shb_config.DEFAULTS[m2.CFG_KEY]
    for key, name in (("view_sha256", "EFFECTIVE_QUEUE_VIEW_V3_3_R2.csv"), ("sidecar_sha256", "ADJUDICATION_SIDECAR_V3_3_R2.csv")):
        assert sha(MIRROR / "p4_staging_m2" / name) == pins[key] == sha(LIVE_STAGE / name)
        assert not os.stat(LIVE_STAGE / name).st_mode & stat.S_IWRITE  # write-once artefact is read-only
    assert pins["queue_sha256"] == shb_config.DEFAULTS["queue_sha256"] == sha(LIVE / "queue_v3_2" / "MERGED_QUEUE_V3_2.csv")


def _production_cfg() -> dict:
    cfg = shb_config.load_config(None)
    cfg["queue_path"] = str(LIVE / "queue_v3_2" / "MERGED_QUEUE_V3_2.csv")
    cfg["registry_addendum_path"] = str(LIVE / "p4_staging_v3_3" / "REGISTRY_ADDENDUM_P4_V3_3_R2.csv")
    cfg["registry_addendum_sha256"] = R2_ADDENDUM_SHA
    cfg["addendum_method_allowlist"] = list(cfg["addendum_method_allowlist"]) + SHCE_IDS
    return cfg


@needs_live
def test_view_precedence_recomputes_for_every_row():
    with (LIVE_STAGE / "EFFECTIVE_QUEUE_VIEW_V3_3_R2.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 13809 and len({r["queue_id"] for r in rows}) == 13809
    for r in rows:
        assert m2.resolve_precedence(r["matched_candidates"].split(">")) == r["effective_research_status"], r["queue_id"]


@needs_live
def test_no_protected_row_admitted_on_production_queue(monkeypatch):
    m2._CACHE.clear()
    cfg = _production_cfg()
    queue, _ = bind.load_queue(cfg)
    state = m2.load(cfg)
    assert len(state.view) == len(queue) == 13809 and state.sidecar
    guarded = {r["queue_id"] for r in queue if bind.lane_of(cfg, r) is not None}
    protected = {q for q, v in state.view.items() if v["effective_research_status"] != m2.BLK}
    assert not guarded & protected
    for r in queue:
        if r["queue_id"] in state.sidecar:
            with pytest.raises(GateFail) as exc:
                bind.verify_lane_row(cfg, r, r["method_id"], r["window"], "SIDECAR_NETWORK_P3", r["network_layer"])
            assert exc.value.code == f"M2_EFFECTIVE_STATUS_{state.sidecar[r['queue_id']]}"
    # transparency: for effective-BLOCKED rows the guard changes nothing
    monkeypatch.setattr(m2, "is_admissible", lambda c, r: True)
    baseline = {r["queue_id"] for r in queue if bind.lane_of(cfg, r) is not None}
    assert guarded == {q for q in baseline if q not in protected}
    assert baseline & protected  # without the guard, protected rows do reach the lane predicate (accepted rows at least)


# ------------------------------------------------------------------------------------------------ existing acceptance
def test_existing_acceptance_tolerates_only_accepted(synth):
    cfg = synth["cfg"]
    lane = bind.verify_lane_row(cfg, qrow(f"Q_{m2.ACC}"), "m_x", "year_2017", "SIDECAR_NETWORK_P3", "CPC_patent_incidence",
                                existing_acceptance=True)
    assert lane["lane_id"] == "SIDECAR_NETWORK_P3"
    assert bind.lane_of(cfg, qrow(f"Q_{m2.ACC}")) is None  # still never admitted for new work
    for status in (m2.REUSE, m2.VIA_EXT, m2.NA, m2.NAD, m2.EQS):
        with pytest.raises(GateFail) as exc:
            bind.verify_lane_row(cfg, qrow(f"Q_{status}"), "m_x", "year_2017", "SIDECAR_NETWORK_P3", "CPC_patent_incidence",
                                 existing_acceptance=True)
        assert exc.value.code == f"M2_EFFECTIVE_STATUS_{status}"


def test_queue_snapshot_reverification_uses_existing_acceptance_flag():
    src = (MIRROR / "harness" / "queue_snapshot.py").read_text(encoding="utf-8")
    assert "existing_acceptance=True" in src
    for name in ("accept_cells.py", "cell_exec.py", "prepare_cells.py"):  # new-work paths keep the strict guard
        assert "existing_acceptance" not in (MIRROR / "harness" / name).read_text(encoding="utf-8")


@needs_live
def test_every_offline_accepted_row_still_reverifies_for_queue_snapshot():
    m2._CACHE.clear()
    cfg = _production_cfg()
    with (LIVE / "evidence" / "UPDATED_RUN_QUEUE_OFFLINE_20261210T132309250591Z_13809.csv").open(encoding="utf-8-sig", newline="") as fh:
        snap = {r["queue_id"]: r for r in csv.DictReader(fh)}
    queue, _ = bind.load_queue(cfg)
    checked = 0
    for row in queue:
        s = snap[row["queue_id"]]
        if s["status_after_offline"] != m2.ACC or s["status_after_p1"] != "BLOCKED":
            continue
        lane = bind._lane_predicate(cfg, row)
        assert lane is not None, row["queue_id"]
        bind.verify_lane_row(cfg, row, row["method_id"], bind.queue_window(cfg, row, lane), lane["lane_id"], row["network_layer"],
                             existing_acceptance=True)
        with pytest.raises(GateFail) as exc:  # the strict (new-work) path refuses the same row
            bind.verify_lane_row(cfg, row, row["method_id"], bind.queue_window(cfg, row, lane), lane["lane_id"], row["network_layer"])
        assert exc.value.code == "M2_EFFECTIVE_STATUS_ACCEPTED_PRODUCTION_RESULT"
        checked += 1
    assert checked == 1713  # 1,763 accepted - 50 P0/P1 rows carried over (status_after_p1 already ACCEPTED)


# ------------------------------------------------------------------------------------------------ R2: ambiguous strength
AMBIG = "AMBIGUOUS_R4Q2_4_BIPARTITE_STRENGTH"


@needs_live
def test_r2_ambiguous_strength_rows_stay_blocked_and_outside_sidecar():
    m2._CACHE.clear()
    cfg = _production_cfg()
    state = m2.load(cfg)
    assert sum(1 for s in state.sidecar.values() if s == m2.NAD) == 850
    assert sum(1 for s in state.sidecar.values() if s == m2.EQS) == 25
    ambiguous = {q: v for q, v in state.view.items() if v.get("kept_blocked_reason") == AMBIG}
    assert len(ambiguous) == 50
    assert {(v["method_id"], v["network_layer"]) for v in ambiguous.values()} == {
        ("strength", "CPC_patent_incidence"), ("strength", "assignee_patent_incidence")}
    for q, v in ambiguous.items():
        assert v["raw_status"] == m2.BLK and v["effective_research_status"] == m2.BLK and q not in state.sidecar
    with (LIVE_STAGE / "M2_ROW_VERIFICATION_R2.csv").open(encoding="utf-8", newline="") as fh:
        ver = {r["queue_id"]: r for r in csv.DictReader(fh)}
    assert {q for q, r in ver.items() if r["verified"] == "false"} == set(ambiguous)
    assert all(ver[q]["reason"] == AMBIG for q in ambiguous)
    # the guard does not decide these rows: it defers to the ordinary method / lane / plugin-domain gates
    queue, _ = bind.load_queue(cfg)
    for row in queue:
        if row["queue_id"] in ambiguous:
            assert m2.row_verdict(cfg, row) == (True, m2.PASS), row["queue_id"]


# ------------------------------------------------------------------------------------------------ pilot-only cells
def test_settled_cells_cover_every_non_blocked_view_row_with_label_map(synth, tmp_path):
    rows = [("Q_open", "year_2017", m2.BLK), ("Q_nad", "2016", m2.NAD), ("Q_eqs", "year_2018", m2.EQS),
            ("Q_via", "year_2019", m2.VIA_EXT), ("Q_acc", "year_2020", m2.ACC)]
    view = [{"queue_id": q, "queue_part": "BASE", "method_id": "m_y", "network_layer": "L", "window": w, "raw_status": "BLOCKED",
             "effective_research_status": s, "precedence_rule": "t", "matched_candidates": f"{s}>BLOCKED"} for q, w, s in rows]
    side = [{"queue_id": q, "method_id": "m_y", "network_layer": "L", "window": w, "effective_status": s, "reason_code": "T"}
            for q, w, s in rows if s in (m2.NAD, m2.EQS)]
    vp, sp = tmp_path / "v2.csv", tmp_path / "s2.csv"
    cfg = {**synth["cfg"], "window_label_map": {"2016": "year_2016"}}
    cfg[m2.CFG_KEY] = {**cfg[m2.CFG_KEY], "view_path": str(vp), "view_sha256": write_csv(vp, VIEW_FIELDS, view),
                       "sidecar_path": str(sp), "sidecar_sha256": write_csv(sp, SIDE_FIELDS, side)}
    m2._CACHE.clear()
    assert m2.settled_cells(cfg) == frozenset({("m_y", "L", "2016"), ("m_y", "L", "year_2016"), ("m_y", "L", "year_2018"),
                                               ("m_y", "L", "year_2019"), ("m_y", "L", "year_2020")})
    broken = copy.deepcopy(cfg)
    broken[m2.CFG_KEY]["view_sha256"] = "0" * 64
    m2._CACHE.clear()
    with pytest.raises(GateFail) as exc:
        m2.settled_cells(broken)
    assert exc.value.code == "M2_EFFECTIVE_STATUS_VIEW_SHA_MISMATCH"


@needs_live
def test_settled_cells_on_production_include_every_protected_pilot_window_cell():
    m2._CACHE.clear()
    cfg = _production_cfg()
    settled = m2.settled_cells(cfg)
    state = m2.load(cfg)
    protected = [v for v in state.view.values() if v["effective_research_status"] != m2.BLK]
    assert len(protected) == 5126
    for v in protected:
        w = cfg["window_label_map"].get(v["window"], v["window"])
        assert (v["method_id"], v["network_layer"], w) in settled


# ------------------------------------------------------------------------------------------------ round 10 item 5
def _repin(cfg: dict, tmp_path: Path, extra_rows: list[dict]) -> dict:
    """A config pinned to a different (rebuilt) view + sidecar: same queue, one more sidecar row."""
    view = [{"queue_id": f"Q_{s}", "queue_part": "BASE", "method_id": "m_x", "network_layer": "CPC_patent_incidence",
             "window": "year_2017", "raw_status": "BLOCKED", "effective_research_status": s, "precedence_rule": "t",
             "matched_candidates": f"{s}>BLOCKED"} for s in [m2.BLK] + FINAL] + [
        {**r, "queue_part": "BASE", "raw_status": "BLOCKED", "precedence_rule": "t", "matched_candidates": f"{r['effective_research_status']}>BLOCKED"}
        for r in extra_rows]
    side = [{"queue_id": f"Q_{s}", "method_id": "m_x", "network_layer": "CPC_patent_incidence", "window": "year_2017",
             "effective_status": s, "reason_code": "T"} for s in (m2.NAD, m2.EQS)] + [
        {k: r[k] for k in ("queue_id", "method_id", "network_layer", "window")} | {"effective_status": r["effective_research_status"], "reason_code": "T2"}
        for r in extra_rows]
    vp, sp = tmp_path / "view_r3.csv", tmp_path / "side_r3.csv"
    out = copy.deepcopy(cfg)
    out[m2.CFG_KEY] = {**cfg[m2.CFG_KEY], "view_path": str(vp), "view_sha256": write_csv(vp, VIEW_FIELDS, view),
                       "sidecar_path": str(sp), "sidecar_sha256": write_csv(sp, SIDE_FIELDS, side)}
    m2._CACHE.clear()
    return out


EXTRA_NAD = {"queue_id": "Q_new", "method_id": "m_x", "network_layer": "CPC_patent_incidence", "window": "year_2018",
             "effective_research_status": "NOT_APPLICABLE_DOMAIN"}


def test_manifest_binding_records_the_pinned_shas(synth):
    cfg = synth["cfg"]
    b = m2.manifest_binding(cfg)
    assert b["schema"] == m2.BINDING_SCHEMA
    assert b["view_sha256"] == cfg[m2.CFG_KEY]["view_sha256"] and b["sidecar_sha256"] == cfg[m2.CFG_KEY]["sidecar_sha256"]
    assert b["queue_sha256"] == QSHA and b["view_rows"] == 7 and b["sidecar_rows"] == 2
    assert "view_path" not in b  # location-independent: a relocated identical view is the same adjudication version


def test_binding_status_missing_same_and_changed(synth, tmp_path):
    cfg = synth["cfg"]
    assert m2.binding_status(cfg, {}) == (False, m2.CODE_BINDING_MISSING)
    manifest = {"method_id": "m_x", "window_id": "year_2017", "network_binding": {m2.MANIFEST_KEY: m2.manifest_binding(cfg)}}
    assert m2.binding_status(cfg, manifest) == (True, m2.PASS)
    m2.verify_manifest_binding(cfg, manifest)
    repinned = _repin(cfg, tmp_path, [EXTRA_NAD])
    assert m2.binding_status(repinned, manifest) == (False, m2.CODE_VIEW_CHANGED)
    with pytest.raises(GateFail) as exc:
        m2.verify_manifest_binding(repinned, manifest)
    assert exc.value.code == m2.CODE_VIEW_CHANGED and "re-prepare required" in str(exc.value)
    for field in ("view_sha256", "sidecar_sha256", "queue_sha256", "schema"):
        tampered = {**manifest, "network_binding": {m2.MANIFEST_KEY: {**manifest["network_binding"][m2.MANIFEST_KEY], field: "x"}}}
        assert m2.binding_status(cfg, tampered) == (False, m2.CODE_VIEW_CHANGED), field


def test_binding_status_fails_closed_on_artefact_defect(synth):
    cfg = synth["cfg"]
    manifest = {"network_binding": {m2.MANIFEST_KEY: m2.manifest_binding(cfg)}}
    broken = copy.deepcopy(cfg)
    broken[m2.CFG_KEY]["sidecar_sha256"] = "0" * 64
    m2._CACHE.clear()
    with pytest.raises(GateFail) as exc:
        m2.binding_status(broken, manifest)
    assert exc.value.code == "M2_EFFECTIVE_STATUS_SIDECAR_SHA_MISMATCH"


def test_verify_method_gate_checks_the_m2_binding_first(synth, tmp_path):
    cfg = synth["cfg"]
    stale = {"method_id": "m_x", "window_id": "year_2017", "lane_id": "SIDECAR_NETWORK_P3",
             "network_binding": {m2.MANIFEST_KEY: m2.manifest_binding(cfg)}}
    repinned = _repin(cfg, tmp_path, [EXTRA_NAD])
    with pytest.raises(GateFail) as exc:  # before any registry / addendum work
        bind.verify_method_gate(repinned, stale)
    assert exc.value.code == m2.CODE_VIEW_CHANGED
    with pytest.raises(GateFail) as exc:
        bind.verify_method_gate(cfg, {**stale, "network_binding": {}})
    assert exc.value.code == m2.CODE_BINDING_MISSING


def test_dispatch_block_code_for_manifest_jobs(synth, tmp_path):
    cfg = synth["cfg"]
    path = tmp_path / "CELL_MANIFEST.json"
    path.write_text(__import__("json").dumps({"method_id": "m_x", "window_id": "year_2017",
                                         "network_binding": {m2.MANIFEST_KEY: m2.manifest_binding(cfg)}}),
                    encoding="utf-8")
    for kind in ("pilot_run_1", "pilot_run_2", "run", "accept"):
        assert m2.dispatch_block_code(cfg, {"kind": kind, "manifest_path": str(path)}) is None
        assert m2.dispatch_block_code(_repin(cfg, tmp_path, [EXTRA_NAD]), {"kind": kind, "manifest_path": str(path)}) == m2.CODE_VIEW_CHANGED
        m2._CACHE.clear()
    assert m2.dispatch_block_code(cfg, {"kind": "prepare"}) is None
    assert m2.dispatch_block_code(cfg, {"kind": "run", "manifest_path": str(tmp_path / "absent.json")}) == m2.CODE_MANIFEST_UNREADABLE
    broken = copy.deepcopy(cfg)
    broken[m2.CFG_KEY]["view_sha256"] = "0" * 64
    m2._CACHE.clear()
    assert m2.dispatch_block_code(broken, {"kind": "run", "manifest_path": str(path)}) == "M2_EFFECTIVE_STATUS_VIEW_SHA_MISMATCH"


def test_context_builders_record_binding_inside_the_manifest_core():
    import shb_cells as cells  # noqa: PLC0415

    src = (MIRROR / "harness" / "shb_bindings.py").read_text(encoding="utf-8")
    assert src.count("m2_status.MANIFEST_KEY: m2_status.manifest_binding(cfg)") == 2  # P0 window + sidecar network_binding
    assert src.count("m2_status.verify_manifest_binding(cfg, manifest)") == 2  # verify_method_gate + verify_window_context
    assert "network_binding" in cells.CORE_KEYS  # -> covered by binding_sha256 (a re-pin re-prepares a new version)
    prepare = (MIRROR / "harness" / "prepare_cells.py").read_text(encoding="utf-8")
    assert "**bind.context_core(context)" in prepare  # the manifest core takes the context core (live and C1 prepare)
    contract_file = MIRROR / "harness" / "shb_pilot_contract.py"
    if contract_file.is_file():  # C1 overlaid: the binding is not part of the pilot contract (no forced pilot)
        import shb_pilot_contract as contract  # noqa: PLC0415

        assert "network_binding" not in str(contract.NETWORK_BUILDER_KEYS) and m2.MANIFEST_KEY not in contract.NETWORK_BUILDER_KEYS
