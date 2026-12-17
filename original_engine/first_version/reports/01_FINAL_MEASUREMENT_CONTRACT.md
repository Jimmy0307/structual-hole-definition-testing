# Structural Hole Measurement Contract V1.0

**Version:** SHMB-20261204-v1.0  
**Protocol state:** Frozen for the benchmark's named primary estimands and variants. This freezes definitions and reporting rules; it does **not** mean every requested layer has been computed or that the benchmark is complete.  
**Overall research state:** `BENCHMARK_PARTIAL_WITH_BLOCKERS`.

## 1. What this benchmark can decide

The benchmark asks whether different measures, calculated on the same declared patent-derived network, rank the same nodes and capture the same network feature. It does not decide that a metric is universally best, and a patent network by itself cannot establish that an actor used a brokerage opportunity, gained control, transferred knowledge, or improved innovation.

Every result must identify: (1) the node unit, (2) the two-mode incidence relation, if any, (3) the projection rule, (4) direction and weights, (5) time window and retrospective status, (6) score denominator and eligible-node set, and (7) input, program, output, and receipt hashes. Undefined values remain missing with a reason; they are never silently changed to zero for ranking.

## 2. Network layers and construction rules

| Layer | Node / edge meaning | Primary scope and interpretation |
|---|---|---|
| Assignee projection | Observed assignee entities; tie when two assignees occur on the same granted patent | A co-assignment/ownership proxy. It is not a complete collaboration or control network. Entity resolution is retrospective. |
| Inventor projection | Disambiguated inventors; tie when listed on the same patent | Blocked until a consistent official inventor product and release are available. |
| CPC incidence and projection | Patent × normalized CPC symbol; projected tie when two symbols occur on one patent | A classification co-occurrence topology. CPC symbols are not actors. The 163,939-node 2016 artifact contains subgroup-form symbols such as `A01B49/06`; the separate 665-node sensitivity graph is CPC subclass-level. |
| Citation | Citing grant → cited grant | Directed and time-indexed. A later citation cannot be used as a feature known at an earlier as-of date. Patent and application citation relations remain separate. |
| Native two-mode | Entity × patent incidence, without projection | Kept distinct from each one-mode projection. Hyperedge size and the exact path denominator are reported. |

For a patent with `s` distinct entities, binary projection sets each pair's edge to 1 if they co-occur at least once; count projection adds 1 for that patent to each pair; fractional projection adds `1/(s-1)` per pair. These are different tie constructions. The assignee fractional output follows this stated rule. A projection creates cliques and changes local redundancy; native two-mode scores are not substituted with projected scores.

For a simple undirected graph, `A_ij=1` when an edge exists and `k_i` is the number of distinct neighbors. In valued projections, `w_ij` is the declared nonnegative weight, strength is `s_i=Σ_j w_ij`, and normalized activity is `p_ij=w_ij/s_i` when `s_i>0`. Weighted P/Q/PQ is not inferred from the binary definition in this benchmark.

## 3. Primary method definitions

### 3.1 Burt constraint

For ego `i`, let `N(i)` be its alters, `p_ij` the share of ego `i`'s total activity directed to alter `j`, and `O_j` an exogenous organization/concentration factor for contact `j`:

`C_i = Σ_{j∈N(i)} O_j [p_ij + Σ_{q∈N(i), q≠j} p_iq p_qj]^2`.

The benchmark's ordinary application uses `O_j=1`. Smaller constraint is conventionally read as less constraint / more opportunity under this score; it is not a direct observation of brokerage. The direct term and the two-step substitute term use the declared whole-network activity normalization. For binary undirected ties, every observed edge has weight 1. For weighted results, `p` is normalized by the relevant node's whole-network strength. The `O_j` value is not the same thing as patent-class concentration or openness.

The 2016 assignee binary, count-weighted, and fractional variants are distinct. The existing weighted effective-size implementation uses `m_jq=w_jq/max_x(w_jx)` and `ES_i=Σ_j[1-Σ_q p_iq m_jq]`; this operational variant is recorded separately from binary effective size. The source algorithm and NetworkX parity receipt are cited in Section 8.

### 3.2 Effective size and efficiency

For a binary undirected projection, let `t_i` be the number of edges among ego `i`'s alters and let `P_i = choose(k_i,2)-t_i` be the number of open alter pairs. The implemented binary effective size is:

`ES_i = k_i - 2t_i/k_i = 1 + 2P_i/k_i`, for `k_i>0`.

Efficiency is the derived ratio `E_i=ES_i/k_i`; it is not a separate independent count of holes. At fixed degree, `ES` and `P` have exactly the same ordering and are linked by the displayed identity. Their full-network correlation is therefore not evidence that they are interchangeable across degrees, weighted graphs, or other two-mode boundaries.

For a weighted network, the benchmark keeps the chosen Borgatti-style proportional-tie variant `ES_i=Σ_j[1-Σ_q p_iq m_jq]` separate; it is not obtained by inserting weighted edges into the binary `1+2P/k` identity. `Efficiency=ES_i/k_i` uses distinct direct alters as denominator in the existing weighted output. Original-paper fidelity for that weighted extension is separately limited by the source audit.

### 3.3 Johnson–Sasson seven-term decomposition

This is an exact decomposition of the same constraint definition under the stated `O_j`, `p`, and eligible-neighbor convention; it is not a new independent SH score. Let `k=|N(i)|`. The seven terms in Eq. (4) are:

`T1 = (1/k²) Σ_j O_j` (inverse-degree component)

`T2 = Var_{j∈N(i)}(p_ij) Σ_j O_j` (tie-heterogeneity component)

`T3 = k Cov_{j∈N(i)}(O_j,p_ij²)` (concentration–tie covariance component)

`T4 = 2 Σ_{j,q∈N(i), j≠q} O_j p_ij p_iq p_qj` (balanced triadic term)

`T5 = Σ_{j,q∈N(i), j≠q} O_q p_ij² p_jq²` (indirect triadic term)

`T6 = Σ_{j,q,h∈N(i) all distinct, q∉N(h)} O_j p_iq p_qj p_ih p_hj` (shadow-ego term)

`T7 = Σ_{j,q,h∈N(i) all distinct, q∈N(h)} O_j p_iq p_qj p_ih p_hj` (quadriad term)

`C_i = T1+T2+T3+T4+T5+T6+T7`.

The variance/covariance inside T2–T3 is across ego `i`'s alters. It is not the later across-node analysis of what explains variation in constraint. In binary undirected `O_j=1`, the current implementation has `T2=T3=0`; terms T4–T7 still depend on the surrounding graph. For a degree-zero ego, all seven terms and constraint are undefined. The source leaves the variance divisor implicit; the implementation uses population moments across `k` alters, which gives the exact algebraic identity.

### 3.4 Brokerage opportunity and exclusivity: P, Q, and PQ

Let `G_i` be the unordered pairs of alters of ego `i` that have no direct edge between them. For a gap `{a,b}`, let `c_ab=|N_G(a)∩N_G(b)|`, counting common neighbors in the observed whole graph, including ego `i`:

`P_i=|G_i|`; `Q_i=(1/P_i)Σ_{ {a,b}∈G_i } 1/c_ab`; `PQ_i=Σ_{ {a,b}∈G_i }1/c_ab=P_iQ_i`.

`P` is open-pair opportunity volume. `Q` is mean inverse common-neighbor count (an exclusivity/substitute scarcity summary over those gaps). `PQ` totals exclusivity-weighted opportunities. They answer different questions. The article also gives a binary sole-broker indicator `I(c_ab=1)` and considers longer bypass variants; those are separately named alternatives, not silently pooled into baseline Q.

If `P=0`, Q is undefined and PQ is 0. If `P>0`, every gap has at least ego as a common neighbor, so `c_ab≥1`. For a disconnected graph, Q still uses common neighbors in the specified observed graph, not shortest-path reachability. A future-bypass or walk-based Q must name its distance/discount parameter and must not replace the source's base Q.

### 3.5 Native two-mode effective size

For focal node `i` in one mode, retain its original opposite-mode affiliates and all same-mode actors attached to those affiliates. Let `Γ_i` be the resulting same-mode contact set. For each `j∈Γ_i`, `r_ij=|Γ_j∩Γ_i|/|Γ_i|`, with `Γ_j` evaluated inside this same ego-conditioned two-mode subnetwork. Then:

`ES_i^native=|Γ_i| - Σ_{j∈Γ_i} r_ij`.

The paper defines `ES=0` when `|Γ_i|=0`. It counts nonredundant same-class contacts. It is not the number of patents/affiliations and it is not Burt effective size on a projection. The benchmark's `ES/|Γ_i|` efficiency and sum of Eq. (8) dyadic constraints are explicitly analyst-derived variants, not original node-level formulas. The weighted Eq. (9)–(10) versions are source-transcribed but not computed for the full 2016 patent layer.

### 3.6 ISH and RSH alternatives

**ISH (Yu et al., 2017):** for each adjacent pair, use `w_ij=k_i+k_j`; normalize these weights over ego's incident ties to get `p_ij`, then apply the constraint expression. In that paper the resulting score is a key-node importance score, where smaller weighted constraint indicates greater importance. It is not a new global-path centrality.

**RSH (Burt, 2015):** for ordered alters `a,b`, `RSH_ba=Σ_{k∈N(b),k≠a,b}(1-m_ba)p_bk(1-m_ka)`, where `p_bk=z_bk/Σ_x z_bx` and `m_ba=z_ba/max_x z_bx`. Aggregate over ordered ego-alter dyads with the paper's factor `1/2`; the separately reported normalized form divides by `choose(k_i,2)`. High raw RSH means more reinforced brokerage paths under this formula, not simply more open pairs. The observed boundary for alters' ties and the normalization must be stated. Weighted RSH is not complete in the current outputs.

### 3.7 Other measures and their boundaries

| Measure | Calculation / question | Status and interpretation boundary |
|---|---|---|
| O/E | Observed co-occurrence compared with expected co-occurrence under the named independence baseline | A co-occurrence association diagnostic, not Burt and not itself an SH score. The expectation model and margins are part of the estimand. |
| Open triads / closure | In a one-mode graph, open alter pairs `P` and their complement among `choose(k,2)`; closure is closed alter pairs divided by eligible alter pairs | Denominator depends on degree; not a standalone measure of exclusive brokerage. Undefined for `k<2`. |
| Native two-mode closure | Opsahl `C* = closed simple four-paths / eligible simple four-paths`; closure requires a six-cycle over five distinct nodes | Separate from one-mode triangle closure and native effective size. Undefined when the path denominator is zero. The legacy repeated-start four-cycle result is superseded; see the erratum. |
| Ego betweenness | Sum over unconnected alter pairs of the fraction of shortest paths between them that pass through ego, under the declared ego-network boundary | A path-dependence measure; not equal to P/Q/PQ. |
| Global betweenness | Fraction of whole-network geodesics passing through a node, with exact/approximate and normalization declared | A path-centrality measure; disconnected-pair convention must be specified. |
| Articulation / bridge / removal impact | Whether removing a node/edge increases components, and the connectivity change after removal | Complementary vulnerability/alternative-route measures; binary topological status is not an economic payoff. |
| Gould–Fernandez brokerage | Directed brokerage counts for a predeclared mutually exclusive role partition | Not applicable unless role groups and edge direction have substantive justification. Patent citation direction alone does not create role groups. |
| Overlapping memberships | Fractional membership or category-composition measures | Requires a justified membership matrix and normalization. CPC category nodes are not actors; category overlap does not by itself make CPC-node brokerage behavioral. |
| HIS / MaxD / HAM / SHCE and related objective methods | Method-specific diffusion, community, spanner, or economic objective | Retain each source's objective and selection rule. A forced top-k or optimization output is not an SH existence test. |

## 4. Hand-check fixture and exact boundary rules

On a binary undirected graph where ego `e` links to `a,b,c,d`, and only alter edges `a-b` and `c-d` exist:

- `k=4`, `t=2`, and `P=choose(4,2)-2=4`.
- `ES=4-2(2)/4=3`; `efficiency=3/4=0.75`.
- In the graph containing no other edges, each gap has only ego as a common neighbor: `Q=1`, `PQ=4`.
- Burt constraint is `0.5625`; projected closure is `2/6=1/3`.
- Add a separate actor connected to `a` and `c`: the ego's own open alter pairs are unchanged, but the whole-network common-neighbor count for `{a,c}` changes. Base Q falls to `0.875` and PQ to `3.5`; this shows why P is local opportunity volume while Q uses competitors elsewhere in the graph.

Boundary table:

| Case | Rule |
|---|---|
| `degree=0` | P=0 and PQ=0; Q undefined; Burt constraint, binary ES/efficiency, local closure, and JS terms undefined. Native BC18 ES is 0 only when its native `|Γ_i|=0`. |
| `degree=1` | Binary ES=1 and efficiency=1; Burt constraint=1 under `O=1`; P=0, PQ=0, Q undefined; closure undefined because no alter pair exists. |
| `P=0` | Q undefined, never 0-imputed; PQ=0. |
| Zero strength | Normalized `p` is undefined. Do not rank as if a normalized score were 0. Exclude zero-weight edges or declare a separate convention before analysis. |
| Disconnected | Keep components. Local ego statistics use their specified neighborhoods; path metrics retain unreachable-pair denominators/flags. |
| Directed | Preserve in/out semantics and declare the exact symmetrization, if any. Do not apply an undirected formula without a stated transformation. Gould–Fernandez requires a predeclared directed role partition. |
| Weighted | Keep count and fractional projections separate; define units, normalization, maximum tie, and zero-strength cases. Binary P/Q/PQ are not carried over by assumption. |
| Ties / top-k | Use declared direction (constraint is reversed), exact eligible population, tie handling, and deterministic ID tie-break; report actual selected count. |

## 5. Comparison and hypothesis-testing contract

1. Report each metric's estimand and validity mask before correlations or ranks.
2. Show Pearson and rank correlation, top-k overlap, degree/strength strata, and the exact population used. A high correlation does not prove equivalence; a low correlation does not establish validity.
3. Compare degree-matched descriptive patterns separately from degree-preserving graph randomization, bipartite fixed-margin randomization, temporal nulls, and negative controls. Their p-values answer different questions.
4. Do not select a definition by whichever yields significance. Keep the preregistered primary analysis distinct from exploratory variants and selection-adjusted analyses.
5. An outcome-validation claim requires an explicitly timed outcome, leakage-safe split, baseline controls for prior output and degree/strength, technology/year controls, suitable count likelihood, and out-of-sample scores with uncertainty. A metric that predicts a patent outcome does not establish causality or all structural-hole mechanisms.
6. Preserve the all-utility primary population, all-category sensitivity, and AI×Decision subgroup as distinct populations. A subgroup result does not generalize to all patents.

## 6. Current 2016 evidence boundary

- Assignee graph: 43,414 observed nodes, 7,135 binary edges, 37,261 isolates, and 6,153 nonisolates. P is positive for 1,284 nodes. This is a retrospective observed-assignee network and source release identity remains unverified.
- In the valid nonisolate sample, Pearson(degree, ES)=0.975 and Spearman=0.739; Pearson(degree, constraint)=−0.522 and Spearman=−0.747. At degree 2, P and ES have identical ordering by the exact formula. These results show overlap and degree dependence, not which construct is correct.
- JS covariance attribution across the 6,153 nonisolates assigns `Cov(T1,C)/Var(C)=95.25%` to the inverse-degree term. In the 2,333-node degree≥2 subset this quantity is 34.91%. These are not causal effects or standalone variance shares; the full covariance interactions and denominator appear in the separate decomposition report.
- CPC subgroup-code graph: 163,939 symbols and 8,339,697 binary edges; P and Q/PQ results cover all nodes, with 125,736 P-positive nodes. The saved-output comparison finds Spearman(ES,P)=0.997 and Spearman(degree,constraint)=−0.991; this describes classification-code topology, not actor brokerage.
- Native 2016 assignee effective size and projected binary effective size have Spearman 0.9879 among eligible nodes, with 297 unequal values among 6,153. High rank agreement does not erase their different affiliation boundaries.
- Corrected native assignee six-cycle closure is 116,267 closed among 706,697 eligible four-paths (`0.164522` global); the corrected local measure is defined for 1,492 nodes. The old oracle record remains preserved and invalid for the stated measure.
- The complete 2016 benchmark is not complete. CPC JS7, CPC weighted/fractional/native variants, inventor, some citation variants, and broader time-safe external-validity work remain open or blocked.

## 7. Method-family applicability and present status

The complete 704-cell variant-by-layer ledger remains `METHOD_VARIANT_LAYER_STATUS.csv`. In the 2016 assignee projection, binary, count, fractional, weighted, P/Q/PQ, ISH, RSH and selected path diagnostics have completed outputs. This does not mean every named literature family is complete.

The CPC group-directory table uses subgroup-form CPC symbols. Binary constraint/ES/efficiency and P/Q/PQ have all-node outputs; JS seven-term decomposition is not executed. CPC subclass binary outputs cover 665 nodes. Weighted/fractional CPC, native CPC and ten-year CPC/citation panels are not complete. The 2016 inventor layer is `DATA_BLOCKED` on official source access/release identity.

## 8. Source, formula, and implementation evidence

| Method | Primary-source locator | Existing implementation evidence |
|---|---|---|
| Burt constraint / activity share | Burt (1992), *Structural Holes*; effective-size discussion in a Duke-hosted excerpt at printed pp. 54–55; organization factor and constraint at pp. 62–64. No DOI verified for the book. Full book is not archived in this workspace. | `assignee_2016/EXECUTION_RECEIPT.json`; `math/EXHAUSTIVE_RECEIPT.json`; independent source audit in `FORMULA_SOURCE_AUDIT_20261204.md`. |
| Binary ES / efficiency | Burt (1992) and Borgatti (1997), *Connections* 20(1):35–38; no DOI verified for the latter. | Binary identity in `assignee_2016/EXECUTION_RECEIPT.json`; CPC saved-output identities in `cpc_pair_quality/CPC_GROUP_COMPARISON_RECEIPT_20261204.json`. |
| Johnson–Sasson seven terms | Johnson & Sasson (2026), DOI [10.1287/stsc.2024.0297](https://doi.org/10.1287/stsc.2024.0297), Eqs. (1)–(2) printed p. 4; Eq. (4) p. 5; Table 2 p. 6; Eq. (5) p. 7; covariance interpretation in the later variance/composition sections. | Binary all-node assignee receipt; count-weighted receipt and full covariance CSVs. CPC subgroup JS terms not computed. Official source audit is additive and describes the local PDF page-integrity limitation. |
| P/Q/PQ and variants | Borgatti & Everett (2026), DOI [10.1287/stsc.2026.0799](https://doi.org/10.1287/stsc.2026.0799), section 5, printed pp. 13–14; appendix bypass variants separately identified. | Assignee oracle/output; `cpc_pair_quality/PAIR_QUALITY_RECEIPT.json`; CPC all-node comparison receipt. |
| Native two-mode effective size | Burchard & Cornwell (2018), DOI [10.1016/j.socnet.2018.04.001](https://doi.org/10.1016/j.socnet.2018.04.001), Eq. (6) printed p. 14, Eq. (7) p. 15; weighted Eqs. (9)–(10), pp. 17–18. | `native_two_mode/NATIVE_TWO_MODE_RECEIPT.json`; 489 independent-reference nodes plus boundary fixtures. Weighted native equations remain uncomputed. |
| ISH | Yu et al. (2017), DOI [10.1016/j.physa.2017.05.028](https://doi.org/10.1016/j.physa.2017.05.028), definitions/Eqs. (2)–(3), printed p. 320. | `extended/EXTENDED_RECEIPT.json`; all 43,414 assignee nodes. |
| RSH | Burt (2015), DOI [10.1016/j.socnet.2015.04.008](https://doi.org/10.1016/j.socnet.2015.04.008), unnumbered displayed definitions, printed pp. 153–154. | `extended/EXTENDED_RECEIPT.json`; binary RSH only. |
| Native two-mode closure | Opsahl (2012), DOI [10.1016/j.socnet.2011.07.001](https://doi.org/10.1016/j.socnet.2011.07.001); author technical explanation: [two-mode clustering](https://toreopsahl.com/tnet/two-mode-networks/clustering/). | Corrected implementation and 512-incidence-matrix oracle in `opsahl/`; real 2016 result receipt; superseded legacy record retained per `SIX_CYCLE_CLOSURE_ERRATUM.md`. |
| Weighted count/fractional projection | Each is an explicit network construction; source weights are co-assignment counts or `1/(s−1)` per patent. | `projection_bias/PROJECTION_BIAS_RECEIPT.json` and `weighted_js/WEIGHTED_JS_RECEIPT.json`; original full-text fidelity remains separately gated. |

## 9. Freeze and unresolved gates

This V1.0 contract freezes the names, equations, node units, normalization boundaries, eligibility rules, and interpretation boundaries used for this benchmark. Source archive identity, inventor acquisition, complete CPC seven-term and weighted/native variants, ten-year CPC/citation windows, and the full predictive-validity suite are not certified by freezing this contract. The overall verdict must remain `BENCHMARK_PARTIAL_WITH_BLOCKERS` until those independent gates have evidence.
