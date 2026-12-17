# citation_directed: window-boundary decision memo (2026-12-08)

**Decision:** `BLOCKED_DEFINITION_NOT_FROZEN:citation_window_boundary`

The status covers all 25 windows. The rows are in `NETWORK_MANIFEST_inv_cit_asg.csv`. No receipt was written and no graph files were written.

The counts below are measurements only:
- Script: `networks\builders\measure_citation_rules.py` (sha256 `100df3e2…`).
- Output: `networks\citation_rule_measurement\CITATION_RULE_MEASUREMENTS.json` (sha256 `96bff1e2…`).

## 1. What the frozen sources say (verbatim)

| Source (sha256) | Text |
|---|---|
| `R\01_FINAL_MEASUREMENT_CONTRACT.md` §2 (`88efd290…`) | "Citation \| Citing grant → cited grant \| Directed and time-indexed. A later citation cannot be used as a feature known at an earlier as-of date. Patent and application citation relations remain separate." |
| `FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json` `network_layers.citation` (`24a74f56…`) | "Directed citing-grant→cited-patent; internal-window and historical-target boundaries separate; retain grant-date lag, unknown/negative lag flags, and application citations as a separate relation." |
| same, `time_and_leakage.leakage` | "Citation targets/lag variants remain explicit." |
| `R\NETWORK_CONSTRUCTION_PROTOCOL.md` ¶3 (`9c10dc32…`) | "Citation採citing→cited；internal-window與historical-targets邊界分別建構，保留沒有引用的所有303,049個2016citing節點。原始負lag與時間順序filter版本另存，方向反轉只是明示敏感度。" |
| `S\docs\NETWORK_ARTIFACT_CONTRACT_V1.md` §1 | It lists "citation internal-window boundary" as an example of an element that is not frozen. |
| `S\registry\VALIDATED_NETWORK_INPUT_MANIFEST.csv`, citation rows, `unblock_requirement` | "Confirm queue cell binds to the internal-window primary boundary (pilot precedent) with historical-target and time-order-filter graphs as separately named variants" |

## 2. What is frozen and what is not

**Frozen:**
- Arc direction is citing → cited. A reversed graph is only an explicit sensitivity.
- The relation is patent-to-patent only. Application citations are a separate relation.
- Internal-window and historical-target are two separately constructed graphs.
- Lag flags are retained.

**Not frozen:**
1. **Which boundary the queue layer `citation_directed` is.** The contracts name two graphs and pick neither as primary. The "internal-window primary" wording appears only in the 2016 pilot README and in the registry's `unblock_requirement`, which asks for exactly this confirmation.
2. **The internal-window rule for multi-year windows.**
   - The pilot's `internal_2016_primary` is defined only for 2016: both endpoints are in the 2016 universe.
   - Extending it to "both endpoints in the window's ALL_UTILITY cohort" for rolling or pooled windows is an inference, not frozen text.
   - The contract's "a later citation cannot be used as a feature known at an earlier as-of date" leaves the as-of date of a pooled window undefined. Inside rolling and pooled windows, citing-earlier → cited-later arcs exist.
3. **The time-order variant of the primary graph.** The sources mention a raw version and time-order-filtered versions "stored separately". The 2016 pilot implemented two filters, `exclude_negative_keep_unknown` and `known_nonnegative_only`. None is designated primary.
4. **The node universe of historical-targets in multi-year windows.** The pilot rule is citers ∪ every nonblank cited id. Targets' own out-arcs are not loaded.
5. **The `arc_count` definition and self-loops.** Two sources disagree:
   - The registry says "unique ordered pairs; duplicate rows counted".
   - The pilot retains self-loops, but artifact contract §2 forbids them.

   This run measured 0 self-loops in either window, so the second point has no numeric effect here.

## 3. Candidate rules (direction citing → cited in all cases)

| ID | Rule | Source |
|---|---|---|
| R1 | **Internal window**: citing ∈ window ALL_UTILITY cohort and cited ∈ the same window cohort. Nodes = the whole window cohort, isolates kept. | FROZEN_V2 "internal-window"; pilot INTERNAL_2016 |
| R2 | **Historical targets**: citing ∈ window cohort, any nonblank cited id. Nodes = window cohort ∪ cited ids. | FROZEN_V2 "historical-target"; pilot HISTORICAL_TARGETS |

Each rule has three time variants:
- `raw`;
- `exclude_negative_keep_unknown`, which drops rows whose cited grant date is later than the citing grant date;
- `known_nonnegative_only`, which also drops targets not in the grant index (unknown lag).

## 4. Measured counts

Input g_us_patent_citation: 152,631,929 rows scanned. The sha256 `2f47e929…` was re-hashed and matches. Cohorts were recomputed and match the fingerprints.

Arcs are unique ordered pairs. Duplicate rows are counted separately in the "dup rows" column.

| Window | Rule / variant | Rows | Unique arcs | Dup rows | Nodes | Isolates |
|---|---|---|---|---|---|---|
| year_2016 | R1 raw | 10,580 | 10,580 | 0 | 303,049 | 289,367 |
| year_2016 | R1 excl-neg | 10,579 | 10,579 | 0 | 303,049 | 289,369 |
| year_2016 | R1 known≥0 | 10,579 | 10,579 | 0 | 303,049 | 289,369 |
| year_2016 | R2 raw | 5,624,578 | 5,624,467 | 111 | 2,139,876 | 36,337 |
| year_2016 | R2 excl-neg | 5,624,546 | 5,624,435 | 111 | 2,139,849 | 36,337 |
| year_2016 | R2 known≥0 | 5,300,602 | 5,300,491 | 111 | 1,952,154 | 37,516 |
| pooled | R1 raw | 9,125,995 | 9,121,968 | 4,027 | 3,247,494 | 1,107,724 |
| pooled | R1 excl-neg | 9,125,926 | 9,121,899 | 4,027 | 3,247,494 | 1,107,748 |
| pooled | R1 known≥0 | 9,125,926 | 9,121,899 | 4,027 | 3,247,494 | 1,107,748 |
| pooled | R2 raw | 62,952,851 | 62,848,440 | 104,411 | 7,664,707 | 376,695 |
| pooled | R2 excl-neg | 62,952,696 | 62,848,285 | 104,411 | 7,664,644 | 376,704 |
| pooled | R2 known≥0 | 59,932,535 | 59,833,684 | 98,851 | 6,941,394 | 387,568 |

Other measured counts:

| Count | year_2016 | pooled |
|---|---|---|
| Rows with a target not in the grant index | 323,944 | 3,020,161 |
| Rows with negative lag | 32 | 155 |
| Rows with negative lag inside R1 | 1 | 69 |
| Self-loops | 0 | 0 |

**Validation:** the year_2016 counts reproduce the frozen 2016 pilot exactly (`R\citation\RECEIPT.json`):
- internal: 10,580 edges, 289,367 zero-degree nodes;
- historical: 5,624,467 edges, 2,139,876 nodes, 111 duplicates.

## 5. Resources (measurement only)

| Item | Value |
|---|---|
| Wall time | 682 s (scan 85 s) |
| Peak RSS | **9.54 GB** |
| Disk written | 7.5 KB |

The 9.54 GB peak exceeds the 6 GB per-build cap. The cause is the in-memory pooled R2 measurement of 63M rows with np.unique. A real build needs a blockwise or partitioned design: for example, sort-dedup per citing-year partition and merge.

## 6. What unblocks it

A contract amendment is needed. It must state:
- (a) which rule `citation_directed` binds to: R1 or R2;
- (b) the time variant: raw, excl-neg or known≥0;
- (c) for R1 in multi-year windows, whether both endpoints in the window cohort is the rule;
- (d) the `arc_count` definition (raw-row multiplicity of the ordered pair) and the self-loop policy.

The other rules then become separately named variant layers.
