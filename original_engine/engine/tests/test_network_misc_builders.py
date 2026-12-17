"""Unit tests for networks/builders (assignee incidence rebind, blocked rows, inventor probe, citation measurement).

Run: python -B -m pytest tests/test_network_misc_builders.py -q -p no:cacheprovider
All tests use tmp_path fixtures; no real data is written.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

BUILDERS = Path(__file__).resolve().parents[1] / "networks" / "builders"
sys.path.insert(0, str(BUILDERS))

import build_assignee_incidence as bai  # noqa: E402
import measure_citation_rules as mcr  # noqa: E402
import netcommon as nc  # noqa: E402
import write_blocked_rows as wbr  # noqa: E402


# ---------- netcommon ----------

def test_digest_sorted_ids_matches_reference_formula():
    ids = ["9226437", "9226438", "RE45000"]
    h = hashlib.sha256()
    for p in ids:
        b = p.encode("ascii")
        h.update(len(b).to_bytes(8, "big"))
        h.update(b)
    assert nc.digest_sorted_ids(ids) == (3, h.hexdigest())


def test_canonical_rows_and_table_hash_agree_and_use_repr_floats():
    t = pa.table({"a": pa.array([1, 2], pa.int32()), "b": ["x", "y"], "c": [0.1, 1.0 / 3]})
    expected = hashlib.sha256(f"1\tx\t{0.1!r}\n2\ty\t{1.0 / 3!r}\n".encode()).hexdigest()
    assert nc.canonical_table_sha256(t, ["a", "b", "c"]) == expected
    assert nc.canonical_rows_sha256([[1, 2], ["x", "y"], [0.1, 1.0 / 3]]) == expected


def test_window_ids_are_the_25_contract_windows():
    w = nc.window_ids()
    assert len(w) == 25 and len({k for k, _ in w}) == 25
    assert nc.WINDOWS["pooled_2016_2025"] == list(range(2016, 2026))
    assert nc.WINDOWS["rolling5_2021_2025"] == [2021, 2022, 2023, 2024, 2025]
    assert nc.LEGACY_WINDOW_LABELS == {"2016": "year_2016"}


@pytest.fixture()
def tmp_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(nc, "NETWORKS", tmp_path)
    monkeypatch.setattr(nc, "MANIFEST_SHARD", tmp_path / "NETWORK_MANIFEST_test.csv")
    return tmp_path


def test_append_blocked_once_is_idempotent(tmp_manifest):
    assert nc.append_blocked_once("L", "year_2016", "two_mode", "BLOCKED_INPUT:X", "abc")
    assert not nc.append_blocked_once("L", "year_2016", "two_mode", "BLOCKED_INPUT:X", "abc")
    rows = nc.read_manifest_shard()
    assert len(rows) == 1 and list(rows[0]) == nc.MANIFEST_COLUMNS and rows[0]["builder_id"] == nc.BUILDER_ID


def test_verify_receipt_detects_tampering(tmp_path):
    out = tmp_path / "NODES.parquet"
    out.write_bytes(b"abc")
    rec = tmp_path / "NETWORK_RECEIPT.json"
    rec.write_text(json.dumps({"status": "NETWORK_PASS_BUILT_SIDECAR",
                               "outputs": [{"path": str(out), "bytes": 3, "sha256": nc.sha256_file(out)}]}))
    assert nc.verify_receipt(rec) == (True, "VERIFIED")
    out.write_bytes(b"abd")
    assert nc.verify_receipt(rec)[1].startswith("OUTPUT_SHA_MISMATCH")
    assert nc.verify_receipt(tmp_path / "missing.json") == (False, "NO_RECEIPT")


def test_network_fingerprint_depends_on_every_component():
    base = nc.network_fingerprint("L", "w", "two_mode", {"a": 1}, "c", {"N": "1", "I": "2"})
    assert base == nc.network_fingerprint("L", "w", "two_mode", {"a": 1}, "c", {"I": "2", "N": "1"})
    assert base != nc.network_fingerprint("L", "w", "two_mode", {"a": 2}, "c", {"N": "1", "I": "2"})
    assert base != nc.network_fingerprint("L", "w", "two_mode", {"a": 1}, "c", {"N": "1", "I": "3"})


# ---------- assignee incidence rebind ----------

def _write_source(root: Path, rows: list[tuple[str, str, int]]) -> None:
    d = root / "year_2016"
    d.mkdir(parents=True)
    pq.write_table(pa.table({"patent_id": [r[0] for r in rows], "entity_id": [r[1] for r in rows],
                             "assignee_id": [r[1] for r in rows],
                             "grant_year": pa.array([r[2] for r in rows], pa.int16())}), d / "INCIDENCE.parquet")


def test_build_tables_ranks_nodes_and_sorts_incidence(tmp_path, monkeypatch):
    _write_source(tmp_path, [("200", "b", 2016), ("100", "b", 2016), ("100", "a", 2016), ("300", "c", 2016)])
    monkeypatch.setattr(bai, "SOURCE_ROOT", tmp_path)
    nodes, inc, facts = bai.build_tables("year_2016", ["100", "200", "300", "400"])
    assert nodes["node_id"].to_pylist() == ["a", "b", "c"]
    assert nodes["node_index"].to_pylist() == [0, 1, 2]
    assert nodes["degree"].to_pylist() == [1, 2, 1] and nodes["membership_count"].to_pylist() == [1, 2, 1]
    assert nodes["strength_count"].to_pylist() == [0, 0, 0]
    assert inc.to_pylist() == [{"patent_id": "100", "node_index": 0}, {"patent_id": "100", "node_index": 1},
                               {"patent_id": "200", "node_index": 1}, {"patent_id": "300", "node_index": 2}]
    assert nodes.schema.field("node_index").type == pa.int32() and nodes.schema.field("degree").type == pa.int32()
    assert inc.schema.field("node_index").type == pa.int32()
    assert facts == {"source_rows": 4, "observed_patents": 3, "cohort_patents_without_assignee": 1}
    qa = bai.qa_checks(nodes, inc)
    assert all(v for k, v in qa.items() if k not in ("u_lt_v", "recount_check"))


def test_build_tables_rejects_patent_outside_cohort(tmp_path, monkeypatch):
    _write_source(tmp_path, [("100", "a", 2016), ("999", "a", 2016)])
    monkeypatch.setattr(bai, "SOURCE_ROOT", tmp_path)
    with pytest.raises(ValueError, match="INCIDENCE_PATENT_OUTSIDE_COHORT:1"):
        bai.build_tables("year_2016", ["100"])


def test_build_tables_rejects_duplicates_and_wrong_year(tmp_path, monkeypatch):
    _write_source(tmp_path, [("100", "a", 2016), ("100", "a", 2016)])
    monkeypatch.setattr(bai, "SOURCE_ROOT", tmp_path)
    with pytest.raises(ValueError, match="DUPLICATE_INCIDENCE_PAIRS"):
        bai.build_tables("year_2016", ["100"])
    (tmp_path / "year_2016" / "INCIDENCE.parquet").unlink()
    (tmp_path / "year_2016").rmdir()
    _write_source(tmp_path, [("100", "a", 2017)])
    with pytest.raises(ValueError, match="GRANT_YEAR_OUTSIDE_WINDOW"):
        bai.build_tables("year_2016", ["100"])


def test_qa_detects_degree_mismatch():
    nodes = pa.table({"node_index": pa.array([0, 1], pa.int32()), "node_id": ["a", "b"],
                      "membership_count": pa.array([1, 1], pa.int64()), "degree": pa.array([1, 2], pa.int32()),
                      "strength_count": pa.array([0, 0], pa.int64())})
    inc = pa.table({"patent_id": ["1", "2"], "node_index": pa.array([0, 1], pa.int32())})
    assert bai.qa_checks(nodes, inc)["degree_matches_edges"] is False


# ---------- blocked rows ----------

def test_write_blocked_rows_validates_and_is_idempotent(tmp_manifest, monkeypatch):
    monkeypatch.setattr(nc, "load_cohort_fingerprints",
                        lambda: {w: {"sorted_patent_id_sha256": "f" + w} for w in nc.WINDOWS})
    with pytest.raises(ValueError):
        wbr.write_rows("citation_directed", "one_mode_directed", "NETWORK_PASS_BUILT_SIDECAR")
    with pytest.raises(ValueError):
        wbr.write_rows("citation_directed", "one_mode_directed", "BLOCKED_INPUT:")
    r1 = wbr.write_rows("citation_directed", "one_mode_directed", "BLOCKED_DEFINITION_NOT_FROZEN:citation_window_boundary")
    r2 = wbr.write_rows("citation_directed", "one_mode_directed", "BLOCKED_DEFINITION_NOT_FROZEN:citation_window_boundary")
    assert (r1["rows_appended"], r2["rows_appended"]) == (25, 0)
    rows = nc.read_manifest_shard()
    assert {r["window_id"] for r in rows} == set(nc.WINDOWS) and all(r["receipt_path"] == "" for r in rows)


def test_write_blocked_rows_refuses_when_receipt_exists(tmp_manifest, monkeypatch):
    monkeypatch.setattr(nc, "load_cohort_fingerprints",
                        lambda: {w: {"sorted_patent_id_sha256": "x"} for w in nc.WINDOWS})
    d = tmp_manifest / "L" / "year_2016"
    d.mkdir(parents=True)
    (d / "NETWORK_RECEIPT.json").write_text("{}")
    with pytest.raises(RuntimeError):
        wbr.write_rows("L", "two_mode", "BLOCKED_INPUT:X")


# ---------- inventor probe (isolated, stdlib only) ----------

def test_inventor_probe_counts_ids_only_and_never_writes_names(tmp_path):
    header = "\t".join(["patent_id", "inventor_sequence", "inventor_id", "disambig_inventor_name_first",
                        "disambig_inventor_name_last", "gender_code", "location_id"])
    body = ["100\t0\tinvA\tSECRETFIRST\tSECRETLAST\tU\tloc1", "100\t1\tinvB\tSECRETFIRST\tSECRETLAST\tU\tloc1",
            "100\t2\tinvB\tSECRETFIRST\tSECRETLAST\tU\tloc1", "200\t0\tinvA\tSECRETFIRST\tSECRETLAST\tU\tloc1",
            "50\t0\tinvC\tSECRETFIRST\tSECRETLAST\tU\tloc1", "99999999\t0\tinvD\tSECRETFIRST\tSECRETLAST\tU\tloc1"]
    src = tmp_path / "untrusted"
    src.mkdir()
    z = src / "g_inventor_disambiguated.tsv.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("g_inventor_disambiguated.tsv", header + "\n" + "\n".join(body) + "\n")
    coh = tmp_path / "cohort.csv.gz"
    with gzip.open(coh, "wt", newline="") as f:
        f.write("patent_id,grant_year\n100,2016\n200,2017\n300,2017\n")
    out_json, out_missing = tmp_path / "p.json", tmp_path / "m.csv.gz"
    proc = subprocess.run([sys.executable, "-I", "-B", str(BUILDERS / "inventor_identity_probe.py"), str(z), str(coh),
                           str(out_json), str(out_missing)], capture_output=True, text=True, cwd=str(tmp_path))
    assert proc.returncode == 0, proc.stderr
    text = out_json.read_text()
    res = json.loads(text)
    assert "SECRET" not in text and "SECRET" not in proc.stdout + proc.stderr
    assert res["rows"] == 6 and res["header_matches_dictionary"] is True
    assert res["duplicate_patent_inventor_pairs_on_cohort"] == 1
    assert res["dedup_incidence_rows_pooled"] == 3
    assert res["distinct_inventor_ids_year_2016"] == 2 and res["distinct_inventor_ids_pooled"] == 2
    assert res["rows_with_numeric_patent_id_above_cohort_max"] == 1
    assert res["zip_sha256_equals_recorded_local_receipt"] is False and res["copied_anything"] is False
    with gzip.open(out_missing, "rt") as f:
        assert list(csv.reader(f)) == [["patent_id"], ["300"]]


# ---------- citation measurement helpers ----------

def test_keycoder_is_injective_and_keeps_blank():
    kc = mcr.KeyCoder()
    keys = kc.encode(pa.array(["123", "D123", "RE123", "", "D123", "9"]))
    assert keys[0] == 123 and keys[5] == 9 and keys[3] == -1
    assert keys[1] == keys[4] and len({keys[0], keys[1], keys[2]}) == 3
    assert keys[1] >= mcr.NONDIGIT_BASE


def test_lookup_and_count_variant_direction_and_dedup():
    c_keys = np.array([10, 20, 30], dtype=np.int64)
    assert mcr.lookup(c_keys, np.array([20, 25, 31, 10])).tolist() == [1, -1, -1, 0]
    cit = np.array([10, 10, 20, 30], dtype=np.int64)  # 10->20 twice, 20->10 (reverse is a distinct arc), 30->30 loop
    ted = np.array([20, 20, 10, 30], dtype=np.int64)
    cit_pos = mcr.lookup(c_keys, cit).astype(np.int64)
    ted_sorted, ted_c = np.unique(ted, return_inverse=True)
    pairs = (cit_pos << 32) | ted_c.astype(np.int64)
    r = mcr.count_variant(pairs, cit == ted, ted_c, cit_pos, ted_sorted, c_keys, np.array([10, 20, 30, 40]), True)
    assert r == {"raw_rows": 4, "unique_arcs_incl_self_loops": 3, "self_loop_arcs": 1, "unique_arcs_excl_self_loops": 2,
                 "duplicate_ordered_rows": 1, "node_count": 4, "non_isolate_nodes": 3, "isolate_nodes": 1}
    hist = mcr.count_variant(pairs, cit == ted, ted_c, cit_pos, ted_sorted, c_keys, np.array([10, 20]), False)
    assert hist["node_count"] == 3
