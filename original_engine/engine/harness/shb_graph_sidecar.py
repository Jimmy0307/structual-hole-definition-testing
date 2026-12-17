"""Sidecar network layers (docs\\NETWORK_ARTIFACT_CONTRACT_V1.md): manifest index, receipt verification, graph loader.

The harness reads sidecar networks only through the union of ``S\\networks\\NETWORK_MANIFEST*.csv``. For a
(layer, window) the latest PASS row wins (ordered by built_utc, shard name, row index); its receipt sha256 and every
receipt output (sha256 + bytes) must verify, otherwise GateFail. Manifest shards are append-only, so they are not
hash-bound as inputs; instead every execution re-checks that the recorded receipt is still the latest PASS row
(``SIDECAR_NETWORK_SUPERSEDED_BY_REBUILD`` otherwise).

Graph dict returned by :func:`load_sidecar_graph` (always a NEW dict; inputs are never mutated):
  common:      node_ids (tuple, sorted), degree (tuple), node_count, edge_count, isolate_count, max_degree,
               core_constraint=None, network_layer, window_id, graph_type, network_dir (str), network_receipt_sha256
  one_mode_undirected: adjacency (tuple of sorted neighbour-index tuples), edge_pairs (sequence of (u, v) node ids,
               u < v, the P0 convention used by production_graph / native Tarjan)
               V3.4 (R12-RES, compact loader): the VALUES are unchanged; adjacency tuples share one int object per
               node index (8 B per entry instead of a fresh 32 B int), and edge_pairs is an immutable EdgePairsView
               over the int32 EDGES columns (len / index / slice / iteration / equality with a tuple of pairs)
               instead of a materialised tuple of m 2-tuples.  Same file checks, same failure codes.
  one_mode_directed:   out_adjacency, in_adjacency (sorted index tuples), arc_pairs (tuple of (src, dst) node ids);
               degree = distinct in+out neighbours; edge_count = number of arcs
  two_mode:    patent_ids (tuple, sorted), memberships (tuple aligned with node index of sorted patent-index
               tuples); degree = number of patents per node; edge_count = incidence rows
"""
from __future__ import annotations

import csv
import os
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Iterator

from shb_config import networks_dir
from shb_io import GateFail, canonical_sha256, read_json, sha256_file

PASS_STATUS = "NETWORK_PASS_BUILT_SIDECAR"
RECEIPT_SCHEMA = "shb-sidecar-network-receipt/1"
BINDING_STATUS = "PASS_SIDECAR_NETWORK_BUILT_P3"
GRAPH_TYPES = ("one_mode_undirected", "one_mode_directed", "two_mode")
GRAPH_TYPE_ALIASES = {"one_mode_undirected_binary": "one_mode_undirected"}
LAYER_FILE = {"one_mode_undirected": "EDGES.parquet", "one_mode_directed": "ARCS.parquet", "two_mode": "INCIDENCE.parquet"}
ANNUAL_RE = re.compile(r"^year_(\d{4})$")
COUNT_KEYS = ("node_count", "edge_count", "isolate_count", "max_degree")


def normalise_graph_type(value: Any) -> str:
    text = GRAPH_TYPE_ALIASES.get(value, value)
    if text not in GRAPH_TYPES:
        raise GateFail("GRAPH_TYPE_UNKNOWN", repr(value))
    return text


def _read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def manifest_shards(cfg: dict[str, Any]) -> list[Path]:
    base = networks_dir(cfg)
    return sorted(base.glob(cfg["network_manifest_glob"])) if base.is_dir() else []


def manifest_union_digest(cfg: dict[str, Any]) -> str:
    """Digest of every manifest shard (name + sha256); a new build therefore triggers a re-prepare."""
    entries = []
    for shard in manifest_shards(cfg):
        try:
            entries.append([shard.name, sha256_file(shard)])
        except OSError:
            entries.append([shard.name, "UNREADABLE"])
    return canonical_sha256(entries)


def _inside(path: Path, base: Path) -> bool:
    p, b = os.path.normcase(str(path.resolve())), os.path.normcase(str(base.resolve()))
    return p == b or p.startswith(b.rstrip("\\/") + os.sep)


class NetworkIndex:
    """Union of the append-only manifest shards; latest PASS row per (layer, window)."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.base = networks_dir(cfg)
        self.latest_pass: dict[tuple[str, str], dict[str, Any]] = {}
        self.latest_any: dict[tuple[str, str], dict[str, Any]] = {}
        self._verified: dict[tuple[str, str], dict[str, Any]] = {}
        for shard in manifest_shards(cfg):
            for index, row in enumerate(_read_rows(shard)):
                key = (row.get("network_layer", ""), row.get("window_id", ""))
                entry = {**row, "_shard": shard.name, "_row_index": index}
                rank = (row.get("built_utc", ""), shard.name, index)
                if key not in self.latest_any or rank > self._rank(self.latest_any[key]):
                    self.latest_any[key] = entry
                if row.get("status") == PASS_STATUS and (key not in self.latest_pass or rank > self._rank(self.latest_pass[key])):
                    self.latest_pass[key] = entry

    @staticmethod
    def _rank(row: dict[str, Any]) -> tuple[str, str, int]:
        return (row.get("built_utc", ""), row["_shard"], row["_row_index"])

    def pass_row(self, layer: str, window_id: str) -> dict[str, Any] | None:
        return self.latest_pass.get((layer, window_id))

    def status(self, layer: str, window_id: str) -> str:
        if (layer, window_id) in self.latest_pass:
            return PASS_STATUS
        row = self.latest_any.get((layer, window_id))
        return row.get("status", "UNKNOWN") if row else "NOT_BUILT"

    def layer_graph_type(self, layer: str, window_id: str) -> str:
        row = self.pass_row(layer, window_id)
        if row is None:
            raise GateFail("SIDECAR_NETWORK_NOT_PASS", f"{layer}/{window_id}")
        return normalise_graph_type(row.get("graph_type"))

    def graph_layer(self, layer: str, window_id: str) -> str:
        """Layer the loaded graph carries (receipt ``network_layer``): the index key itself, or for a V3.4 network
        variant row the base layer it is a variant of (plugins check that the graph layer equals the receipt's)."""
        row = self.pass_row(layer, window_id)
        if row is None:
            raise GateFail("SIDECAR_NETWORK_NOT_PASS", f"{layer}/{window_id}")
        return (row.get(RECEIPT_LAYER_COLUMN) or layer) if row.get(VARIANT_ID_COLUMN) else layer

    def pilot_window(self, layer: str, preferred: str) -> tuple[str | None, str]:
        """``preferred`` (year_2016) if its network is PASS, else the earliest PASS annual window (recorded reason)."""
        if self.pass_row(layer, preferred) is not None:
            return preferred, f"{preferred.upper()}_NETWORK_PASS"
        annual = sorted((int(m.group(1)), w) for (lay, w) in self.latest_pass if lay == layer and (m := ANNUAL_RE.match(w)))
        if not annual:
            return None, f"NO_PASS_ANNUAL_WINDOW;{preferred}={self.status(layer, preferred)}"
        return annual[0][1], f"{preferred.upper()}_NETWORK_{self.status(layer, preferred)};EARLIEST_PASS_ANNUAL_WINDOW"

    def verified(self, layer: str, window_id: str) -> dict[str, Any]:
        key = (layer, window_id)
        if key not in self._verified:
            row = self.pass_row(layer, window_id)
            if row is None:
                raise GateFail("SIDECAR_NETWORK_NOT_PASS", f"{layer}/{window_id}:{self.status(layer, window_id)}")
            self._verified[key] = verify_receipt(self.cfg, row)
        return self._verified[key]


def _resolve(path_text: str, base: Path) -> Path:
    path = Path(path_text)
    return path if path.is_absolute() else base / path


VARIANT_ID_COLUMN = "network_variant_id"
RECEIPT_LAYER_COLUMN = "receipt_network_layer"


def _variant_expectation(row: dict[str, Any], receipt: dict[str, Any]) -> tuple[str, bool]:
    """V3.4 (R12-B3 OQ1): a network VARIANT is indexed under its own key (manifest ``network_layer``, e.g.
    CPC_subclass_projection__frac_s_minus_1_v1) while its receipt keeps the base layer it is a variant of.  A variant row
    must name both the base layer (``receipt_network_layer``) and ``network_variant_id``, and the receipt must carry the
    same ``network_variant.network_variant_id``; a variant receipt can never be indexed as a base layer and vice versa.
    Rows without these columns (every V3.3 manifest) keep the exact V3.3 rule: receipt layer == manifest layer."""
    variant_id = row.get(VARIANT_ID_COLUMN) or ""
    receipt_variant = (receipt.get("network_variant") or {}).get("network_variant_id") or ""
    if not variant_id:
        return row.get("network_layer", ""), bool(receipt_variant)
    base = row.get(RECEIPT_LAYER_COLUMN) or ""
    bad = not base or base == row.get("network_layer", "") or receipt_variant != variant_id
    return base, bad


def verify_receipt(cfg: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    """Verify a manifest PASS row: receipt sha256, receipt content against the row, every output's sha256 and bytes."""
    base = networks_dir(cfg)
    layer, window_id = row.get("network_layer", ""), row.get("window_id", "")
    where = f"{layer}/{window_id}"
    receipt_path = _resolve(row.get("receipt_path", ""), base)
    if not _inside(receipt_path, base):
        raise GateFail("SIDECAR_NETWORK_RECEIPT_OUTSIDE_NETWORKS_DIR", str(receipt_path))
    if not receipt_path.is_file():
        raise GateFail("SIDECAR_NETWORK_RECEIPT_MISSING", str(receipt_path))
    receipt_sha = sha256_file(receipt_path)
    if receipt_sha != row.get("receipt_sha256"):
        raise GateFail("SIDECAR_NETWORK_RECEIPT_SHA256_MISMATCH", where)
    receipt = read_json(receipt_path)
    graph_type = normalise_graph_type(receipt.get("graph_type"))
    receipt_layer, variant_failure = _variant_expectation(row, receipt)
    cohort = receipt.get("cohort") or {}
    if (
        receipt.get("schema") != RECEIPT_SCHEMA
        or receipt.get("status") != PASS_STATUS
        or receipt.get("network_layer") != receipt_layer
        or variant_failure
        or receipt.get("window_id") != window_id
        or graph_type != normalise_graph_type(row.get("graph_type"))
        or receipt.get("network_fingerprint_sha256") != row.get("network_fingerprint_sha256")
        or not receipt.get("network_fingerprint_sha256")
    ):
        raise GateFail("SIDECAR_NETWORK_RECEIPT_CONTENT_MISMATCH", where)
    if (
        cohort.get("cohort_id") != cfg["cohort_id"]
        or not cohort.get("sorted_patent_id_sha256")
        or cohort.get("sorted_patent_id_sha256") != cohort.get("recomputed_sorted_patent_id_sha256")
        or cohort.get("sorted_patent_id_sha256") != row.get("cohort_sorted_patent_id_sha256")
    ):
        raise GateFail("SIDECAR_NETWORK_COHORT_BINDING_FAIL", where)
    counts = receipt.get("counts") or {}
    for key in COUNT_KEYS:
        if row.get(key) not in (None, "") and counts.get(key) is not None and int(row[key]) != int(counts[key]):
            raise GateFail("SIDECAR_NETWORK_MANIFEST_COUNT_MISMATCH", f"{where}:{key}")
    network_dir = receipt_path.parent
    files: dict[str, dict[str, Any]] = {}
    for output in receipt.get("outputs") or []:
        path = _resolve(str(output.get("path", "")), network_dir)
        if not _inside(path, network_dir) or not path.is_file():
            raise GateFail("SIDECAR_NETWORK_OUTPUT_MISSING", f"{where}:{output.get('path')}")
        if path.stat().st_size != int(output.get("bytes", -1)) or sha256_file(path) != output.get("sha256"):
            raise GateFail("SIDECAR_NETWORK_OUTPUT_SHA256_MISMATCH", f"{where}:{path.name}")
        files[path.name] = {"path": str(path), "sha256": output["sha256"], "bytes": int(output["bytes"]),
                            "rows": output.get("rows")}
    for name in ("NODES.parquet", LAYER_FILE[graph_type]):
        if name not in files:
            raise GateFail("SIDECAR_NETWORK_OUTPUT_MISSING", f"{where}:{name}")
    return {
        "row": {k: v for k, v in row.items()},
        "receipt": receipt,
        "receipt_path": str(receipt_path),
        "receipt_sha256": receipt_sha,
        "network_dir": str(network_dir),
        "graph_type": graph_type,
        "files": files,
        "counts": {key: counts.get(key) for key in (*COUNT_KEYS, "arc_count", "incidence_rows")},
    }


def estimate_load_bytes(cfg: dict[str, Any], expectation: dict[str, Any]) -> int:
    """Conservative Python-object footprint of :func:`load_sidecar_graph` from receipt counts (no file read)."""
    k = cfg["graph_load_bytes"]
    nodes = int(expectation.get("node_count") or 0)
    graph_type = expectation.get("graph_type")
    if graph_type == "one_mode_directed":
        arcs = int(expectation.get("arc_count") or expectation.get("edge_count") or 0)
        return int(k["base"] + k["per_node"] * nodes + k["per_arc"] * arcs)
    if graph_type == "two_mode":
        rows = int(expectation.get("incidence_rows") or expectation.get("edge_count") or 0)
        return int(k["base"] + k["per_node"] * nodes + k["per_incidence"] * rows)
    return int(k["base"] + k["per_node"] * nodes + k["per_edge"] * int(expectation.get("edge_count") or 0))


# ---------------------------------------------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------------------------------------------

def _fail(detail: str) -> GateFail:
    return GateFail("SIDECAR_GRAPH_CONTRACT_FAIL", detail)


def _verify_file(record: dict[str, Any]) -> Path:
    path = Path(record["path"])
    if not path.is_file() or path.stat().st_size != int(record["bytes"]) or sha256_file(path) != record["sha256"]:
        raise GateFail("SIDECAR_NETWORK_OUTPUT_SHA256_MISMATCH", str(path))
    return path


def _check_row_count(path: Path, expected: Any, key: str) -> None:
    import pyarrow.parquet as pq  # noqa: PLC0415

    if expected is None:
        raise _fail(f"RECEIPT_COUNT_MISSING:{key}")
    reader = pq.ParquetFile(path)
    try:
        rows = reader.metadata.num_rows
    finally:
        reader.close()
    if int(rows) != int(expected):
        raise _fail(f"{path.name}:parquet_rows={rows}:receipt_{key}={expected}")


def _read_nodes(path: Path) -> tuple[tuple[str, ...], tuple[int, ...], tuple[int, ...]]:
    import pyarrow.parquet as pq  # noqa: PLC0415

    table = pq.read_table(path, columns=["node_index", "node_id", "membership_count", "degree"])
    index = table.column("node_index").to_pylist()
    node_ids = tuple(table.column("node_id").to_pylist())
    if index != list(range(len(node_ids))):
        raise _fail("NODE_INDEX_NOT_RANK")
    if any(not isinstance(n, str) or not n for n in node_ids) or any(a >= b for a, b in zip(node_ids, node_ids[1:])):
        raise _fail("NODE_IDS_NOT_STRICTLY_SORTED_UNIQUE")
    degree = tuple(int(d) for d in table.column("degree").to_pylist())
    membership = tuple(int(m) for m in table.column("membership_count").to_pylist())
    return node_ids, degree, membership


def _index_columns(path: Path, names: tuple[str, str], n: int):
    import numpy as np  # noqa: PLC0415
    import pyarrow.parquet as pq  # noqa: PLC0415

    table = pq.read_table(path, columns=list(names))
    a = table.column(names[0]).to_numpy().astype(np.int64, copy=False)
    b = table.column(names[1]).to_numpy().astype(np.int64, copy=False)
    if len(a) and (a.min() < 0 or b.min() < 0 or a.max() >= n or b.max() >= n):
        raise _fail(f"{path.name}_INDEX_OUT_OF_RANGE")
    return a, b


def _grouped(keys, values, n: int) -> tuple[tuple[int, ...], ...]:
    """Tuple (length n) of sorted value tuples grouped by key (numpy lexsort; no per-element Python loops)."""
    import numpy as np  # noqa: PLC0415

    order = np.lexsort((values, keys))
    ks, vs = keys[order], values[order]
    bounds = np.searchsorted(ks, np.arange(n + 1))
    flat = vs.tolist()
    return tuple(tuple(flat[bounds[i]:bounds[i + 1]]) for i in range(n))


class EdgePairsView(Sequence):
    """Immutable sequence: item k = (node_ids[u[k]], node_ids[v[k]]), u < v, EDGES order (V3.4 compact loader).

    Plugin contract (V3.4 R2, AUDIT_V3_4 L-6): ``graph["edge_pairs"]`` of a sidecar one-mode undirected graph is this
    read-only ``collections.abc.Sequence`` of 2-tuples, no longer a tuple.  Plugins may index, iterate, take
    ``len`` and test membership; they must not rely on ``isinstance(..., tuple)``, concatenation or mutation."""

    __slots__ = ("_u", "_v", "_ids")

    def __init__(self, u, v, node_ids: tuple[str, ...]) -> None:
        u.flags.writeable = False
        v.flags.writeable = False
        self._u, self._v, self._ids = u, v, node_ids

    def __len__(self) -> int:
        return int(self._u.size)

    def _pairs(self, u, v) -> Iterator[tuple[str, str]]:
        ids = self._ids
        for a, b in zip(u.tolist(), v.tolist()):
            yield (ids[a], ids[b])

    def __getitem__(self, k):
        if isinstance(k, slice):
            return tuple(self._pairs(self._u[k], self._v[k]))
        if k < 0:
            k += len(self)
        if not 0 <= k < len(self):
            raise IndexError(k)
        return (self._ids[int(self._u[k])], self._ids[int(self._v[k])])

    def __iter__(self) -> Iterator[tuple[str, str]]:
        step = 1 << 20
        for s in range(0, len(self), step):
            yield from self._pairs(self._u[s:s + step], self._v[s:s + step])

    def __eq__(self, other: object) -> bool:
        if isinstance(other, EdgePairsView):
            return (self._ids == other._ids and self._u.size == other._u.size
                    and bool((self._u == other._u).all() and (self._v == other._v).all()))
        if isinstance(other, (tuple, list)):
            return len(other) == len(self) and all(a == b for a, b in zip(self, other))
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]


def _compact_adjacency(u, v, n: int) -> tuple[tuple[int, ...], ...]:
    """Sorted neighbour tuples: lower neighbours (edges grouped by v, u ascending by the stable sort of the sorted
    EDGES) followed by the contiguous upper block v[ptr_u[i]:ptr_u[i+1]]; elements are the shared ints of range(n)."""
    import operator  # noqa: PLC0415

    import numpy as np  # noqa: PLC0415

    ints = list(range(n))
    ptr_u = np.searchsorted(u, np.arange(n + 1, dtype=np.int64))
    order_v = np.argsort(v, kind="stable")
    lower = u[order_v]
    del order_v
    ptr_v = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(np.bincount(v, minlength=n), out=ptr_v[1:])
    out: list[tuple[int, ...]] = []
    append = out.append
    for i in range(n):
        lo_a, lo_b = int(ptr_v[i]), int(ptr_v[i + 1])
        up_a, up_b = int(ptr_u[i]), int(ptr_u[i + 1])
        k = (lo_b - lo_a) + (up_b - up_a)
        if k == 0:
            append(())
        elif k == 1:
            append((ints[(lower[lo_a:lo_b].tolist() + v[up_a:up_b].tolist())[0]],))
        else:
            append(operator.itemgetter(*(lower[lo_a:lo_b].tolist() + v[up_a:up_b].tolist()))(ints))
    return tuple(out)


def _undirected(path: Path, node_ids: tuple[str, ...]) -> dict[str, Any]:
    import numpy as np  # noqa: PLC0415
    import pyarrow.parquet as pq  # noqa: PLC0415

    n = len(node_ids)
    table = pq.read_table(path, columns=["u", "v"])
    u = table.column("u").to_numpy()
    v = table.column("v").to_numpy()
    del table
    if len(u) and (u.min() < 0 or v.min() < 0 or u.max() >= n or v.max() >= n):
        raise _fail(f"{path.name}_INDEX_OUT_OF_RANGE")
    u = u.astype(np.int32 if n < 2 ** 31 else np.int64, copy=False)
    v = v.astype(np.int32 if n < 2 ** 31 else np.int64, copy=False)
    if len(u) and not bool(np.all(u < v)):
        raise _fail("EDGES_NOT_U_LT_V")
    if len(u) > 1 and not bool(np.all((u[1:] > u[:-1]) | ((u[1:] == u[:-1]) & (v[1:] > v[:-1])))):
        raise _fail("EDGES_NOT_SORTED_UNIQUE")
    adjacency = _compact_adjacency(u, v, n)
    edge_pairs = EdgePairsView(u, v, node_ids)
    return {"adjacency": adjacency, "edge_pairs": edge_pairs, "degree": tuple(len(a) for a in adjacency),
            "edge_count": len(edge_pairs)}


def _directed(path: Path, node_ids: tuple[str, ...]) -> dict[str, Any]:
    import numpy as np  # noqa: PLC0415

    n = len(node_ids)
    src, dst = _index_columns(path, ("src", "dst"), n)
    if len(src) and bool(np.any(src == dst)):
        raise _fail("ARCS_SELF_LOOP")
    if len(src) > 1 and not bool(np.all((src[1:] > src[:-1]) | ((src[1:] == src[:-1]) & (dst[1:] > dst[:-1])))):
        raise _fail("ARCS_NOT_SORTED_UNIQUE")
    out_adj = _grouped(src, dst, n)
    in_adj = _grouped(dst, src, n)
    degree = tuple(len(set(o) | set(i)) for o, i in zip(out_adj, in_adj))
    arc_pairs = tuple((node_ids[a], node_ids[b]) for a, b in zip(src.tolist(), dst.tolist()))
    return {"out_adjacency": out_adj, "in_adjacency": in_adj, "arc_pairs": arc_pairs, "degree": degree,
            "edge_count": len(arc_pairs)}


def _two_mode(path: Path, node_ids: tuple[str, ...]) -> dict[str, Any]:
    import numpy as np  # noqa: PLC0415
    import pyarrow.parquet as pq  # noqa: PLC0415

    n = len(node_ids)
    table = pq.read_table(path, columns=["patent_id", "node_index"])
    patents = table.column("patent_id").to_pylist()
    nodes = table.column("node_index").to_numpy().astype(np.int64, copy=False)
    if len(nodes) and (nodes.min() < 0 or nodes.max() >= n):
        raise _fail("INCIDENCE_INDEX_OUT_OF_RANGE")
    if any(not isinstance(p, str) or not p for p in patents):
        raise _fail("INCIDENCE_PATENT_ID_INVALID")
    pairs = list(zip(patents, nodes.tolist()))
    if any(a >= b for a, b in zip(pairs, pairs[1:])):
        raise _fail("INCIDENCE_NOT_SORTED_UNIQUE")
    patent_ids = tuple(sorted(set(patents)))
    position = {p: i for i, p in enumerate(patent_ids)}
    patent_index = np.fromiter((position[p] for p in patents), dtype=np.int64, count=len(patents))
    memberships = _grouped(nodes, patent_index, n)
    return {"patent_ids": patent_ids, "memberships": memberships, "degree": tuple(len(m) for m in memberships),
            "edge_count": len(pairs)}


def load_sidecar_graph(expectation: dict[str, Any]) -> dict[str, Any]:
    """Load one sidecar network (files re-verified by sha256) into a NEW graph dict; counts checked against the receipt."""
    receipt_path = Path(expectation["receipt_path"])
    if not receipt_path.is_file() or sha256_file(receipt_path) != expectation["receipt_sha256"]:
        raise GateFail("SIDECAR_NETWORK_RECEIPT_SHA256_MISMATCH", str(receipt_path))
    graph_type = normalise_graph_type(expectation["graph_type"])
    files = expectation["files"]
    nodes_path = _verify_file(files["NODES.parquet"])
    body_path = _verify_file(files[LAYER_FILE[graph_type]])
    body_key = {"one_mode_undirected": "edge_count", "one_mode_directed": "arc_count", "two_mode": "incidence_rows"}[graph_type]
    for path, key in ((nodes_path, "node_count"), (body_path, body_key)):  # fail closed before any large read
        _check_row_count(path, expectation.get(key), key)
    node_ids, stored_degree, membership = _read_nodes(nodes_path)
    if graph_type == "one_mode_undirected":
        body = _undirected(body_path, node_ids)
    elif graph_type == "one_mode_directed":
        body = _directed(body_path, node_ids)
    else:
        body = _two_mode(body_path, node_ids)
        if body["degree"] != membership:
            raise _fail("MEMBERSHIP_COUNT_PARITY")
    degree = body["degree"]
    if degree != stored_degree:
        raise _fail("NODE_DEGREE_PARITY")
    graph = {
        **body,
        "node_ids": node_ids,
        "degree": degree,
        "node_count": len(node_ids),
        "isolate_count": sum(1 for d in degree if d == 0),
        "max_degree": max(degree, default=0),
        "core_constraint": None,
        "network_layer": expectation["network_layer"],
        "window_id": expectation["window_id"],
        "graph_type": graph_type,
        "network_dir": str(expectation["network_dir"]),
        "network_receipt_sha256": expectation["receipt_sha256"],
    }
    checks = {"node_count": graph["node_count"], "isolate_count": graph["isolate_count"], "max_degree": graph["max_degree"]}
    if graph_type == "one_mode_undirected":
        checks["edge_count"] = graph["edge_count"]
    elif graph_type == "one_mode_directed":
        checks["arc_count"] = graph["edge_count"]
    else:
        checks["incidence_rows"] = graph["edge_count"]
    for key, actual in checks.items():
        expected = expectation.get(key)
        if expected is None:
            if key in ("node_count", "edge_count", "arc_count", "incidence_rows"):
                raise _fail(f"RECEIPT_COUNT_MISSING:{key}")
            continue
        if int(expected) != int(actual):
            raise _fail(f"{key}:receipt={expected}:loaded={actual}")
    return graph
