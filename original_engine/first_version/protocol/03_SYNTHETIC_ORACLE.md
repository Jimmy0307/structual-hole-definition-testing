# Synthetic oracle specification

The oracle is designed to prevent the benchmark from silently treating all structural-hole measures as the same construct.

## Graphs

1. **Open ego:** ego `e` connects two alter cliques; no cross-clique alter ties. It must have positive P, positive PQ, low closure, and effective size above one.
2. **Closed ego:** ego and all alters form a clique. It must have P=0, PQ=0, closure=1, and no articulation status.
3. **Shadow broker:** start from the open ego, then add an outside node connected to both members of selected alter pairs. P stays fixed, but Q/PQ must not increase; this catches a constraint-only interpretation that can reverse under competing brokers.
4. **Directed role graph:** a small directed two-path network with a declared mutually exclusive role partition. It is used only to test the Gould–Fernandez implementation contract; it is not a claim that patent nodes have these roles.
5. **Bipartite four-path:** a minimal patent×entity graph where native two-mode path counts differ from projected triangle closure. It is a guard against substituting one-mode triangles for two-mode closure.

## Required checks

- Burt constraint is finite for every non-isolated ego.
- Effective size and efficiency obey the stated degree denominator.
- P = number of open alter pairs; PQ = P × Q whenever P > 0.
- Adding a non-ego competitor cannot increase P or PQ.
- Johnson–Sasson seven terms sum to Burt constraint within `1e-12` on the oracle graphs.
- Undefined scores are represented as `null` with a reason, never as zero.
- Every oracle result records the graph ID and method ID.

