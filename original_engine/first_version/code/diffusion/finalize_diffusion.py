"""Produce source-scoped handoff and artifact receipts, inside diffusion only."""
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parent


def read(path):return json.loads(path.read_text(encoding='utf-8'))


def main():
    execution=read(ROOT/'EXECUTION_RECEIPT.json');verification=read(ROOT/'VERIFICATION_RECEIPT.json')
    resource=read(ROOT/'RESOURCE_RECEIPT.json');verify_resource=read(ROOT/'VERIFICATION_RESOURCE_RECEIPT.json')
    oracle=read(ROOT/'ORACLE_RECEIPT.json');actual=read(ROOT/'ACTUAL_LCC_REFERENCE_RECEIPT.json')
    assert execution['status']=='PASS_F07_HIS_LCC3073_AND_MAXD_RESTRICTED_OBJECTIVE'
    assert verification['status']=='PASS_SAVED_F07_ARTIFACTS'
    assert resource['status']==verify_resource['status']=='PASS'
    rows=[]
    for folder in sorted((ROOT/'scenarios').iterdir()):
        r=read(folder/'SCENARIO_RECEIPT.json');c=r['HIS_convergence']
        rows.append(dict(scenario=folder.name,resolution=r['spec']['resolution'],seed=r['spec']['seed'],
            nodes=r['nodes'],edges=r['edges'],communities=r['community_count'],partition_seconds=r['partition_seconds'],
            HIS_iterations=c['iterations'],HIS_solver_seconds=c['solver_seconds'],HIS_sort_rank_seconds=r['HIS_ranking_seconds'],
            fixed_point_residual=c['fixed_point_residual'],distinct_HIS_scores=r['HIS_score_distinct_exact'],
            MaxD_partition_min_cut=r['maxd']['base_min_cut'],MaxD_analyst_greedy_seconds=r['maxd']['greedy_seconds']))
    pq.write_table(pa.Table.from_pylist(rows),ROOT/'SCENARIO_SUMMARY.parquet',compression='zstd')
    with (ROOT/'SCENARIO_SUMMARY.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    sensitivity=pq.read_table(ROOT/'PARTITION_RANK_SENSITIVITY.parquet').to_pylist()
    ranges=[]
    for fraction in (.01,.05,.10):
        selected=[r for r in sensitivity if r['top_fraction']==fraction]
        ranges.append(dict(top_fraction=fraction,min_jaccard=min(r['jaccard'] for r in selected),
                           max_jaccard=max(r['jaccard'] for r in selected),pair_comparisons=len(selected)))
    primary=read(ROOT/'scenarios'/'louvain_r1_s20261203'/'SCENARIO_RECEIPT.json')
    primary_top=pq.read_table(ROOT/'scenarios'/'louvain_r1_s20261203'/'TOP_K.parquet').to_pylist()
    summary=dict(status='PASS_F07_SOURCE_RESTRICTED_EXECUTION',write_scope=str(ROOT),
                 HIS='PASS_SOURCE_EQ2_4_ALG1_AND_FINAL_BETA_H_SCORE_ON_LCC3073',
                 MAXD_EQ7='PASS_EXACT_DISJOINT_EXHAUSTIVE_PARTITION_CASE',MAXD_AL2='PENDING_SOURCE_SIGN_AND_IMPLEMENTATION_GAPS',
                 source_vs_analyst_choices='SOURCE_FORMULA_AUDIT.md',nodes=3073,edges=4951,scenarios=9,
                 min_iterations=min(r['HIS_iterations'] for r in rows),max_iterations=max(r['HIS_iterations'] for r in rows),
                 max_fixed_point_residual=execution['max_fixed_point_residual'],
                 small_graph_HIS_oracle='PASS',actual_full_LCC_reference='PASS',saved_artifacts='PASS',
                 partition_ranking_sensitivity=ranges,
                 forced_topk_disclaimer='TOP_K_IS_A_RANKING_CONSTRAINT_NOT_VALIDATED_SPANNER_CLASSIFICATION',
                 measured_run_peak_rss_bytes=resource['peak_sampled_tree_plus_supervisor_rss_bytes'],
                 measured_verify_peak_rss_bytes=verify_resource['peak_sampled_tree_plus_supervisor_rss_bytes'],
                 original_paper_dataset_replication=False,empirical_diffusion_validation=False,whole_benchmark_acceptance=False)
    (ROOT/'STATUS.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    scenario_lines='\n'.join(f"| {r['resolution']:g} | {r['seed']} | {r['communities']} | {r['HIS_iterations']} | {r['HIS_solver_seconds']:.6f} | {r['HIS_sort_rank_seconds']:.6f} | {r['MaxD_partition_min_cut']} |" for r in rows)
    sensitivity_lines='\n'.join(f"| {r['top_fraction']:.0%} | {r['min_jaccard']:.6f} | {r['max_jaccard']:.6f} | {r['pair_comparisons']} |" for r in ranges)
    top_lines='\n'.join(f"| {r['fraction']:.0%} | {r['requested_k']} | {r['tie_inclusive_achieved']} |" for r in primary_top)
    report=f'''# F07 executed source-based diffusion results

HIS PASS on the **3,073-node / 4,951-edge assignee LCC**, with nine recorded
analyst partition settings. MaxD Equation 7 PASS only for the explicit
**disjoint, exhaustive community partition** case. **MaxD-AL2 remains PENDING**:
the source Algorithm 2 prints the opposite optimization direction from Eq.7,
and leaves implementation choices unspecified. It was not silently corrected.

## Source audit

The supplied Lou-Tang PDF was read and relevant formula/algorithm pages rendered
and visually inspected. The read-only registry and PDF hashes match their input
receipts. See `SOURCE_FORMULA_AUDIT.md` for equation anchors, r(v), community
definitions, source parameters, exact reduction proof, and concrete MaxD gaps.
The PDF's registry xref advisory is retained; observed page labels are not used
to claim repaired page integrity.

HIS uses Eq.2-4 / synchronous Algorithm 1, source experimental alpha_i=0.3 and
beta_S=0.5-0.5^|S|, and the final source score **p(v)=max_S beta_S H(v,S)**.
H(v,S)=min of I columns in S. It evaluates ALL subset sizes, using an exact
sorted-importance/suffix-max reduction, with no subset truncation. PageRank is
an allowed source authority choice; its damping 0.85, probability normalization,
teleportation, and tolerance are recorded analyst numerical settings.

Louvain partitions, resolutions/seeds, and selecting the assignee LCC are
analyst inputs, not an assertion that the original paper prescribed those
communities. Original Inventor company communities do not directly transfer to
company/assignee nodes. No new downloads or writes to CPC/parent/registry/source
directories occurred.

## Execution and ranking costs

| Louvain resolution | Seed | Communities | HIS iterations | HIS solve seconds | Sort/rank seconds | Restricted MaxD MC |
|---:|---:|---:|---:|---:|---:|---:|
{scenario_lines}

Largest final fixed-point residual: {execution['max_fixed_point_residual']:.17g},
below epsilon=1e-12. Full monitored execution took {resource['elapsed_seconds']:.3f}
seconds; peak sampled worker-plus-supervisor RSS was
{resource['peak_sampled_tree_plus_supervisor_rss_bytes']:,} bytes. Kernel peak
worker private memory was {resource['peak_job_private_bytes']:,} bytes. A separate
monitored saved-file verification passed in {verify_resource['elapsed_seconds']:.3f}
seconds with RSS peak {verify_resource['peak_sampled_tree_plus_supervisor_rss_bytes']:,} bytes.
The 2.85-billion-byte hard private cap and 2.95-billion-byte RSS guard were never
triggered. Partition and MaxD greedy costs are separate columns in the summary
Parquet/CSV; oracle reference work is not hidden inside the HIS timing column.

## Independent checks

* {oracle['his_graphs']} tiny HIS graphs, including {oracle['his_overlapping_graphs']}
  overlapping-cover graphs: {oracle['his_step_comparisons']} literal all-subset/
  neighbor update comparisons, maximum error {oracle['max_his_step_error']}.
* An independently run literal recurrence on ALL 3,073 actual LCC nodes with
  three explicitly coarsened communities: {actual['iterations']} iterations,
  maximum I/score error {actual['max_importance_error']}/{actual['max_score_error']},
  reference time {actual['reference_seconds']:.3f} seconds. This is a separate
  oracle-only partition, not a claim to enumerate 60-community subsets literally.
* Four tiny MaxD graphs: {oracle['maxd_edge_subset_oracle_comparisons']} exhaustive
  edge-deletion/component cut comparisons, zero discrepancy.
* All nine saved seeded partitions were reproduced. Independent direct
  order-statistic neighborhood equations checked every saved HIS fixed point.
  All {verification['MaxD_exact_objective_greedy_prefixes_verified']:,} saved MaxD
  greedy prefixes and {verification['independent_ARI_and_topk_rows_verified']}
  sensitivity rows passed independent checks.
* Primary epsilon tightened to 1e-14: {verification['primary_strict_tolerance_iterations']}
  iterations, maximum score change {verification['primary_tolerance_score_max_change']:.17g};
  top 1/5/10 percent tie-inclusive sets were unchanged.

## Partition sensitivity and forced rankings

Across the 36 partition pairs, HIS Spearman correlations ranged from
{min(r['spearman_HIS'] for r in sensitivity):.6f} to {max(r['spearman_HIS'] for r in sensitivity):.6f}.
Top-set overlap is more sensitive, including changes in boundary-tie counts:

| Top fraction | Minimum tie-inclusive Jaccard | Maximum | Partition pairs |
|---:|---:|---:|---:|
{sensitivity_lines}

The primary analyst setting is resolution 1 / seed 20261203 (32 communities);
it has {primary['HIS_score_distinct_exact']} distinct exact scores. Its boundary ties:

| Requested fraction | Requested k | Tie-inclusive achieved n |
|---:|---:|---:|
{top_lines}

Exact-k positions use descending score and lexicographic ID within exact ties.
**Top-k is forced ranking, not empirically validated spanner classification.**
There is no claim that rankings are community-independent, that exact ties
justify arbitrary scientific distinctions, or that these scores establish
actual information-diffusion effects.

## MaxD implemented scope and unresolved algorithm

For our disjoint communities covering all nodes, every cross-community edge is
forced into an edge cut and deleting all of them suffices. MC is therefore the
cross-edge count. Eq.7 is exactly distinct cross-edge coverage by removed
vertices. Saved singleton cut decreases are exact. The full-candidate greedy
sequence is an **analyst algorithm for that restricted objective**, with every
marginal and remaining cut saved, including forced zero-gain tail picks. It is
not a globally optimal size-k solution or source AL1/AL2 reproduction. Primary
base MC is {primary['maxd']['base_min_cut']}. General overlapping/partial-terminal
communities and the source recursive multiway-cut approximation remain outside
this PASS.

## Artifacts and retention

Primary node scores: `scenarios/louvain_r1_s20261203/HIS_RANKING.parquet`.
Every scenario also includes I state, partition membership, all iteration
increments, tie-inclusive top-k counts, restricted MaxD singleton ranks and the
entire analyst greedy sequence. See `SCENARIO_SUMMARY.parquet/.csv`,
`PARTITION_RANK_SENSITIVITY.parquet`, `CONVERGENCE_RANK_SENSITIVITY.parquet`,
and separate source/oracle/execution/verification/resource receipts.

Attempt 01's completed scenarios, failure, log and memory samples are retained
under its attempt directory. The failure was in the adjusted-Rand summary's
missing trailing contingency cells; the fixed rerun and independent comparison
checks passed. No failed result is presented as a current PASS.

Scope remains 2016 assignee joint-ownership LCC. Other components and isolates,
original-paper datasets, source-unobserved patents/entities, empirical diffusion
validation, directed/weighted variants and whole-benchmark acceptance are not
claimed. `ARTIFACT_MANIFEST.json` records all current file hashes.
'''
    (ROOT/'RESULTS.md').write_text(report,encoding='utf-8')
    manifest=[]
    for path in sorted(ROOT.rglob('*')):
        if path.is_file() and path!=ROOT/'ARTIFACT_MANIFEST.json':
            with path.open('rb') as f:checksum=hashlib.file_digest(f,'sha256').hexdigest()
            manifest.append(dict(path=path.relative_to(ROOT).as_posix(),bytes=path.stat().st_size,sha256=checksum))
    (ROOT/'ARTIFACT_MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status=summary['status'],nodes=3073,scenarios=9,manifest_files=len(manifest),bytes=sum(r['bytes'] for r in manifest))))


if __name__=='__main__':main()
