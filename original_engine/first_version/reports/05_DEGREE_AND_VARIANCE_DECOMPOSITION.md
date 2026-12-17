# 2016 assignee degree and constraint decomposition

**Population:** 2016 observed-assignee binary projection; retrospective entity resolution; release identity unverified.  
**Source:** `assignee_2016/NODE_LEVEL_METRIC_COMPARISON.parquet`.  
**Definition:** Johnson–Sasson seven terms with `O_j=1`, matching `constraint = Σ_r T_r` to maximum absolute error `3.33×10⁻¹⁶` on the 6,153 nonisolates.

## What the 95.25% and 34.91% values mean

For each eligible-node population, the report computes population covariance (`ddof=0`) and `Var(C)`. The per-term attribution is:

`share_r = Cov(T_r, C) / Var(C)`.

Because `C=Σ_r T_r`, these signed shares sum to 1 (up to rounding). Each covariance includes the term's own variance and its covariance with every other term:

`Cov(T_r,C)=Var(T_r)+Σ_{s≠r}Cov(T_r,T_s)`.

The separate interaction contribution to the variance identity is `2Σ_{r<s}Cov(T_r,T_s)`. A negative term contribution is retained. These calculations are descriptive algebraic attribution, not causal effects and not a claim that degree “causes” a stated percentage of structural holes.

| Population | n | Var(C) | T1 inverse-degree `Cov(T1,C)/Var(C)` | T4 | T5 | T6 | T7 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Nonisolates (degree ≥1) | 6,153 | 0.0819676940 | 95.2473% | 3.7474% | 1.6987% | −0.1813% | −0.5121% |
| Degree ≥2 | 2,333 | 0.1018273484 | 34.9123% | 52.0758% | 12.4006% | −0.1417% | 0.7529% |

T2 and T3 are zero here because the selected graph is binary undirected and `O_j=1`. The first population includes degree-one nodes; the second removes them, changing both the population and the variance denominator. Degree-one nodes have `C=1` and `T1=1`, which materially changes the nonisolate attribution.

## Variance shares and interactions are not the same table

The additive covariance-attribution shares above differ from diagonal `Var(T_r)/Var(C)` shares. The full 7×7 matrices are saved separately for nonisolates and degree≥2. In the nonisolate sample, the diagonal T1 variance is 128.17% of `Var(C)` and all off-diagonal interactions together contribute −53.43%; in the degree≥2 sample, diagonal T1 variance is 22.88% and interactions together contribute +41.54%. The diagonal variance ratios alone do not sum to 100%. This is why the reported 95.25% is not described as a pure variance share.

Artifacts added in this continuation:

- `assignee_2016/JS_FULL_COVARIANCE_NONISOLATES_20261204.csv`
- `assignee_2016/JS_FULL_COVARIANCE_DEGREE_GE2_20261204.csv`

Both matrices use the same node-level term vectors and `ddof=0`; their covariance reconstruction is checked against the direct variance of constraint. The earlier `CONSTRAINT_VARIANCE_DECOMPOSITION.csv` is preserved unchanged.

## Other degree comparisons in the same 2016 network

Among 6,153 nonisolates, Pearson(degree, effective size)=0.97495 and Spearman=0.73913; Pearson(degree, constraint)=−0.52185 and Spearman=−0.74715. Binary effective size is degree-linked by construction, but conditional comparisons and alternative score families still matter. At each fixed degree `k>0`, `ES=1+2P/k`, so P and ES have identical rankings when evaluated on the same fixed-degree nodes. Their global rank relationship need not be exactly one because degree varies.

## Reproducibility pointers

- Existing term vectors and main 2016 receipt: `assignee_2016/EXECUTION_RECEIPT.json`.
- Existing covariance attribution: `assignee_2016/CONSTRAINT_VARIANCE_DECOMPOSITION.csv`.
- Full covariance matrices: files listed above.
- Formula source and page audit: `FORMULA_SOURCE_AUDIT_20261204.md`; Johnson–Sasson DOI `10.1287/stsc.2024.0297`.
