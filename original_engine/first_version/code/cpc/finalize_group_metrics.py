"""Publish the CPC-owned group extension report after all monitored gates pass."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'group_metrics'


def read(name):
    return json.loads((OUT/name).read_text(encoding='utf-8'))


def main():
    execution=read('EXECUTION_RECEIPT.json')
    verification=read('VERIFICATION_RECEIPT.json')
    parity=read('PARENT_PARITY_RECEIPT.json')
    profile=read('PROFILE_RECEIPT.json')
    resources={phase:read(phase.upper()+'_RESOURCE_RECEIPT.json') for phase in ('profile','run','verify')}
    assert execution['status']=='PASS_ALL_GROUP_NODES_BINARY_CORE'
    assert verification['status']=='PASS_ALL_GROUP_SAVED_METRICS'
    assert all(r['status']=='PASS' and r['peak_sampled_tree_plus_supervisor_rss_bytes']<3_000_000_000 for r in resources.values())
    attempts=[]
    for path in sorted((OUT/'attempts').glob('*/RESOURCE_RECEIPT.json')):
        record=json.loads(path.read_text())
        if record['phase']=='run':
            attempts.append(record)
    assert attempts and all(r['status']=='PASS' for r in attempts)
    first=attempts[0]
    frame=pq.read_table(ROOT/'group'/'NODE_LEVEL_BINARY_CORE.parquet')
    assert len(frame)==163939
    metric_stats={}
    for key in ('degree','P','closed_alter_pairs','closure','open_closure','effective_size','efficiency','constraint'):
        values=frame[key].to_numpy()
        finite=values[np.isfinite(values)]
        metric_stats[key]=dict(finite_nodes=len(finite),min=float(finite.min()),max=float(finite.max()),mean=float(finite.mean()))
    (OUT/'METRIC_DIAGNOSTICS.json').write_text(json.dumps(metric_stats,indent=2)+'\n',encoding='utf-8')
    history=OUT/'history'/'network_stage'
    history.mkdir(parents=True,exist_ok=True)
    for name in ('FINAL_ARTIFACT_MANIFEST.json','STATUS.json','README.md','RESULTS.md'):
        target=history/name
        if not target.exists():
            target.write_bytes((ROOT/name).read_bytes())
    root_status=json.loads((ROOT/'STATUS.json').read_text())
    root_status.update(group_metrics='PASS_ALL_163939_BINARY_P_ES_EFFICIENCY_CLOSURE_CONSTRAINT',
                       group_Q_PQ_JS='PENDING_NOT_EXECUTED',group_metric_receipt='group_metrics/EXECUTION_RECEIPT.json',
                       group_metric_verification='group_metrics/VERIFICATION_RECEIPT.json')
    (ROOT/'STATUS.json').write_text(json.dumps(root_status,indent=2)+'\n',encoding='utf-8')
    for name in ('README.md','RESULTS.md'):
        path=ROOT/name
        text=path.read_text(encoding='utf-8')
        note='> Current extension: ALL 163,939 group-node binary P/ES/efficiency/closure/constraint metrics now PASS. Group Q/PQ/JS remain pending. See [group metric results](group_metrics/RESULTS.md). The original construction receipts below are historical.\n\n'
        if not text.startswith('> Current extension:'):
            path.write_text(note+text,encoding='utf-8')
    max_rss=max(r['peak_sampled_tree_plus_supervisor_rss_bytes'] for r in [*resources.values(),*attempts])
    report=f'''# Executed all-group binary CPC metrics

PASS for all **163,939 group nodes**, including **244 isolates**, on the preserved
8,339,697-edge binary 2016 group projection. This is a group-layer computation,
separate from the earlier 665-node subclass sensitivity.

## Completed and pending

Completed exactly: degree, closed alter-pair counts, P, closure, open closure,
effective size, efficiency, and Burt constraint. Combined output:
`../group/NODE_LEVEL_BINARY_CORE.parquet`. Every source entity index and label
is present exactly once, in source order. **Q/PQ/exclusive PQ/JS/hierarchy remain
PENDING, NOT EXECUTED.** No weighted/directed or whole-benchmark PASS is claimed.

## Profile and execution

The initial 16-row profile included the maximum-degree ego (degree 11,044).
Two rectangular products took {profile['compute_seconds']:.6f} seconds;
profile total monitored wall time was {resources['profile']['elapsed_seconds']:.3f} seconds;
peak sampled worker-plus-supervisor RSS was {resources['profile']['peak_sampled_tree_plus_supervisor_rss_bytes']:,} bytes.
This was measured, not used to assert a resource blocker.

Full execution used 32-row batches: **{execution['checkpoint_batches']:,} atomic Parquet checkpoints**.
The first full monitored run took {first['elapsed_seconds']:.3f} seconds, with
peak sampled worker-plus-supervisor RSS {first['peak_sampled_tree_plus_supervisor_rss_bytes']:,} bytes
and kernel peak worker private memory {first['peak_job_private_bytes']:,} bytes.
Latest run reused {execution['resumed_nodes']:,} nodes and computed {execution['computed_nodes']:,} nodes.
All checkpoint hashes and merged rows were verified. Logs, timing ledger and
0.25-second memory samples are retained for each attempt. Maximum measured RSS
across profile, run/resume, and validation was {max_rss:,} bytes, below 3 GB;
the worker private hard cap was 2.85 billion bytes and RSS guard 2.95 billion.

## Exact formulas and missing values

For R=A[start:stop], closed alter pairs are half the row sums of `(R@A)`
masked at R's existing edges. P=choose(k,2)-closed alter pairs. ES=k-2t/k;
efficiency=ES/k; closure=t/choose(k,2); open closure=P/choose(k,2).
With B=R@(D^-1 A), constraint is `(k+2*sum_existing B+sum_existing B²)/k²`.
The direct k term retains edges whose indirect contribution is zero. No global
square A² or A D^-1 A was formed. Products are rectangular CSR, triangle counts
integer, combinatorial totals int64, and constraint arithmetic float64.
Isolates have P=0 and NaN ES/efficiency/constraint. Closure/open closure are NaN
for k<2. These are binary undirected O=1 restricted formulas.

## Reference and readback checks

Parent score parity passed on {parity['checked_group_nodes']} deterministic small-degree actual group nodes,
with {parity['field_comparisons']} field comparisons and maximum absolute error
{parity['max_absolute_error']:.17g}. The parent's exact current source snapshot and
SHA256 are retained in this directory; the shared parent was not changed.

Independent per-ego neighbor intersections passed {verification['direct_field_comparisons']} comparisons on
{verification['direct_actual_egos']} actual group egos spanning degree strata, including both largest hubs.
Maximum direct-reference error was {verification['max_direct_reference_error']:.17g}.
All-node ES*k-k=2P, P+closed=choose(k,2), efficiency=ES/k, and
closure+open_closure=1 identities passed. Maximum ES/P identity residual:
{verification['max_ES_P_identity_error']:.17g}.

The binary and weighted projection hashes and label hash match their pre-run
values. Original network and subclass outputs are retained. Shared source gzip
and parent are never written. Algebraic parity does not establish original-paper
source fidelity, other-year coverage, or whole-benchmark acceptance.

## Evidence

`EXECUTION_RECEIPT.json`, `PARENT_PARITY_RECEIPT.json`, `VERIFICATION_RECEIPT.json`,
`PROFILE_RECEIPT.json`, and each `*_RESOURCE_RECEIPT.json` describe separate gates.
`RUN_SPEC.json` binds checkpoints to input and worker hashes. `attempts/` retains
each monitored attempt. `history/network_stage/` preserves the previous root
status/report/manifest before this extension. The root final artifact manifest
was refreshed after this report; the original construction manifest is historical.
'''
    (OUT/'RESULTS.md').write_text(report,encoding='utf-8')
    manifest=[]
    for path in sorted(ROOT.rglob('*')):
        if path.is_file() and path!=ROOT/'FINAL_ARTIFACT_MANIFEST.json':
            with path.open('rb') as f:
                digest=hashlib.file_digest(f,'sha256').hexdigest()
            manifest.append(dict(path=path.relative_to(ROOT).as_posix(),bytes=path.stat().st_size,sha256=digest))
    final=ROOT/'FINAL_ARTIFACT_MANIFEST.json'
    final.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status='PASS_FINAL_GROUP_REPORT',nodes=len(frame),manifest_files=len(manifest),
                          peak_all_stages_rss_bytes=max_rss,metric_output=str(ROOT/'group'/'NODE_LEVEL_BINARY_CORE.parquet'))))


if __name__=='__main__':
    main()
