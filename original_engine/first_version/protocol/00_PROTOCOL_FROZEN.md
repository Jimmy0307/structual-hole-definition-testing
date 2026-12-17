# Structural Hole Measurement Benchmark — Frozen Protocol

**Protocol ID:** SHMB-20261202-v1  
**Status:** frozen for the first reproducible run  
**Created:** 2026-12-02 (Asia/Taipei)  
**Scope:** independent sidecar; existing `STRUCTURAL_HOLE_*` outputs are read-only inputs/reference only.

## 1. Research question

The benchmark does not ask which structural-hole formula wins by popularity or by p-value. It asks:

> When the same patent ecosystem is represented as citation, inventor, assignee, and CPC networks, what distinct network condition does each structural-hole measure actually encode, and which measures are applicable to which layer?

The output therefore reports a measurement map, not a single winner. A patent-network result is not called a structural hole merely because an O/E ratio is low, because a coefficient is significant, or because a measure is numerically large.

## 2. Frozen population and time

- Primary population: all United States **utility grants** with grant date from `2016-01-01` through `2025-12-31`.
- 2016–2025 are ten complete grant years in this snapshot.
- 2026 is an incomplete/current-year diagnostic and must be reported separately; it is never pooled into the primary estimate.
- Exclude design, plant, reissue, statutory invention registration, defensive publication, and withdrawn grants from the primary universe.
- Retain a full-category sensitivity universe as a separate partition; do not silently mix it with the utility universe.
- MLP/model prediction is excluded from this benchmark.

## 3. Patent network layers

Each layer is computed independently before any optional projection:

1. Patent → patent directed citation network; retain citation direction and grant-date lag.
2. Patent × inventor incidence and inventor one-mode projection.
3. Patent × disambiguated assignee incidence and assignee one-mode projection.
4. Patent × CPC group incidence and CPC one-mode co-classification projection.
5. Joint-assignee and joint-inventor networks are reported separately from CPC co-classification; these are not interchangeable substitutes.

For every projected network, the sidecar records whether edges are binary or weighted, the projection denominator, the minimum co-occurrence rule, and the entity-resolution version.

## 4. AI × Decision partition

The primary partition is deterministic and auditable:

- `AI_STRICT_CPC`: CPC prefixes selected in the registry and frozen before outcome inspection.
- `AI_DECISION_TITLE_ABSTRACT`: title/abstract lexicon intersection, with the exact normalized lexicon stored with the run.
- `ALL_UTILITY`: the primary denominator.
- `ALL_CATEGORIES`: sensitivity only.

AI × Decision is a subgroup, not a replacement for the all-utility population. A patent can be in multiple CPC groups and can have multiple inventors/assignees; overlapping membership is retained.

The first executable tier freezes `G06N`, `G06V`, `G06F18`, and `G10L` as AI CPC prefixes and uses the recorded title/abstract decision lexicon (`decision`, `decision-making`, `decision support`, `planning`, `optimization/optimisation`, `risk assessment`, `governance`). This tier is a reproducible partition; alternative taxonomies remain sensitivity partitions.

## 5. Measurement families

The registry in `01_METHOD_REGISTRY.json` is the authoritative method inventory. The first run must preserve all rows, including `not_applicable`, `formula_pending`, and `checkpoint_only` rows.

### 5.1 Association and closure diagnostics

- Two-mode O/E: observed co-occurrence divided by the stated null expectation; this is an association diagnostic, not Burt constraint.
- One-mode open triads and closure: open alter pairs and closed alter pairs, with the eligible pair denominator stated.
- Native two-mode four-path/six-cycle closure is kept distinct from triangles in a one-mode projection.

### 5.2 Burt family

- Effective size, efficiency, and constraint are computed on eligible one-mode networks.
- The unweighted undirected constraint implementation uses the standard proportional-tie formula; directed/weighted variants are separate rows, not silent substitutions.
- Constraint is always decomposed by degree, tie concentration, triadic closure, and the Johnson–Sasson seven-term diagnostic where the formula and layer permit it.

### 5.3 Pair-level opportunity and exclusivity

- `P`: number of alter pairs tied to ego but not to one another.
- `Q`: mean of `1 / c_ij`, where `c_ij` is the whole-network common-neighbor count for the brokered pair.
- `PQ`: sum of `1 / c_ij` over brokered pairs.
- Indicator exclusivity and shortest-bypass variants are separate measures; they do not overwrite base P/Q/PQ.

### 5.4 Brokerage and complementary methods

- Gould–Fernandez directed brokerage requires a directed network and a predeclared mutually exclusive group/role assignment.
- Burchard–Cornwell is a native two-mode family. It remains formula-pending until the original formula is verified; a projected one-mode Burt score is not presented as its substitute.
- Overlapping-groups extensions require a node × category membership matrix and are reported separately from partition-based group methods.
- Betweenness, articulation, and alternative/bypass paths are complementary path-structure diagnostics, not synonyms for a structural-hole score.

## 6. Denominators, nulls, and controls

Every estimate stores:

- population and layer identifier;
- node/edge counts and binary/weighted status;
- denominator (`N_patents`, `N_entities`, eligible alter pairs, or explicit two-mode path count);
- null model (none, fixed-margin two-mode shuffle, degree-preserving one-mode rewiring, or citation-time-preserving permutation);
- zero/undefined rule;
- entity-resolution and source version;
- citation lag treatment.

The benchmark reports raw values first. Regression or hypothesis checks, if later authorized, must control for degree/strength, age or citation lag, time window, project size (patent team size/CPC breadth), and selection into AI × Decision. Selection adjustment is reported as an adjustment, never used to choose which definition survives.

## 7. Time windows

Required partitions are yearly 2016–2025, the pooled ten-year window, and rolling three-year windows where data and resources permit. A window is marked `checkpoint_only` when its layer is not fully materialized. No partial execution is labelled full coverage.

## 8. Resource and freeze rule

If memory/time is insufficient, the process writes a receipt, input hash, completed partition, and next checkpoint. It does not sample silently and does not overwrite earlier frozen results. The benchmark sidecar may add files only under this dated directory and its paired data directory.

