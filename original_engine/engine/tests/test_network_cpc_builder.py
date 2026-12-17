"""Unit tests for the sidecar CPC network builder (tiny synthetic incidence only; no production data)."""
from __future__ import annotations

import hashlib
import itertools
import shutil
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

BUILDERS = Path(__file__).resolve().parents[1] / "networks" / "builders"
sys.path.insert(0, str(BUILDERS))

import cpc_core as core  # noqa: E402
from cpc_graph import build_layer, read_back  # noqa: E402
from cpc_receipt import network_fingerprint  # noqa: E402

SCRATCH = Path(__file__).resolve().parent / "_tmp_cpc_builder"

# patent -> (year, symbols). '98' is outside the cohort; '102' is in the cohort without CPC.
SYNTH = {
    "100": (2016, ["A01B1/00", "A01B2/00", "B01C3/00"]),
    "99": (2017, ["A01B1/00", "A01B2/00", "A01B1/00"]),   # exact duplicate row
    "101": (2017, ["C02D5/00"]),                            # lone symbol -> projection isolate
    "98": (2016, ["A01B1/00", "B99Z9/99"]),                 # out of cohort -> dropped
}
COHORT = pa.array(sorted(["100", "99", "101", "102"]))   # ['100','101','102','99']


def loader(year: int) -> pa.Table:
    rows = [(p, s) for p, (y, syms) in SYNTH.items() if y == year for s in syms]
    return pa.table({"patent_id": [r[0] for r in rows], "entity_id": [r[1] for r in rows]})


@pytest.fixture
def scratch(request):
    d = SCRATCH / request.node.name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    yield d
    shutil.rmtree(d, ignore_errors=True)
    if SCRATCH.exists() and not any(SCRATCH.iterdir()):
        SCRATCH.rmdir()


def edges(d: Path):
    return [tuple(r.values()) for r in pq.read_table(d / "EDGES.parquet").to_pylist()]


def nodes(d: Path):
    return pq.read_table(d / "NODES.parquet").to_pylist()


# --------------------------------------------------------------------------- end-to-end synthetic builds

def test_group_projection_expected_graph(scratch):
    res = build_layer("CPC_group_projection", [2016, 2017], loader, COHORT, scratch, n_partitions=2)
    assert [n["node_id"] for n in nodes(scratch)] == ["A01B1/00", "A01B2/00", "B01C3/00", "C02D5/00"]
    assert edges(scratch) == [(0, 1, 2), (0, 2, 1), (1, 2, 1)]
    nd = nodes(scratch)
    assert [n["degree"] for n in nd] == [2, 2, 2, 0]
    assert [n["strength_count"] for n in nd] == [3, 3, 2, 0]
    assert [n["membership_count"] for n in nd] == [2, 2, 1, 1]
    assert res.counts == {"node_count": 4, "edge_count": 3, "isolate_count": 1, "max_degree": 2,
                          "arc_count": None, "incidence_rows": None}
    assert res.stats["out_of_cohort_rows_dropped"] == 2
    assert res.stats["duplicate_or_collapsed_patent_node_rows"] == 1
    assert res.stats["patents_with_incidence"] == 3
    assert res.flags["pair_weight_conservation"] and res.flags["u_lt_v"] and res.flags["no_self_loops"]
    schema = pq.ParquetFile(scratch / "EDGES.parquet").schema_arrow
    assert [str(f.type) for f in schema] == ["int32", "int32", "int64"]


def test_subclass_projection_aggregates_distinct_prefixes(scratch):
    res = build_layer("CPC_subclass_projection", [2016, 2017], loader, COHORT, scratch)
    assert [n["node_id"] for n in nodes(scratch)] == ["A01B", "B01C", "C02D"]
    assert edges(scratch) == [(0, 1, 1)]
    assert [n["membership_count"] for n in nodes(scratch)] == [2, 1, 1]
    assert res.counts["isolate_count"] == 1
    # 100 -> {A01B, B01C}; 99 -> {A01B}; 101 -> {C02D}: 7 cohort rows collapse to 4
    assert res.stats["dedup_incidence_rows"] == 4
    assert res.stats["duplicate_or_collapsed_patent_node_rows"] == 3


def test_incidence_two_mode_sorted_lexically(scratch):
    res = build_layer("CPC_patent_incidence", [2016, 2017], loader, COHORT, scratch)
    rows = [tuple(r.values()) for r in pq.read_table(scratch / "INCIDENCE.parquet").to_pylist()]
    assert rows == [("100", 0), ("100", 1), ("100", 2), ("101", 3), ("99", 0), ("99", 1)]
    assert [n["degree"] for n in nodes(scratch)] == [2, 2, 1, 1]
    assert [n["strength_count"] for n in nodes(scratch)] == [0, 0, 0, 0]
    assert res.counts["incidence_rows"] == 6 and res.counts["edge_count"] == 6
    assert not (scratch / "EDGES.parquet").exists()


def test_build_is_deterministic_across_partitioning(scratch):
    a = build_layer("CPC_group_projection", [2016, 2017], loader, COHORT, scratch / "a", n_partitions=1)
    b = build_layer("CPC_group_projection", [2016, 2017], loader, COHORT, scratch / "b", n_partitions=5)
    ha = {k: v["canonical_content_sha256"] for k, v in a.outputs.items()}
    hb = {k: v["canonical_content_sha256"] for k, v in b.outputs.items()}
    assert ha == hb
    for o in a.outputs.values():
        assert read_back(Path(o["path"])) == (o["canonical_content_sha256"], o["rows"])


def test_empty_window_has_no_nodes(scratch):
    res = build_layer("CPC_group_projection", [2018], lambda y: pa.table({"patent_id": pa.array([], pa.string()),
                                                                          "entity_id": pa.array([], pa.string())}),
                      COHORT, scratch)
    assert res.counts["node_count"] == 0 and res.counts["edge_count"] == 0


# --------------------------------------------------------------------------- kernels vs brute force

def _random_incidence(rng, n_patents=60, n_nodes=25):
    p, n = [], []
    for i in range(n_patents):
        k = int(rng.integers(0, 7))
        for x in rng.choice(n_nodes, size=k, replace=False):
            p.append(i); n.append(int(x))
    return np.array(p, np.int32), np.array(n, np.int32)


def test_pair_keys_and_merge_match_brute_force():
    rng = np.random.default_rng(7)
    n_nodes = 25
    parts, truth = [], {}
    for _ in range(4):
        p, n = _random_incidence(rng, n_nodes=n_nodes)
        p, n, _ = core.dedup_incidence(p, n, n_nodes)
        starts, sizes = core.patent_groups(p)
        parts.append(core.unique_counts(core.pair_keys(starts, sizes, n, n_nodes)))
        for s, z in zip(starts, sizes):
            for a, b in itertools.combinations(n[s:s + z].tolist(), 2):
                truth[(a, b)] = truth.get((a, b), 0) + 1
    for k_parts in (1, 3, 50):
        got = {}
        for k, c in core.merge_partitions(parts, k_parts):
            u, v = core.split_keys(k, n_nodes)
            got.update({(int(a), int(b)): int(w) for a, b, w in zip(u, v, c)})
        assert got == truth


def test_sampled_recount_matches_brute_force():
    rng = np.random.default_rng(3)
    p, n = _random_incidence(rng)
    p, n, _ = core.dedup_incidence(p, n, 25)
    out = core.sampled_recount(p, n, np.arange(25))
    for x in range(25):
        pats = set(p[n == x].tolist())
        neigh = {int(b) for a, b in zip(p, n) if a in pats and b != x}
        strength = sum(int((p == q).sum()) - 1 for q in pats)
        assert out[x] == (len(neigh), strength)


def test_canonical_tsv_matches_reference_and_chunking(monkeypatch):
    cols = ["u", "node_id", "w"]
    rows = [(0, "A01B1/00", 3), (2, "B", 10 ** 12), (7, "Y02E10/50", 1)]
    arrays = [pa.array([r[i] for r in rows]) for i in range(3)]
    h = core.CanonicalTSV(cols)
    h.update(arrays)
    assert h.hexdigest() == core.reference_tsv_sha256(cols, rows)
    monkeypatch.setattr(core, "TSV_CHUNK", 1)
    h2 = core.CanonicalTSV(cols)
    h2.update([a.slice(0, 2) for a in arrays]); h2.update([a.slice(2) for a in arrays])
    assert h2.hexdigest() == h.hexdigest() and h2.rows == 3
    with pytest.raises(ValueError):
        core.CanonicalTSV(["s"]).update([pa.array(["a\tb"])])


def test_cohort_digest_matches_fingerprint_builder_definition():
    ids = ["10000000", "9226437", "9226438"]
    h = hashlib.sha256()
    for pid in ids:
        b = pid.encode("ascii"); h.update(len(b).to_bytes(8, "big")); h.update(b)
    assert core.sorted_patent_id_sha256(ids) == (3, h.hexdigest())
    with pytest.raises(ValueError):
        core.sorted_patent_id_sha256(["9", "10"])


def test_windows_and_legacy_label():
    w = core.all_windows()
    assert len(w) == 25 and w[0] == "year_2016" and w[-1] == "pooled_2016_2025"
    assert w.index("rolling3_2023_2025") < w.index("rolling5_2016_2020")
    assert core.window_years("rolling5_2021_2025") == [2021, 2022, 2023, 2024, 2025]
    assert core.LEGACY_WINDOW_LABELS["2016"] == "year_2016"
    with pytest.raises(ValueError):
        core.window_years("rolling3_2016_2019")


def test_subclass_rejects_invalid_prefix():
    with pytest.raises(ValueError):
        core.subclass_symbols(pa.array(["A01B1/00", "Z99A1/00"]))


def test_network_fingerprint_depends_on_content():
    outs = [{"path": "x/NODES.parquet", "canonical_content_sha256": "a"}]
    f1, s1 = network_fingerprint("L", "year_2016", "two_mode", {"k": 1}, "c", outs)
    f2, _ = network_fingerprint("L", "year_2016", "two_mode", {"k": 1}, "c", [{**outs[0], "canonical_content_sha256": "b"}])
    assert f1 != f2 and len(s1) == 64


def test_receipt_verifies_and_detects_tampering(scratch):
    import json
    from cpc_inputs import file_record
    from cpc_receipt import PASS, RECEIPT_SCHEMA, verify_receipt, write_json_atomic
    res = build_layer("CPC_group_projection", [2016, 2017], loader, COHORT, scratch)
    outputs = [{**file_record(Path(o["path"])), "rows": o["rows"], "canonical_content_sha256": o["canonical_content_sha256"]}
               for _, o in sorted(res.outputs.items())]
    sem = {"node_universe": "synthetic"}
    fp, _ = network_fingerprint("CPC_group_projection", "year_2016", "one_mode_undirected", sem, "c0", outputs)
    rec = {"schema": RECEIPT_SCHEMA, "status": PASS, "network_layer": "CPC_group_projection", "window_id": "year_2016",
           "graph_type": "one_mode_undirected", "semantic_contract": sem, "cohort": {"sorted_patent_id_sha256": "c0"},
           "outputs": outputs, "builder": {"code": [{"path": "x", "sha256": "y"}]}, "network_fingerprint_sha256": fp}
    write_json_atomic(scratch / "NETWORK_RECEIPT.json", rec)
    assert verify_receipt(scratch, "CPC_group_projection", "year_2016")[:2] == (True, "VERIFIED")
    assert verify_receipt(scratch, "CPC_group_projection", "year_2016", [{"path": "x", "sha256": "z"}])[1] == "BUILDER_CODE_CHANGED"
    assert verify_receipt(scratch, "CPC_group_projection", "year_2017")[1] == "RECEIPT_IDENTITY_MISMATCH"
    with (scratch / "EDGES.parquet").open("ab") as f:
        f.write(b"x")
    assert verify_receipt(scratch, "CPC_group_projection", "year_2016")[1].startswith("OUTPUT_HASH_MISMATCH")
    rec["network_fingerprint_sha256"] = "0" * 64
    (scratch / "NETWORK_RECEIPT.json").write_text(json.dumps(rec), encoding="utf-8")
    assert not verify_receipt(scratch, "CPC_group_projection", "year_2016")[0]


def test_isolates_are_retained_and_counted(scratch):
    def only_singletons(year):
        return pa.table({"patent_id": ["100", "101", "99"], "entity_id": ["A01B1/00", "B01C3/00", "C02D5/00"]})
    res = build_layer("CPC_group_projection", [2016], only_singletons, COHORT, scratch)
    assert res.counts["node_count"] == 3 and res.counts["edge_count"] == 0 and res.counts["isolate_count"] == 3
    assert pq.read_table(scratch / "EDGES.parquet").num_rows == 0
    assert [n["degree"] for n in nodes(scratch)] == [0, 0, 0]
