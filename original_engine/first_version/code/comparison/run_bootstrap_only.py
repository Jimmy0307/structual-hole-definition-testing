"""Resume the component bootstrap without recomputing any point comparison."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import run_comparison as m


def main():
    started=time.perf_counter()
    out=m.ROOT/'results'
    cfg=json.loads((m.ROOT/'config.assignee_2016.json').read_text(encoding='utf-8'))
    previous=json.loads((out/'run_status.json').read_text())
    paths=[Path(cfg['source']),Path(cfg['protocol_amendment'])]+[Path(x['path']) for x in cfg['supplementary_sources']]
    provenance=[dict(path=str(p),sha256_before=m.digest(p)) for p in paths]
    if previous.get('source_sha256') and previous['source_sha256']!=provenance[0]['sha256_before']:
        raise ValueError('Base input changed since point comparisons')
    if previous.get('protocol_sha256') and previous['protocol_sha256']!=provenance[1]['sha256_before']:
        raise ValueError('Protocol changed since point comparisons')
    df=pd.read_parquet(cfg['source'])
    for extra in cfg['supplementary_sources']:
        s=pd.read_parquet(extra['path'])
        if set(s.node_id)!=set(df.node_id) or s.node_id.duplicated().any():
            raise ValueError('Supplementary node-universe mismatch')
        if 'degree' in s:
            d=df[['node_id','degree']].merge(s[['node_id','degree']],on='node_id',validate='one_to_one')
            if not d.degree_x.equals(d.degree_y):
                raise ValueError('Supplementary degree mismatch')
        df=df.merge(s[['node_id']+extra['columns']],on='node_id',validate='one_to_one',how='left',sort=False)
    pairs=df.degree*(df.degree-1)/2
    df['P_per_alter_pair']=df.P.div(pairs.where(pairs>0))
    df['PQ_per_alter_pair']=df.PQ.div(pairs.where(pairs>0))
    actual=dict(all_nodes=len(df),nonisolates=int((df.degree>0).sum()),P_positive=int((df.P>0).sum()))
    if actual!=cfg['expected_counts']:
        raise ValueError('Population mismatch')
    point_files=[p for p in out.glob('*.csv') if p.name!='component_bootstrap_CIs.csv']
    point_hashes={p.name:m.digest(p) for p in point_files}
    cfg['bootstrap_checkpoint_dir']=str(out/'checkpoints')
    cfg['bootstrap_input_sha256']={r['path']:r['sha256_before'] for r in provenance}
    m.write_json(out/'input_provenance.json',provenance)
    status=dict(status='RUNNING_CHECKPOINTED_COMPONENT_BOOTSTRAP',counts=actual,
                source=cfg['source'],source_sha256=provenance[0]['sha256_before'],
                protocol_sha256=provenance[1]['sha256_before'],point_estimates_complete=True,
                bootstrap_checkpoint_interval=20,point_estimates_recomputed=False)
    m.write_json(out/'run_status.json',status)
    m.write_json(m.ROOT/'run_status.json',status)
    populations={'all':df,'nonisolates':df[df.degree>0],
                 'degree_ge_2':df[df.degree>=2],'P_positive':df[df.P>0]}
    rng=np.random.default_rng(m.SEED)
    cis=[]
    for name,frame in populations.items():
        print('bootstrap starting '+name,flush=True)
        cis.extend(m.bootstrap(frame,cfg,name,rng))
        pd.DataFrame(cis).to_csv(out/'component_bootstrap_CIs.csv',index=False)
    point_preserved=all(m.digest(out/name)==h for name,h in point_hashes.items())
    for r in provenance:
        r['sha256_after']=m.digest(r['path'])
        r['unchanged']=r['sha256_after']==r['sha256_before']
    m.write_json(out/'input_provenance.json',provenance)
    ident=pd.read_csv(out/'var_C_identity.csv')
    passed=bool((ident.status=='PASS').all() and point_preserved and all(r['unchanged'] for r in provenance))
    summary=dict(status='COMPLETE_DESCRIPTIVE' if passed else 'COMPLETE_WITH_FAILED_CHECKS',
       counts=actual,expected_counts=cfg['expected_counts'],metrics=cfg['metrics'],
       ego_betweenness_status='INCLUDED',source=cfg['source'],source_unchanged=provenance[0]['unchanged'],
       source_sha256_before=provenance[0]['sha256_before'],source_sha256_after=provenance[0]['sha256_after'],
       protocol_amendment=cfg['protocol_amendment'],protocol_reviewed=True,
       protocol_sha256=provenance[1]['sha256_before'],protocol_unchanged=provenance[1]['unchanged'],
       supplementary_provenance=provenance[2:],point_outputs_unchanged_during_bootstrap=point_preserved,
       point_estimates_recomputed=False,seed=m.SEED,bootstrap_draws=m.DRAWS,
       bootstrap_checkpoint_interval=20,bootstrap_populations=list(populations),
       bootstrap_status_counts=pd.Series([r['status'] for r in cis]).value_counts().to_dict(),
       covariance_identity=ident.to_dict(orient='records'),
       original_JS_convention_status='NOT_CHECKED_NO_FULL_ORIGINAL_CLAIM',
       source_variant='binary_undirected_O_equals_1_seven_term_diagnostic',
       covariance_attribution_status='DIAGNOSTIC_ORIGINAL_PAPER_ATTRIBUTION_CONVENTION_NOT_CHECKED',
       limitations=['descriptive observed 2016 assignee network only','no model or external validity claims',
          'no cross-year claim','component exchangeability unestablished',
          'undefined metrics and bootstrap draws preserved','near-constant small-component coefficients can be numerically sensitive'],
       versions=dict(python=m.platform.python_version(),numpy=np.__version__,pandas=pd.__version__,scipy=m.scipy.__version__),
       bootstrap_worker_elapsed_seconds=time.perf_counter()-started,
       implementation_sha256=m.digest(Path(m.__file__)),worker_sha256=m.digest(Path(__file__)),
       completed_utc=datetime.now(timezone.utc).isoformat())
    m.write_json(out/'report.json',summary)
    m.write_json(out/'run_status.json',summary)
    m.write_json(m.ROOT/'run_status.json',summary)
    m.write_json(m.ROOT/'bootstrap_progress.json',dict(status='COMPLETE',populations=list(populations),draws_per_population=m.DRAWS,seed=m.SEED))
    print(json.dumps(m.clean(summary),indent=2),flush=True)


if __name__=='__main__':
    main()
