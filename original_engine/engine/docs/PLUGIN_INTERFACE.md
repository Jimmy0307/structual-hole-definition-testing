# Offline supervisor: method plugin interface (frozen 2026-12-08)

Sidecar root `S` = `C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203\implementation_inventory_20261204\offline_engineering_20261207\offline_supervisor_20261208`

This sidecar is **additive**. Nothing under P0 (`p0_execution_unlock_20261207`), P1 (`p1_multi_method_expansion_20261207`) or any earlier folder may be written, renamed or deleted. Earlier code may be **imported** from its original path, which is hash-recorded; it is never copied and modified in place.

## 1. Scope of this round

- **Lane:** queue rows with `current_blocking_gates == "RESOURCE;EXECUTOR"` and `status_after_p1 == "BLOCKED"`, on `network_layer == "assignee_projection"` (the frozen assignee binary core graphs, network gate already PASS), using the latest queue `p1_multi_method_expansion_20261207/evidence/UPDATED_RUN_QUEUE_P1_POST_RSH_V3C_12997.csv`.
- **Eligible methods:** a method may run only if its row in `closure_20261207_data_preflight/ALGORITHM_REGISTRY_88_DATA_PREFLIGHT_20261207.csv` has `inventory_status == IMPLEMENTED_VALIDATED`, `formula_status == VERIFIED` **and** `closure_validation_status == PASS_METHOD_SPECIFIC`. That is the same gate P0's `execute_cell.py` enforces. 18 methods qualify (432 cells = 18 methods × 24 windows):
  - constraint_count, constraint_fractional, redundancy, normalized_constraint_binary, constraint_minimum_binary, constraint_maximum_conjecture_binary, three_term_decomposition, dyadic_component, triadic_quadratic_components, inverse_degree_effect, tie_concentration_effect;
  - articulation, bridges;
  - association_strength, O_over_E_independence, cosine, Jaccard, inclusion_index.
- **Not run in this round:** every other method, including those with `BASELINE_STATUS_CARRIED_OR_EXCEPTION` or restricted statuses. They are recorded as `BLOCKED_REQUIRING_METHOD_DECISION`.

## 2. Plugin module: `S\methods\<method_id>.py`

Each plugin must define:

```python
METHOD_ID: str                      # exactly the queue/registry method_id
PLUGIN_VERSION: str                 # e.g. "1.0.0"
DOMAIN: dict                        # {"network_layer": "assignee_projection", "graph_type": "one_mode_undirected_binary",
                                    #  "directed": False, "weighted": False, "requires": [...extra inputs, or []]}
PARAMETERS: dict                    # frozen parameters (JSON-serialisable); {} if none
SOURCE: dict                        # {"registry_row_method_id": ..., "formula_source_ids": ..., "native_code_paths": [...],
                                    #  "native_code_sha256": {path: sha}, "notes": "..."}
OUTPUT_COLUMNS: list[str]           # columns of the per-unit output table (first column "node_id" or "unit_id")

def domain_check(graph: dict) -> list[str]:
    """Return [] if the graph satisfies DOMAIN, else a list of failure codes. Never coerce."""

def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    """Pure, deterministic. Return one row per unit (same order as ego_indices for node-level methods).
    Undefined values are None with a reason column, never coerced to 0."""

def graph_level(graph: dict, parameters: dict) -> list[dict] | None:
    """Optional: for graph-level methods (e.g. bridges list). Return rows or None for node-level methods."""

def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    """Independent numerical check that does NOT call compute_chunk: a different implementation
    (e.g. NetworkX, a direct formula from the source) on all units or a deterministic sample of
    >= 2000 units (all units if fewer). Return {"status": "PASS"|"FAIL", "checked_units": int,
    "max_abs_error": float, "tolerance": float, "method": "...", "details": {...}}."""

def estimate_work(graph: dict) -> dict:
    """Return {"work_units": int, "est_seconds": float, "est_peak_rss_bytes": int} for resource preflight."""
```

`graph` is the dict returned by P0 `production_graph.load_assignee_binary_graph`, imported from P0's `src` folder:
- `node_ids` (tuple);
- `adjacency` (tuple of sorted neighbour-index tuples);
- `degree`;
- `edge_pairs`;
- `node_count`, `edge_count`, `isolate_count`, `max_degree`;
- `core_constraint`.

Methods that need inputs **not** in this graph, such as co-occurrence counts or patent incidence, must declare them in `DOMAIN["requires"]`. If no hash-bound frozen input exists for them, the plugin's `domain_check` must fail with `DOMAIN_INPUT_NOT_AVAILABLE:<what>`. The harness then marks the cells BLOCKED. A plugin must **never** silently substitute binary edges for counts.

## 3. Required tests per plugin: `S\tests\test_method_<method_id>.py`

- Hand-computed toy graphs (star, triangle, path, disconnected component with an isolate, K4) with expected values written in the test.
- The oracle must agree with `compute_chunk` on ≥ 50 random small graphs (seeded).
- Isolates and degree-1 nodes must follow the source's convention; undefined values must be `None`.
- Determinism: two runs give identical serialized output.

## 4. Acceptance (enforced by the harness, not by the plugin)

1. **Pilot:** the 2016 cell of each method is run twice. Both output SHA-256 values must be identical, and the oracle must PASS on both.
2. Only then are that method's other windows enqueued.
3. Every accepted cell must have: the input and code hashes verified, the queue binding, the source/cohort/network binding (copied from the P1 v3c pattern), a resource preflight PASS, an oracle PASS, and an output SHA.
4. Accepted results go under `S\accepted\<method_id>\<window_id>\`. The queue is updated **additively** as a new file under `S\evidence\`.
