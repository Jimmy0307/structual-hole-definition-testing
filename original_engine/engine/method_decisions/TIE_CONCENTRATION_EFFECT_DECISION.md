# tie_concentration_effect: method decision (P3, 2026-12-08)

**Outcome: AMBIGUITY REMAINS.**
- The 24 assignee_projection queue cells (`F02|tie_concentration_effect|assignee_projection|<window>`) stay **BLOCKED_REQUIRING_METHOD_DECISION**.
- Two registry-compatible definitions are specified as separate variant ids. Each has a READY plugin, tests and an oracle that passes on real data.
- Neither variant is bound to the queue row, because the registry does not say which one the row means.
- No count/fractional choice was made here. That choice belongs to the researcher.

## 1. Trace

| Item | Value |
|---|---|
| Registry row | `closure_20261207_data_preflight/ALGORITHM_REGISTRY_88_DATA_PREFLIGHT_20261207.csv` (sha256 `0581ec54…eb83`), F02 / `tie_concentration_effect` |
| Gate | IMPLEMENTED_VALIDATED / VERIFIED / PASS_METHOD_SPECIFIC (the gate passes; the block is about semantics, not the gate) |
| formula_source_ids | `EverettBorgatti20_unreviewed_measurement` (formula audit status VERIFIED; preflight PASS) |
| Source | Everett & Borgatti (2020), *Unpacking Burt's constraint measure*, Social Networks 62:50–57, DOI 10.1016/j.socnet.2020.02.001. Local PDF sha256 `bcd4e0d7…99c0` (matches registry source_sha256) |
| Formula locator (registry) | "Sections 2-4; Equations (1)-(2), (4)-(5), directed/valued discussion" |
| Source text used | **p. 51 (PDF p. 2), Sec. 2:** `p_ij = (a_ij + a_ji) / Σ_j (a_ij + a_ji)` for "a valued adjacency matrix A in which higher values represent a greater investment in energy". **Eq. (2), first term `Σ_j p_ij²`:** quoting Burt (1998, fn 14), "C-size … is a Herfindal index measuring the extent to which manager i's relations are concentrated in a single contact". **p. 51, Sec. 3:** the binary case gives `p_ij = 1/N`, so the term reduces to 1/N. |
| native_output_contract | "Herfindahl sum_j p_ij^2 for weighted ties." |
| native_input_contract | "Loopless undirected nonnegative valued adjacency; inverse-degree is the binary O=1 special case." |
| Native function | `closure_20261204/native_eb20_constraint_decomposition.py::tie_concentration_effect` (sha256 `edf9cb6b…3c90`, matches registry). Isolates return NaN. |
| Method test | `closure_20261204/test_eb20_constraint_decomposition.py::test_weighted_tie_concentration_matches_herfindahl_reference` (sha256 `2761fef1…`). This uses a generic valued matrix [[0,1,3],[1,0,2],[3,2,0]]; it says nothing about the assignee weight semantics. |
| applicability_scope | "binary and count-weighted O=1 seven-term covariance; EB2020 binary normalization …". This is **family-level text**: it is identical, character for character, on `inverse_degree_effect`, and status_scope_note says "code paths are family candidates, not proof of a separate function for every registry label". |
| run_evidence_paths | Include `weighted_js/WEIGHTED_JS_RECEIPT.json`, a 2016 **count**-weighted JS26 run (`weighted_js.py`, sha256 `7ea0d213…`). That run reports `t1 = 1/k` and `t2 = k·Var(p)` and never a Herfindahl column. It is the family's historical evidence, not a definition of this row. |
| Weighted siblings in the same registry | `constraint_count` declares the count contract; `constraint_fractional` declares the fractional `1/(team_size-1)` contract. tie_concentration_effect declares neither. |
| CALLABLE_REGISTRY_20261208 | BLOCKED: `PARAMETER_NOT_FROZEN:tie_weight_semantics`. |

**Reading.**
- The source fixes the formula (Herfindahl of `p_ij` built from a valued A) but leaves open what a tie value is for patent co-assignment.
- The registry row inherits this: its contract is "for weighted ties", with no weight declared.
- The only weight hint (count) is family-level text plus a run receipt that never computed this quantity.
- So the registry does **not** select a weight semantics, and the queue row cannot be bound.
- A binary run is excluded. On the binary core, H = 1/k, which is exactly the separately registered `inverse_degree_effect` (EB20 p. 51). It would silently replace the weights with unit weights.

Considered and not adopted: Johnson & Sasson (2026, Table 2, p. 6) call `k·Var(p_ij)` "tie heterogeneity", and note that `1/k + k·Var(p) =` Herfindahl when O = 1. The registry contract is the Herfindahl itself, so that alternative is not a third variant. It is used only as an oracle identity.

## 2. Variants

Both variants use the same formula: `H_i = Σ_{j∈N(i)} (w_ij / s_i)²`, with `s_i = Σ_x w_ix`.
- Isolates (k = 0): `None`, with reason `ISOLATE_UNDEFINED` (native NaN; EB20 overall constraint is undefined for an empty ego).
- k = 1: H = 1.
- Equal weights: H = 1/k.

| | `tie_concentration_effect__count` | `tie_concentration_effect__fractional` |
|---|---|---|
| Parameter `tie_weight` | `shared_patent_count_integer_unrescaled` | `sum_over_shared_patents_1_over_team_size_minus_1_unrescaled` |
| w_ij | number of patents jointly assigned to i and j | Σ over shared patents of 1/(s_p − 1), where s_p = distinct assignees on p |
| Weight file | window `PROJECTION_EDGES.parquet`, column `shared_patent_count` (frozen; the same file as the binary core) | derived from window `INCIDENCE.parquet` via `constraint_fractional.attach_domain_inputs`; bit-identical to `materializations/assignee_fractional/<window>/FRACTIONAL_EDGES.parquet` (hash-bound derivation, see the Task 2 receipts) |
| Rule source | registry `constraint_count` native_input_contract | registry `constraint_fractional` native_input_contract; `weighted_projection.py` (sha256 `ef8f2519…`) rule `fractional[a,b] += 1/(len(N)-1)` |
| Source text | EB20 p. 51, Eq. (2) term 1; p_ij from valued A | same |
| Native function | `native_eb20_constraint_decomposition.tie_concentration_effect` | same |
| Plugin | `methods/tie_concentration_effect__count.py` | `methods/tie_concentration_effect__fractional.py` |
| Shared helper | `methods/_tie_concentration_common.py` | same |
| Tests | `tests/test_method_tie_concentration_effect__count.py` (7 pass) | `tests/test_method_tie_concentration_effect__fractional.py` (7 pass) |
| Plugin status | READY_VARIANT_NOT_BOUND_TO_QUEUE_ROW | READY_VARIANT_NOT_BOUND_TO_QUEUE_ROW |

What makes each variant READY:
- Within a variant the formula is unambiguous.
- The tests cover hand toys (Herfindahl 0.375 and 3.5/9, star/K4 = 1/3, path, isolate).
- The oracle passes on 60 seeded random weighted graphs, and dense native agreement holds on 60 more.
- Both variants are deterministic, reject a parameter mismatch, and detect corrupted rows.

The oracle runs three independent checks:
1. A weight recount from raw incidence.
2. Native `tie_concentration_effect` on the exact ego-star reduction. H depends only on ego's own row of P, so this reduction is exact.
3. The identity `1/k + k·Var_pop(p)`.

## 3. Queue binding

`QUEUE_BINDING = None` in both plugins.
- The queue has one row per window for `tie_concentration_effect`, and no variant column.
- Binding requires the registry to name the weight semantics, and it does not.
- The variant ids are not queue or registry method ids, so the harness will not run them.

## 4. Empirical difference (evidence only; `methods_decisions/evidence/`)

Both plugin oracles PASS on both windows (count and fractional; max error ≤ 1e-12).

Count vs fractional, over all non-isolates:

| Window | Non-isolates | Spearman ρ | Kendall τ_b | Share of nodes that differ (>1e-12) | Max abs diff | Mean abs diff |
|---|---|---|---|---|---|---|
| year_2017 | 6,633 | 0.99901 | 0.98987 | 10.93% (725) | 0.31829 | 0.00443 |
| pooled_2016_2025 | 34,762 | 0.99848 | 0.98662 | 13.11% (4,559) | 0.34935 | 0.00545 |

Count vs fractional, restricted to degree ≥ 2 (degree-1 egos are always H = 1 under both weightings):

| Window | Spearman ρ | Share of nodes that differ |
|---|---|---|
| year_2017 | 0.98498 | 29.07% |
| pooled_2016_2025 | 0.98172 | 31.96% |

Difference from the binary 1/k (`inverse_degree_effect`):
- **year_2017:** count differs on 13.27% of non-isolates, fractional on 16.18%.
- **pooled_2016_2025:** count differs on 18.17%, fractional on 19.88%.

The two definitions are therefore **not interchangeable at node level**:
- About 30% of multi-alter egos change value.
- Individual values move by up to 0.35 on a [0, 1] scale.

Even so, rank order is almost preserved (ρ ≈ 0.98–0.999).

Files:
- `TIE_CONCENTRATION_EVIDENCE_{year_2017,pooled_2016_2025}.json`
- `TIE_CONCENTRATION_NODE_VALUES_*.parquet`
- script `methods_decisions/scripts/tie_concentration_evidence.py`

## 5. Researcher question (exact)

> For the registry row `F02|tie_concentration_effect` on `assignee_projection`, which tie weight defines `p_ij` in the Herfindahl `Σ_j p_ij²`:
> - (a) `shared_patent_count`, which would bind the queue row to `tie_concentration_effect__count`;
> - (b) `Σ_p 1/(s_p − 1)`, which would bind it to `tie_concentration_effect__fractional`; or
> - (c) both, as two registered methods? Option (c) needs a registry addendum that adds the method ids and queue rows.
>
> Until the researcher answers, the 24 cells stay BLOCKED.

The answer should be written as a registry addendum, not as an edit to the 88-row registry.
