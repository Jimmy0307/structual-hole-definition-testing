# CPC node-unit audit — 2026-12-04

## Finding

The 163,939-node network stored under `cpc/group/` uses normalized CPC subgroup-form symbols as its entities. A direct label example is `A01B49/06`. It is not a graph of companies, inventors, or 163,939 CPC subclasses. The separate `cpc/subclass/` sensitivity graph has 665 nodes. Future reports should call the former the **CPC subgroup-code co-classification projection** and reserve “subclass” for the 665-node network.

This is a classification co-occurrence graph: a projected edge means two CPC symbols appear together in at least one 2016 grant. It is useful for comparing how measures behave on the observed taxonomy co-occurrence topology. It is not evidence that a classification code brokers knowledge or behaves strategically.

## Reconciled 2016 scope

- Source table: `C:/NTUST_PAPER/data/structural_hole_measurement_benchmark_20261202/pilot_2016/cpc_group_incidence_2016.tsv.gz`.
- Source SHA256: `8BF49A5C3A075D22873F4961E7E0A6C1333E42E53E6FE6FA7542E02E09D92F5E`.
- 303,049 non-withdrawn utility grants; 2,578,742 incidence rows; 163,939 distinct symbol nodes; no duplicate incidence rows in the current build receipt.
- Binary projection: 8,339,697 undirected edges; 244 isolates; 368 connected components; largest component 163,382 nodes.
- CPC symbol labels and edge construction are saved under `cpc/group/`; the code states incidence as `patent_id × entity_id` and projection as `BᵀB` with the diagonal removed.
- The 665-node sensitivity table is CPC subclass-level and must not be relabelled as the same 163,939 symbol graph.

## Available measure comparison

The 2016 subgroup-code projection has saved binary degree, Burt constraint, effective size, efficiency, local open/closed alter-pair counts, and all-node P/Q/PQ. New comparison tables cover 21 pairwise metric relationships, 63 deterministic exact-k overlap rows (1%, 5%, 10%), and 1,096 degree strata with the P–effective-size identity.

Receipt: `cpc_pair_quality/CPC_GROUP_COMPARISON_RECEIPT_20261204.json`. The seven-term JS, CPC weighted/fractional variants, native incidence measures, and ten-year CPC panels remain uncomputed. Their absence is not interpreted as zero.
