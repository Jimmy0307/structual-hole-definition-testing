# V4 Selection and Missingness Assessment

Frozen Queue SHA-256: `fc59fa72082433f51a431561b6154e98c13a9ad9b3704a2f32bce61529898e74`. The audited effective status account has 13,809 cells.

## Cell selection denominator

The descriptive inclusion denominator is Accepted + effective Blocked = 10,413; Accepted=2,632, effective Blocked=7,781, inclusion rate=0.2528.
Reuse (275), raw N/A (1,975), domain N/A (850), extension coverage (271), and equivalence sidecars (25) are reported separately, not treated as new Accepted outcomes.

Inclusion rates and accepted-share enrichment are tabulated by method, method family/category, network layer, weight contract, and time window in `V4_SELECTION_BIAS.csv`. These are queue-cell composition measures, not estimates of node-score bias. The 7,781 blocked cells have no accepted node outcomes; outcome-level bias direction and missing-at-random status are not identifiable from this dataset.

No inverse-probability correction was applied: the blocking process is heterogeneous and no validated cell-level inclusion-probability model exists. Blocker reason families describe pipeline gates; they are not empirical evidence that the corresponding structural-hole values are high, low, or systematically biased.

## Effective blocked reason-family counts (pipeline context only)

| Reason family | Cells |
|---|---:|
| NETWORK_B1 | 2,350 |
| METHOD | 2,122 |
| NETWORK_B2 | 849 |
| RESOURCE | 722 |
| DOMAIN | 700 |
| METHOD_SOURCE_DEFERRED | 598 |
| NETWORK_B5 | 224 |
| METHOD_SOURCE | 150 |
| RUNTIME | 28 |
| NETWORK_B3 | 24 |
| QUEUE_BINDING | 9 |
| NETWORK | 5 |

Verdict: cell selection distribution is `VERIFIED`; outcome-level selection bias is `INCONCLUSIVE`.
