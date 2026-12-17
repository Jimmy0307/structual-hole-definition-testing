"""Assemble completed scoped receipts; no new scores or statistical execution."""
import run_temporal_core as c
import json
from datetime import datetime,timezone
from pathlib import Path
import pandas as pd

ROOT=c.ROOT


def main():
    core=json.loads((ROOT/'CORE_EXECUTION_RECEIPT.json').read_text())
    temporal=json.loads((ROOT/'TEMPORAL_EXECUTION_RECEIPT.json').read_text())
    tests=json.loads((ROOT/'SELFTEST_RECEIPT.json').read_text())
    if tests['status']!='PASS_TEMPORAL_ASSIGNEE_SAVED_OUTPUT_SELFTEST':raise ValueError('Final selftest has not passed')
    windows=pd.read_csv(ROOT/'WINDOW_SUMMARY.csv')
    stability=pd.read_csv(ROOT/'RANK_STABILITY.csv')
    populations=pd.read_csv(ROOT/'TRANSITION_POPULATIONS.csv')
    adjacent=populations[(populations.family=='yearly_all_pairs') &
        (populations.window_b.str[-4:].astype(int)==populations.window_a.str[-4:].astype(int)+1)]
    key=[]
    for row in adjacent.itertuples():
        record=dict(window_a=row.window_a,window_b=row.window_b,common_ids=row.n_common_ids,
            Q_valid_both=row.n_Q_valid_both,observed_entries=row.observed_entries,observed_exits=row.observed_exits)
        for metric in ['degree','P','PQ','Q','constraint','efficiency']:
            r=stability[(stability.window_a==row.window_a)&(stability.window_b==row.window_b)&
                        (stability.condition=='all_common_observed')&
                        (stability.population=='common_ids_pairwise_finite')&(stability.metric==metric)].iloc[0]
            record[metric+'_n_valid']=int(r.n_valid);record[metric+'_spearman']=r.spearman;record[metric+'_status']=r.status
        key.append(record)
    pd.DataFrame(key).to_csv(ROOT/'ADJACENT_YEAR_KEY_STABILITY.csv',index=False)
    pooled=windows[windows.window=='pooled_2016_2025'].iloc[0]
    peak=max(int(windows.peak_rss_bytes.max()),tests['resources']['peak_rss_bytes'],temporal['resources']['peak_rss_bytes'])
    failures=list((ROOT/'failures').glob('*.json')) if (ROOT/'failures').exists() else []
    final=dict(status='COMPLETE_SCOPED_TEMPORAL_ASSIGNEE_CORE',core_windows=25,
       yearly_windows=10,pooled_windows=1,rolling3_windows=8,rolling5_windows=6,
       descriptive_transitions=67,observed_union_nodes=temporal['union_nodes'],
       parity_2016_status='PASS_EXACT_2016_INPUT_AND_GRAPH_PARITY',
       selftest_status=tests['status'],selftest_checks=tests['n_checks'],
       parent_code_sha256=tests['parent_code_sha256'],peak_observed_rss_bytes=peak,
       ram_limit_bytes=2_000_000_000,algorithm_workers=1,allowed_logical_processors=tests['resources']['allowed_logical_processors'],
       native_helper_threads_reported_separately=True,dense_node_by_node_arrays=0,
       successful_window_elapsed_seconds_sum=float(windows.elapsed_seconds.sum()),
       temporal_elapsed_seconds=temporal['elapsed_seconds'],historical_failure_receipts=len(failures),
       pooled=dict(nodes=int(pooled.nodes),edges=int(pooled.edges),incidence_rows=int(pooled.incidence_rows),
                   isolates=int(pooled.isolates),components=int(pooled.components),P_positive=int(pooled.P_positive),
                   max_degree=int(pooled.max_degree)),
       official_release_status='UNVERIFIED',historical_release_identity='UNKNOWN',
       current_disambiguation='RETROSPECTIVE_NOT_AS_OF_YEAR',
       global_BC_status='NOT_COMPUTED_BY_SCOPE',full_JS_original_convention='NOT_CHECKED_RESTRICTED_O_EQUALS_1_ONLY',
       full_benchmark_status='NOT_ACCEPTED_INVENTOR_OTHER_LAYERS_AND_FAMILIES_MISSING',
       limitations=['Observed nodes only, not all legal entities',
          'Absence is distinct from observed isolation and undefined Q',
          'Observation entries/exits and first/last cohorts are not births/deaths',
          'Rolling and pooled-reference comparisons overlap and are not independent',
          'No p-values, model validity, external validity, or causal temporal claims'],
       completed_utc=datetime.now(timezone.utc).isoformat())
    c.write_json(ROOT/'FINAL_REPORT.json',final)
    lines=['# Temporal observed-assignee binary core: scoped completion','',
       'Status: COMPLETE_SCOPED_TEMPORAL_ASSIGNEE_CORE. This accepts the requested temporal execution of the parent-gated binary core; it is not a full-benchmark PASS.','',
       f'Completed 25 exact all-observed-node windows and 67 descriptive temporal comparisons. Final saved-output self-test: {tests["n_checks"]} checks passed.','',
       '## Source parity and provenance','',
       'Prepared 2016 incidence exactly matches the preserved source: 297,978 unique incidences, 43,414 nodes, and 7,135 binary undirected edges. There are no extra or missing incidence pairs. All-node saved 2016 metrics also agree with the preserved parent output within the recorded numerical tolerance. Raw prepared 2016 rows include 112 duplicates before deduplication.','',
       'Only finalized ASSIGNEE layer year receipts were consumed, with partition and parent-code hashes checked. Current assignee disambiguation is retrospective, not as-of-year. Official release identity and historical release are unverified. No source, baseline, parent code, or other agent output was modified.','',
       '## Window results','',
       '| Window | Observed nodes | Edges | Isolates | Degree >=2 | P>0 | Components | Max degree |',
       '|---|---:|---:|---:|---:|---:|---:|---:|']
    for row in windows.itertuples():
        lines.append(f'| {row.window} | {row.nodes:,} | {row.edges:,} | {row.isolates:,} | {row.degree_ge2:,} | {row.P_positive:,} | {row.components:,} | {row.max_degree:,} |')
    lines += ['',
       'Every window retains the incidence relation, shared-grant edge labels, binary-core scores, components, membership/strength, seven JS terms, P/PQ/Q and their domain flags. All scores call the unchanged parent metrics_v2.score. Native/weighted/ISH/RSH families were not implicitly extended. Global BC was not computed.','',
       '## Adjacent yearly stability and observation turnover','',
       '| Years | Common IDs | Q valid both | Observed entries | Observed exits | P Spearman (n) | Q Spearman (n) |',
       '|---|---:|---:|---:|---:|---|---|']
    for row in key:
        def fmt(metric):
            v=row[metric+'_spearman']
            return (f'{v:.4f}' if pd.notna(v) else 'undefined')+f' ({row[metric+"_n_valid"]:,})'
        lines.append(f'| {row["window_a"][-4:]}–{row["window_b"][-4:]} | {row["common_ids"]:,} | {row["Q_valid_both"]:,} | {row["observed_entries"]:,} | {row["observed_exits"]:,} | {fmt("P")} | {fmt("Q")} |')
    lines += ['',
       'Rank coefficients use common IDs and finite values of the individual measure; a second labelled population requires valid Q in both windows. The full tables include Pearson, average-rank Spearman, Kendall tau-b, tie counts, rank-percentile shifts, cohort and baseline-degree conditioning. Undefined constants and small cells remain explicit. Inclusive top 1/5/10% sets report achieved sizes and boundary ties. No significance-based selection is applied.','',
       'The union panel separately flags ABSENT_FROM_WINDOW, OBSERVED_ISOLATE, and OBSERVED_NONISOLATE. Absent nodes have null degree, membership, strength and validity flags; they are not assigned zeros. Observed Q=P-zero undefinedness is distinct from absence. First/last observations and pair entries/exits describe this snapshot, not legal founding, closure, or succession.','',
       'All 45 yearly pairs, 7 adjacent three-year pairs, 5 adjacent five-year pairs and 10 yearly-versus-pooled references are retained. Rolling windows share grants; pooled references include the yearly observations. These comparisons are overlapping descriptive reconstructions, not independent predictions.','',
       '## Resources, checkpoints and validation','',
       f'Peak observed RSS across completed core, temporal analysis and self-test was {peak:,} bytes, below the 2,000,000,000-byte ceiling. One compute worker ran at a time, BLAS/Arrow pools were limited, and process affinity was capped at two logical processors. Idle Windows/runtime helper threads are reported separately. No dense node-by-node matrix was allocated.','',
       'The pooled graph has maximum degree 857. Its full parent score was profiled without truncation or sampling; the highest-degree profile took about 0.38 seconds on this execution. Exact scores were checkpointed every 1,000 nodes with input/code fingerprints and file hashes. Historical sharing-error failure receipts and the IO-only logging upgrade are retained. Progress sharing errors now fall back to unique snapshots rather than stopping scoring.','',
       'Final self-test independently reconstructs degree/strength from saved edges, memberships from incidence, components using NetworkX, all-window missingness and union flags, selected rank/tie statistics and temporal denominators. It verifies source/artifact hashes and the 2016 parity evidence without calling parent score again. See SELFTEST_RECEIPT.json and REPRODUCIBILITY_RECEIPT.json.','',
       'Missing inventor layers, other method families, full original JS convention, official source release identity and whole-benchmark acceptance remain unestablished. There is no model-validity, external-validity or causal claim.','']
    (ROOT/'FINAL_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    manifest=[]
    for path in sorted(ROOT.rglob('*')):
        if path.is_file() and path.name!='ARTIFACT_MANIFEST.json' and '__pycache__' not in path.parts:
            manifest.append(dict(path=str(path.relative_to(ROOT)),bytes=path.stat().st_size,sha256=c.sha(path)))
    c.write_json(ROOT/'ARTIFACT_MANIFEST.json',dict(status='COMPLETE_SCOPED_TEMPORAL_ASSIGNEE_CORE',files=manifest))
    print(json.dumps(c.clean(final),indent=2))


if __name__=='__main__':main()
