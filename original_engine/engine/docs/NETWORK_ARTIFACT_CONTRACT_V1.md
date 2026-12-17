# Sidecar network artifact contract V1 (frozen 2026-12-08, P3 network unlock)

`S` = `...\offline_engineering_20261207\offline_supervisor_20261208`. This contract is **additive**: nothing under P0, P1, `temporal_assignee\`, `decade_data\` or other earlier folders may be written. Network builders write only under `S\networks\`; the harness reads only through `S\networks\NETWORK_MANIFEST.csv`.

## 1. Semantics come from the frozen contracts, not from this file

Each layer's graph definition (node universe, projection rule, binary-edge rule, direction, weights, current versus at-issue CPC, window membership) **must** be taken verbatim from:
- `01_FINAL_MEASUREMENT_CONTRACT.md` §2,
- `FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json` (`network_layers.*`),
- `CPC_SUBGROUP_UNIT_AUDIT_20261204.md`, as cited for each layer in `S\registry\VALIDATED_NETWORK_INPUT_MANIFEST.csv`.

The builder copies the relevant contract text and its sha256 into the receipt.

If any element is not frozen there, do not build the layer. Mark it `BLOCKED_DEFINITION_NOT_FROZEN:<element>` and leave it unbuilt. Examples: citation internal-window boundary; inventor release identity.

**Patent cohort:**
- Every window uses exactly the ALL_UTILITY patent set from `production_cohort_window_fingerprints_20261207\COHORT_WINDOW_FINGERPRINTS_ALL_POPULATIONS.csv`.
- The builder recomputes `sorted_patent_id_sha256` from the patents it actually used and must equal that row. Otherwise: `COHORT_FINGERPRINT_MISMATCH`, no output.

**Windows:** 25 windows, ids as in that CSV:
- `year_2016`..`year_2025`;
- `rolling3_2016_2018`..`rolling3_2023_2025`;
- `rolling5_2016_2020`..`rolling5_2021_2025`;
- `pooled_2016_2025`.

The queue's legacy label `2016` maps to `year_2016`. The builder records this mapping and never invents it silently.

## 2. Files per layer × window: `S\networks\<network_layer>\<window_id>\`

Every column is typed exactly as specified. Rows are sorted as specified so that content hashes are deterministic.

| graph_type | Files |
|---|---|
| `one_mode_undirected` (projections) | `NODES.parquet` and `EDGES.parquet` |
| `two_mode` (incidence) | `NODES.parquet` (side = actor) and `INCIDENCE.parquet` |
| `one_mode_directed` (citation) | `NODES.parquet` and `ARCS.parquet` |

**`NODES.parquet`:**
- `node_index` int32, 0..n-1;
- `node_id` string; rows sorted by `node_id`, and `node_index` = rank;
- `membership_count` int64 (number of window patents the node is on);
- `degree` int32 (projections: distinct neighbours; incidence: number of patents; directed: in+out distinct neighbours);
- `strength_count` int64 (sum of `shared_patent_count` over incident edges; 0 for incidence and directed).

The node universe is every entity on ≥1 window patent, so projection isolates are included, as in the assignee core.

**`EDGES.parquet`:** one row per unordered pair, `u < v`, sorted by (u, v):
- `u` int32;
- `v` int32;
- `shared_patent_count` int64 ≥ 1 (number of window patents shared);
- `fractional_weight` float64. Include it **only** if the frozen contract defines the layer's fractional rule (assignee rule: sum over shared patents of 1/(team_size−1)). Otherwise omit the column and record `fractional_rule: null`.

There are no self-loops. A binary edge exists iff `shared_patent_count ≥ 1`.

**`INCIDENCE.parquet`:** `patent_id` string, `node_index` int32; unique pairs, sorted (patent_id, node_index).

**`ARCS.parquet`:** `src` int32, `dst` int32, `arc_count` int64; no self-loops; sorted.

## 3. `NETWORK_RECEIPT.json` (written last, atomically; its presence means the build completed)

```json
{"schema": "shb-sidecar-network-receipt/1", "network_layer": "...", "window_id": "...", "graph_type": "...",
 "status": "NETWORK_PASS_BUILT_SIDECAR",
 "semantic_contract": {"source_docs": [{"path": "...", "sha256": "...", "section": "..."}], "node_universe": "...",
   "projection_rule": "...", "binary_edge_rule": "...", "directed": false, "weights": ["shared_patent_count", ...],
   "fractional_rule": null, "window_membership_rule": "...", "cpc_variant": "current|at_issue|null"},
 "cohort": {"cohort_id": "ALL_UTILITY", "fingerprint_csv": "...", "fingerprint_csv_sha256": "...",
   "sorted_patent_id_sha256": "...", "patent_count": 0, "recomputed_sorted_patent_id_sha256": "..."},
 "inputs": [{"path": "...", "sha256": "...", "bytes": 0}],
 "builder": {"code": [{"path": "...", "sha256": "..."}], "parameters": {}, "environment": {"python": "...", "pyarrow": "...", "numpy": "..."}},
 "outputs": [{"path": "...", "sha256": "...", "bytes": 0, "rows": 0, "canonical_content_sha256": "..."}],
 "counts": {"node_count": 0, "edge_count": 0, "isolate_count": 0, "max_degree": 0, "arc_count": null, "incidence_rows": null},
 "qa": {"no_self_loops": true, "u_lt_v": true, "degree_matches_edges": true, "strength_matches_edges": true,
   "membership_matches_incidence": true, "recount_check": "...", "rebuild_identical": true, "rebuild_content_sha256": "..."},
 "resources": {"peak_rss_bytes": 0, "wall_seconds": 0, "disk_bytes": 0, "preflight_estimate": {}},
 "network_fingerprint_sha256": "sha256 of canonical JSON {network_layer, window_id, graph_type, semantic_contract_sha256, cohort sorted_patent_id_sha256, canonical_content_sha256 of every output}"}
```

**Determinism rule:** `canonical_content_sha256` is the sha256 of the rows serialised as UTF-8 TSV, using the column order above and the sort order above, with floats in `repr()` form. It does not depend on parquet writer bytes.

**Rebuild rule:** every window is built twice (the second build may go to a temp folder that is deleted afterwards). All canonical content hashes must be equal, otherwise `REBUILD_MISMATCH` and no receipt.

## 4. `S\networks\NETWORK_MANIFEST.csv` (append-only; the harness's only entry point)

Columns:
- `network_layer`
- `window_id`
- `graph_type`
- `status`, one of:
  - `NETWORK_PASS_BUILT_SIDECAR`
  - `BLOCKED_DEFINITION_NOT_FROZEN:<x>`
  - `BLOCKED_INPUT:<x>`
  - `BLOCKED_RESOURCE:<x>`
  - `BUILD_FAILED:<code>`
- `receipt_path`
- `receipt_sha256`
- `network_fingerprint_sha256`
- `cohort_sorted_patent_id_sha256`
- `node_count`
- `edge_count`
- `isolate_count`
- `max_degree`
- `built_utc`
- `builder_id`

Rules:
- Rows are only ever appended.
- A rebuild appends a new row. The latest PASS row per (layer, window) wins, but only if the receipt sha256 still verifies.
- The manifest is written by append and fsync. Each builder agent writes its own shard file `S\networks\NETWORK_MANIFEST_<builder_id>.csv`. The harness reads the union of `NETWORK_MANIFEST*.csv`. This avoids write races.

## 5. Resources and disk

- Build out of core or chunked per year, with numpy/pyarrow. Python object adjacency is not allowed for builds.
- Measure the real peak RSS and wall time for each window (psutil).
- Before each build, estimate output bytes. **Hard stop:** do not start a build if free space on C: minus the estimate is below **12 GB**. Write `BLOCKED_RESOURCE:DISK_RESERVE_12GB` instead.
- Default per-build RSS cap is 6 GB. A layer that needs more is first optimised (chunking, int32, sparse) and measured. Only if it still fails is it marked `BLOCKED_RESOURCE:RSS:<measured>`. Caps are never raised silently.
- The supervisor's own pause threshold stays at 10 GB. Builders use 12 GB so that cell outputs keep room.
