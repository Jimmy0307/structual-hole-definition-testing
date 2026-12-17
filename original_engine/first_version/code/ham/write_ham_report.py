"""Human-readable gates for the completed bounded HAM checkpoint."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import rankdata
from run_ham_checkpoint import OUT,sha,now,save

r=json.loads((OUT/'HAM_RUN_RECEIPT.json').read_text())
domain=json.loads((OUT/'HAM_SOURCE_AND_DOMAIN_RECEIPT.json').read_text())
oracle=json.loads((OUT/'SYNTHETIC_ORACLE_RECEIPT.json').read_text())
corr=pd.read_csv(OUT/'M_SENSITIVITY_RANK_CORRELATIONS.csv')
overlap=pd.read_csv(OUT/'M_SENSITIVITY_TOP_SET_OVERLAP.csv')
gates={
 'overall_classification':'PARTIAL_3K_LCC',
 'source_formula_and_epsilon':'VERIFIED_LOCAL_PRIMARY_PDF_P4',
 'other_initialization_and_numerical_defaults':'EXPLICIT_SCENARIOS_NOT_ORIGINAL_DEFAULTS',
 'independent_small_dense_oracle':'PASS_SMALL_SYNTHETIC_ONLY',
 'm2_m4_m8_LCC_execution':'CONVERGED_SCENARIO_TOLERANCES',
 'dimension_sensitivity':'MATERIAL_TOP_SET_SENSITIVITY_OBSERVED_NO_M_SELECTED',
 'all_node_disconnected_domain':'PENDING_NOT_EXECUTED',
 'algorithm1_line9_Kmeans':'NOT_RUN',
 'community_ground_truth_validation':'NOT_RUN',
 'SHII_evaluation':'NOT_RUN_WRITTEN_FRACTION_VS_REPORTED_SCALE_UNRESOLVED',
 'original_unsmoothed_objective_monotonicity':'NOT_CERTIFIED_M4_STEP2_INCREASE_OBSERVED',
 'global_optimum':'NOT_ESTABLISHED',
 'whole_F08_or_phaseK_pass':False,
 'patent_official_release_provenance':'UNVERIFIED'}
runrows=[];maxres=0.;maxorth=0.;maxfill=0;rawinc=[]
for x in r['m_statuses']:
    m=x['m'];t=pd.read_csv(OUT/f'ITERATION_TRACE_m{m}.csv')
    maxres=max(maxres,t.eigen_residual_relative.max());maxorth=max(maxorth,t.orthogonality_error.max());maxfill=max(maxfill,int(t.LU_nnz.max()))
    for z in t.loc[t.raw_objective_delta.gt(1e-9)].to_dict('records'):rawinc.append({'m':m,'iteration':int(z['iteration']),'increase':z['raw_objective_delta'],'smoothed_delta':z['smoothed_objective_delta']})
    runrows.append(f"| {m} | {x['completed_iterations']} | {x['checkpoint_raw_objective']:.9f} | {x['checkpoint_smoothed_objective']:.9f} | {x['elapsed_seconds']:.2f} | {x['status']} |")
corrrows='\n'.join(f"| {int(x['m_a'])} vs {int(x['m_b'])} | {x['spearman_row_norm']:.4f} |" for x in corr.to_dict('records'))
orows='\n'.join(f"| {int(x['m_a'])} vs {int(x['m_b'])} | {int(x['top_percent'])}% | {int(x['n_a'])} / {int(x['n_b'])} | {int(x['intersection'])} | {x['jaccard']:.4f} |" for x in overlap.to_dict('records'))
srcrows='\n'.join(f"| `{p}` | `{v['sha256']}` |" for p,v in domain['sources'].items())
report=f'''# F08 HAM: bounded 2016 assignee largest-component checkpoint

**Overall classification: PARTIAL_3K_LCC.** Report assembled {now()} UTC, local date 2026-12-03 Asia/Taipei. The continuous HAM objective and row-norm ranking were implemented and checked on the 3,073-node largest connected component only. m=2,4,8 all converged under declared numerical scenario tolerances. This is not full-graph HAM, full original Algorithm1 evaluation, whole F08 acceptance or phase K completion.

## What was verified and executed

The local He16 primary PDF matches the formula registry hash. The source is He et al., “Joint Community and Structural Hole Spanner Detection via Harmonic Modularity,” DOI 10.1145/2939672.2939807. PDF page 4 Equation 4, Equations 7–8, Algorithm1 and their surrounding solution text were inspected; pages 6–7 supply the SHII definition, table and simulation/reporting context. The formula/algorithm page and evaluation page were also visually checked. This is targeted method/evaluation reading, not a claim that every page of the article was fully reviewed.

Implemented B=I-D^-1 A, P=BF, F^T F=I_m, q_i=1/(2 sqrt(||P_i||²+epsilon)), and R=B^T diag(q) B. Each update selects the m smallest-eigenvalue eigenvectors of R. Nodes are scored by ascending ||F_i||; lower is more spanner-like under this continuous formulation. Right-orthogonal basis rotations leave the subspace's node norms unchanged.

The paper explicitly sets **epsilon=1e-4**. The Gaussian QR initialization, seed 20261203, m=[2,4,8], solver details and convergence tolerances are **declared scenarios**, not recovered original defaults. m is an embedding/community-dimension sensitivity; no optimal or true number of assignee communities was inferred. Algorithm1 line 9 (remove top-k spanners and apply K-means) was not run, and there is no community accuracy or diffusion claim.

## Component restriction and excluded domain

The full parent 2016 binary co-assignment graph was reconstructed from all 297,978 unique incidence pairs, without AI filtering. All 43,414 nodes' degrees, weighted strengths and affiliation counts match the complete parent metrics; the LCC membership also matches exactly.

| Domain receipt | Count |
|---|---:|
| Full 2016 graph nodes / edges | 43,414 / 7,135 |
| Full connected components | 38,545 |
| Isolates | 37,261 |
| Computed LCC nodes / edges | **3,073 / 4,951** |
| Excluded nodes / components | **40,341 / 38,544** |
| Fraction of full node population scored | **7.08%** |

All rankings and sensitivities below are conditional on this induced LCC. Omitted nodes were not assigned zero scores, worst ranks or arbitrary embeddings. The full disconnected domain remains unresolved: D^-1 is undefined at isolates, and each nonisolated connected component supplies a constant nullspace direction. With 1,284 nonisolated components, m=2,4,8 can select arbitrary component-nullspace combinations on the disconnected nonisolate graph; this can produce trivial zero-residual subspaces rather than a unique all-node brokerage ranking. The LCC m sensitivity does not solve that all-node domain problem.

## Convergence, objectives and bounded resources

The frozen stopping scenarios require relative smoothed-objective change <=1e-7 AND projector-distance change <=1e-5 for three consecutive updates. Per-m caps were 50 updates and a hard 90 seconds; the sweep hard limit was 300 seconds. Each worker used one BLAS thread. All three completed within budget, with no sparse solver/numeric gate failure and no smoothed-objective increase.

| m | Updates | Final raw Eq4 objective | Final smoothed objective | Worker seconds | Status |
|---|---:|---:|---:|---:|---|
{chr(10).join(runrows)}

Sweep elapsed time was {r['sweep_elapsed_seconds']:.2f} seconds. Sparse R had 144,095 nonzeros; maximum LU factor nonzeros were {maxfill:,}, below the 2,000,000 R / 10,000,000 LU caps. No dense full graph or dense LCC matrix was formed. Dense oracle matrices were restricted to 12/16 nodes, below the 32-node limit. Eigen residuals relative to max(1, ||R||_F) were at most {maxres:.3g}; orthogonality Frobenius error at most {maxorth:.3g}. Complete eigenvalues, cutoff gaps, residuals and traces are retained.

**Finite-epsilon distinction:** the weights correspond to the smoothed objective sum sqrt(||BF_i||²+epsilon), while source Equation4 states the unsmoothed sum ||BF_i||. Both were monitored. At m=4 update 2, the raw objective increased by **0.0089969554** even as the smoothed objective decreased by **0.0021171185**. Therefore this implementation does not certify monotone descent of the original epsilon=0 objective; the smoothing distinction is material. The smoothed floor is n*sqrt(epsilon)=30.73, close to the reported final values, so the stopping rule also required subspace stability rather than objective change alone. Numerical convergence is not proof of a global optimum or exact author-code replication.

## m sensitivity: ranks and selected-node sets

Average ranks use ascending raw node row norm, with a declared 12-decimal numerical tie convention. Global LCC rank correlations are positive, but they do not imply stable highest-priority spanner sets.

| Dimension pair | Spearman rank correlation, n=3,073 |
|---|---:|
{corrrows}

Top1/5/10% sets are reporting scenarios, not paper-selected k values. Each requested size is ceil(fraction*n), retaining all nodes tied at the boundary. This explains achieved sizes above the nominal ceiling.

| Dimension pair | Scenario top fraction | Achieved sizes | Intersection | Jaccard |
|---|---|---:|---:|---:|
{orows}

The most selective sets are particularly sensitive: m=2 shares just **2 nodes** with either m=4 or m=8 in the top1% scenario, with Jaccard about **0.03**, despite overall rank correlations about .78/.74. Even m=4 versus m=8 has top1% Jaccard only .327. No m was chosen after seeing these results, and no stable all-purpose top-spanner list is claimed.

## Independent numerical oracle and basis invariance

Twelve one-step cases cover path, cycle, star and a deterministic asymmetric graph at m=2,4,8. Eighteen further comparisons cover six independently evolving dense/sparse iterations per m on the asymmetric graph. The dense reference explicitly builds neighbor averages and outer-product weighted R, then uses numpy.linalg.eigh; it does not call the production sparse operator/update. Sparse R actions, objective values, smallest eigenvalues, minimum trace and eigensubspaces agree within recorded thresholds. The oracle handles a repeated cutoff eigenvalue as a nonunique selected subspace instead of demanding arbitrary vector equality.

Maximum one-step operator-action error was 8.9e-15, eigenvalue error 1.7e-15, and multistep projector error 2.1e-14. Orthogonal rotations preserve raw/smoothed objectives, residual weights, node row norms and tolerance-aware ranks; maximum synthetic row-norm difference was 3.4e-16. These tests verify numerical equivalence on small cases and basis invariance within the selected subspace. They do not establish independence from m, initialization, disconnected component allocation or alternate stationary solutions.

## SHII ambiguity: no invented multiplier or effectiveness result

On PDF page 6, the displayed SHII definition divides the influenced nodes outside the seed's community by all influenced nodes. With nonnegative influence indicators and positive denominator, that fraction is bounded by 0 and 1. The same page's Table3 reports values above 1, including DBLP LT HAM=5.384. Page7 calls these average SHII values and describes repeated seed selection/diffusion simulation, but the inspected presentation does not resolve the discrepancy between the written ratio and reported scale.

This task does **not** infer a percentage, scaling factor, multiplier, corrected equation or author effectiveness magnitude. SHII remains **REPORTING_SCALE_UNRESOLVED**. No LT/IC simulation, ground-truth assignee communities, SHII value or superiority claim is produced. Ranking a current patent co-assignment LCC does not replicate that information-diffusion experiment.

## Separate gates and remaining scope

| Gate | Status |
|---|---|
| Local primary PDF identity; IRLS formula; epsilon | Verified targeted source transcription |
| Initialization / m / solver / convergence defaults | Explicit scenarios; not original default verification |
| Independent dense/sparse small oracle; rotation invariance | Passed small numerical cases |
| LCC m=2,4,8 execution | Converged to scenario criteria |
| Dimension stability | Material top-set sensitivity; no m selected |
| Original unsmoothed monotonicity / global optimum | Not certified; raw increase documented |
| Full disconnected/all-node graph | Pending; no full-graph claim |
| Algorithm1 clustering / ground-truth communities | Not run |
| SHII reporting scale / diffusion effectiveness | Unresolved / not run |
| Whole F08 / phase K / patent official release | No pass claim / provenance remains UNVERIFIED |

The appropriate deliverable status is **PARTIAL_3K_LCC**, even though all three bounded numerical runs converged. No further expansion was undertaken under this task.

## Artifacts and preservation

Files are confined to ham/: HAM_PROTOCOL.md and freeze receipt; ham_sparse.py; run_ham_checkpoint.py; independent SYNTHETIC_ORACLE_RECEIPT.json; HAM_SOURCE_AND_DOMAIN_RECEIPT.json; LCC_ADJACENCY.npz and LCC_NODE_ORDER.csv; EXCLUDED_NODE_IDS.csv; per-m CHECKPOINT/ITERATION_TRACE/WORKER_RECEIPT/HAM_LCC_SCORES files; M_SENSITIVITY_RANK_CORRELATIONS.csv; M_SENSITIVITY_TOP_SET_OVERLAP.csv; TOP_SET_SCENARIOS.json; HAM_RUN_RECEIPT.json; this report; and HAM_VALIDATION_RECEIPT.json. The primary PDF text/render excerpts are local read-only-source audit derivatives, not new downloaded papers.

| Source path | SHA-256 |
|---|---|
{srcrows}

All recorded source hashes were rechecked unchanged after the run. Parent metric/source files, frozen baselines, literature registry, data_recovery and external_validity outputs were not written. No installations or additional data downloads occurred.
'''
(OUT/'HAM_REPORT.md').write_text(report,encoding='utf-8')
# Validate saved numerical artifacts without rerunning or expanding the experiment.
assert len(r['m_statuses'])==3 and all(x['status']=='CONVERGED_SCENARIO_TOLERANCES' for x in r['m_statuses'])
assert domain['lcc_nodes']==3073 and domain['excluded_nodes']==40341
assert oracle['status']=='PASS_SMALL_SYNTHETIC_ONLY'
assert len(oracle['single_step_cases'])==12 and len(oracle['multistep_asymmetric_cases'])==18
ids=pd.read_csv(OUT/'LCC_NODE_ORDER.csv',dtype=str).node_id
rotation_checks=[]
for m in [2,4,8]:
    F=np.load(OUT/f'CHECKPOINT_m{m}.npz')['F'];s=pd.read_csv(OUT/f'HAM_LCC_SCORES_m{m}.csv',dtype={'node_id':str},float_precision='round_trip')
    assert F.shape==(3073,m) and s.node_id.equals(ids)
    v=np.linalg.norm(F,axis=1);assert np.allclose(v,s.HAM_row_norm,rtol=1e-12,atol=1e-14)
    assert np.array_equal(rankdata(np.round(v,12)),s.HAM_ascending_rank)
    assert np.linalg.norm(F.T@F-np.eye(m))<1e-8
    O=np.linalg.qr(np.random.default_rng(20261203).normal(size=(m,m)))[0]
    rot=np.linalg.norm(F@O,axis=1)
    assert np.max(np.abs(rot-v))<1e-12
    assert np.array_equal(rankdata(np.round(rot,12)),s.HAM_ascending_rank)
    rotation_checks.append({'m':m,'max_row_norm_error':float(np.max(np.abs(rot-v))),'rounded_rank_invariant':True})
    t=pd.read_csv(OUT/f'ITERATION_TRACE_m{m}.csv')
    assert t.numeric_valid.all() and not t.smoothed_objective_increased.any()
for p,x in domain['sources'].items():assert sha(p)==x['sha256']
for n,h in r['output_hashes'].items():assert sha(OUT/n)==h
assert sha(OUT/'HAM_PROTOCOL.md')==r['protocol']['protocol_sha256']
r['overall_classification']='PARTIAL_3K_LCC'
r['separate_gates']=gates
r['report_sha256']=sha(OUT/'HAM_REPORT.md')
save('HAM_RUN_RECEIPT.json',r)
save('HAM_VALIDATION_RECEIPT.json',{'checked_utc':now(),'overall_classification':'PARTIAL_3K_LCC','numerical_status':'BOUNDED_LCC_SCENARIO_CHECKS_COMPLETE','gates':gates,'checks':['3073 saved LCC IDs and three checkpoint shapes/scores/ranks verified','all three workers converge under frozen scenario tolerances','no smoothed-objective increases; raw m4 step2 increase explicitly retained','12 one-step and 18 multistep independent dense oracle checks retained','source and recorded output hashes unchanged; protocol freeze verified'],'LCC_checkpoint_rotation_checks':rotation_checks,'raw_objective_increases':rawinc,'report_sha256':sha(OUT/'HAM_REPORT.md'),'run_receipt_sha256':sha(OUT/'HAM_RUN_RECEIPT.json')})
print(json.dumps({'overall_classification':'PARTIAL_3K_LCC','report':str(OUT/'HAM_REPORT.md'),'models_m':[2,4,8],'all_converged_scenarios':True,'SHII':'REPORTING_SCALE_UNRESOLVED','full_graph':False}))
