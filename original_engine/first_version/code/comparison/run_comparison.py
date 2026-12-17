"""Descriptive comparisons only. All writes are confined to this script's directory.

Run with --config config.json after the owning source and protocol are available.
No empirical column mapping or decomposition is guessed.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
from scipy import stats

ROOT = Path(__file__).resolve().parent
SEED, DRAWS = 20261203, 200


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def clean(x):
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, np.ndarray)):
        return [clean(v) for v in x]
    if isinstance(x, np.generic):
        return clean(x.item())
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def write_json(path, obj):
    path.write_text(json.dumps(clean(obj), indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')


def finite(frame, cols):
    return np.isfinite(frame[cols].to_numpy(dtype=float)).all(axis=1)


def coefficient(x, y, method):
    if len(x) < 3:
        return np.nan, 'INSUFFICIENT_N_LT_3'
    if np.ptp(x) == 0 or np.ptp(y) == 0:
        return np.nan, 'UNDEFINED_CONSTANT'
    if method == 'pearson':
        return float(stats.pearsonr(x, y).statistic), 'OK'
    if method == 'spearman':
        return float(stats.spearmanr(x, y).statistic), 'OK'
    return float(stats.kendalltau(x, y, variant='b').statistic), 'OK'


def top_membership(values, k):
    threshold = np.partition(values, len(values) - k)[len(values) - k]
    above, boundary = values > threshold, values == threshold
    weights = above.astype(float)
    weights[boundary] = (k - int(above.sum())) / int(boundary.sum())
    return weights, above | boundary, threshold, int(above.sum()), int(boundary.sum())


def overlap(x, y, fraction):
    n = len(x)
    if n == 0:
        return {'status': 'EMPTY_POPULATION', 'n': 0}
    k = max(1, math.ceil(fraction * n))
    wx, ix, tx, ax, bx = top_membership(x, k)
    wy, iy, ty, ay, by = top_membership(y, k)
    expected = float(wx @ wy)
    return dict(status='OK', n=n, k=k, fraction=fraction,
                tie_expected_intersection=expected, tie_expected_overlap_at_k=expected / k,
                inclusive_intersection=int((ix & iy).sum()), inclusive_union=int((ix | iy).sum()),
                inclusive_jaccard=float((ix & iy).sum() / (ix | iy).sum()),
                a_inclusive_n=int(ix.sum()), b_inclusive_n=int(iy.sum()),
                a_threshold=tx, b_threshold=ty, a_strict_above=ax, b_strict_above=ay,
                a_boundary_ties=bx, b_boundary_ties=by,
                a_constant=bool(np.ptp(x) == 0), b_constant=bool(np.ptp(y) == 0))


def correlations(frame, metrics, population, scope, denominator_mode):
    cols = list(metrics)
    common = finite(frame, cols)
    rows = []
    for a, b in itertools.combinations(cols, 2):
        mask = common if denominator_mode == 'common_all_metrics_sensitivity' else finite(frame, [a, b])
        x, y = frame.loc[mask, [a, b]].to_numpy(dtype=float).T
        for method in ('pearson', 'spearman', 'kendall_tau_b'):
            value, status = coefficient(x, y, method)
            rows.append(dict(population=population, scope=scope, denominator_mode=denominator_mode,
                             n_population=len(frame), n_valid=len(x), n_excluded=len(frame)-len(x),
                             metric_a=a, metric_b=b, method=method, coefficient=value, status=status,
                             correlation_orientation='raw_values_constraint_and_ISH_not_reversed',
                             a_unique=len(np.unique(x)), b_unique=len(np.unique(y))))
    return rows


def covariance_identity(frame, terms, weights, c_col, constant, population):
    rows, cov_rows = [], []
    mask = finite(frame, terms + [c_col])
    z = frame.loc[mask, terms].to_numpy(float)
    c = frame.loc[mask, c_col].to_numpy(float)
    n = len(z)
    w = np.array(weights, float)
    if n < 2:
        cov = np.full((7, 7), np.nan)
        row = dict(status='INSUFFICIENT_N_LT_2', n_valid=n)
    else:
        cov = np.cov(z, rowvar=False, ddof=1)
        diagonal = float(np.dot(w*w, np.diag(cov)))
        off_diagonal = float(w @ cov @ w - diagonal)
        actual = float(np.var(c, ddof=1))
        derived = float(w @ cov @ w)
        error = np.abs(c - (constant + z @ w))
        point_pass = bool(np.allclose(c, constant + z @ w, atol=1e-10, rtol=1e-8))
        variance_pass = bool(np.isclose(actual, derived, atol=1e-10, rtol=1e-8))
        row = dict(status='PASS' if point_pass and variance_pass else 'FAIL_IDENTITY', n_valid=n,
                   pointwise_pass=point_pass, variance_pass=variance_pass,
                   max_pointwise_error=float(error.max()), var_C=actual,
                   weighted_diagonal_sum=diagonal, weighted_cross_covariance_sum=off_diagonal,
                   w_transpose_cov_w=derived, variance_identity_error=actual-derived, ddof=1)
    for i, a in enumerate(terms):
        for j, b in enumerate(terms):
            cov_rows.append(dict(population=population, term_a=a, term_b=b, n_population=len(frame),
                                 n_valid=n, n_excluded=len(frame)-n, ddof=1,
                                 covariance=cov[i,j], weighted_covariance=weights[i]*weights[j]*cov[i,j],
                                 status='OK' if n >= 2 else 'INSUFFICIENT_N_LT_2'))
    rows.append(dict(population=population, n_population=len(frame), n_excluded=len(frame)-n, **row))
    return rows, cov_rows


def metric_estimands(frame, cfg):
    """Bootstrap recomputes finite masks and ranks in each component sample."""
    out = {}
    metrics = cfg['metrics']
    for metric in metrics:
        x = frame[metric].to_numpy(float)
        x = x[np.isfinite(x)]
        out[('finite_metric_mean', metric, '', '')] = float(x.mean()) if len(x) else np.nan
    common = finite(frame, list(metrics))
    for a, b in itertools.combinations(metrics, 2):
        for mode in ('pairwise_finite_primary','common_all_metrics_sensitivity'):
            mask=common if mode=='common_all_metrics_sensitivity' else finite(frame,[a,b])
            x, y = frame.loc[mask, [a, b]].to_numpy(float).T
            for method in ('pearson', 'spearman', 'kendall_tau_b'):
                out[(mode+'_correlation', a, b, method)] = coefficient(x,y,method)[0]
    terms, weights = cfg['terms'], np.array(cfg['term_weights'], float)
    mask = finite(frame, terms + [cfg['C_column']])
    if mask.sum() >= 2:
        cov = np.cov(frame.loc[mask, terms].to_numpy(float), rowvar=False, ddof=1)
        for i, a in enumerate(terms):
            for j in range(i, 7):
                out[('term_covariance', a, terms[j], '')] = cov[i,j]
        out[('variance', cfg['C_column'], '', '')] = float(np.var(frame.loc[mask,cfg['C_column']], ddof=1))
        out[('variance_identity', 'w_cov_w', '', '')] = float(weights @ cov @ weights)
    else:
        for i, a in enumerate(terms):
            for j in range(i, 7):
                out[('term_covariance', a, terms[j], '')] = np.nan
        out[('variance', cfg['C_column'], '', '')] = np.nan
        out[('variance_identity', 'w_cov_w', '', '')] = np.nan
    return out


def bootstrap(frame, cfg, population, rng):
    """Resample components; save numeric draws and RNG state every 20 draws."""
    component=cfg['component_column']
    groups=[np.array(v,dtype=int) for v in frame.groupby(component,sort=True).indices.values()]
    point=metric_estimands(frame,cfg)
    keys=list(point)
    g=len(groups)
    matrix=np.full((DRAWS,len(keys)),np.nan)
    node_counts=[]
    completed=0
    checkpoint_dir=cfg.get('bootstrap_checkpoint_dir')
    checkpoint=None
    identity=hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()).hexdigest()
    if checkpoint_dir:
        checkpoint_dir=Path(checkpoint_dir).resolve()
        if not checkpoint_dir.is_relative_to(ROOT):
            raise ValueError('Checkpoint outside owned scope')
        checkpoint_dir.mkdir(parents=True,exist_ok=True)
        checkpoint=checkpoint_dir/(population+'.npz')
        state_path=checkpoint_dir/(population+'.state.json')
        if checkpoint.exists():
            with np.load(checkpoint,allow_pickle=False) as saved:
                if str(saved['config_identity'].item())!=identity:
                    raise ValueError('Checkpoint input/config mismatch')
                if json.loads(str(saved['keys'].item()))!=[list(k) for k in keys]:
                    raise ValueError('Checkpoint estimand mismatch')
                completed=int(saved['completed'].item())
                matrix[:completed]=saved['draws']
                node_counts=list(saved['node_counts'].astype(int))
                rng.bit_generator.state=json.loads(str(saved['rng_state'].item()))
            print(f'bootstrap {population} resumed {completed}/{DRAWS}',flush=True)

    def ci_rows(attempted,final):
        rows=[]
        for j,key in enumerate(keys):
            a=matrix[:attempted,j]
            valid=a[np.isfinite(a)]
            status=('NOT_IDENTIFIABLE_LT_2_COMPONENTS' if g<2 else
                    'POINT_UNDEFINED' if not np.isfinite(point[key]) else
                    'ALL_DRAWS_UNDEFINED' if len(valid)==0 else
                    'PARTIAL_UNDEFINED_DRAWS' if len(valid)<attempted else 'OK_DESCRIPTIVE')
            lo,hi=np.quantile(valid,[.025,.975]) if len(valid) else (np.nan,np.nan)
            rows.append(dict(population=population,estimand=key[0],metric_a=key[1],metric_b=key[2],
                method=key[3],point=point[key],ci_low=lo,ci_high=hi,n_population=len(frame),
                n_components=g,requested_draws=DRAWS,attempted_draws=attempted,
                finite_draws=len(valid),status=status,execution_status='COMPLETE' if final else 'RUNNING_PARTIAL_DRAWS',
                seed=SEED,resampled_nodes_min=min(node_counts) if node_counts else None,
                resampled_nodes_max=max(node_counts) if node_counts else None))
        return rows

    if g>=2:
        for draw in range(completed,DRAWS):
            idx=np.concatenate([groups[i] for i in rng.integers(0,g,size=g)])
            estimates=metric_estimands(frame.iloc[idx],cfg)
            matrix[draw]=[estimates[k] for k in keys]
            node_counts.append(len(idx))
            completed=draw+1
            if completed%20==0:
                method_counts={method:completed for method in
                    ['finite_metric_means','pearson','spearman','kendall_tau_b','term_covariance','Var_C_identity']}
                state=dict(status='RUNNING' if completed<DRAWS else 'POPULATION_COMPLETE',
                    population=population,completed_draws=completed,requested_draws=DRAWS,
                    seed=SEED,methods=method_counts,estimands=len(keys))
                if checkpoint:
                    tmp=checkpoint.with_suffix('.tmp.npz')
                    with tmp.open('wb') as f:
                        np.savez_compressed(f,draws=matrix[:completed],node_counts=np.array(node_counts),
                            completed=completed,config_identity=identity,keys=json.dumps(keys),
                            rng_state=json.dumps(rng.bit_generator.state))
                    tmp.replace(checkpoint)
                    write_json(state_path,state)
                    pd.DataFrame(ci_rows(completed,completed==DRAWS)).to_csv(
                        checkpoint_dir/(population+'.cis.csv'),index=False)
                    write_json(ROOT/'bootstrap_progress.json',state)
                print(f'bootstrap {population} {completed}/{DRAWS}; means/Pearson/Spearman/Kendall/covariance done',flush=True)
    return ci_rows(completed,True)


def run(cfg, out):
    # out must remain in the owned comparison directory.
    out=Path(out).resolve()
    if not out.is_relative_to(ROOT):
        raise ValueError('Outputs must remain within comparison/')
    source, protocol=Path(cfg['source']),Path(cfg['protocol_amendment'])
    if not source.is_file() or not protocol.is_file():
        raise FileNotFoundError('Source parquet and parent protocol amendment must both exist')
    protocol_text=protocol.read_text(encoding='utf-8-sig')
    if not protocol_text.strip():
        raise ValueError('Empty protocol amendment')
    if cfg.get('protocol_reviewed') is not True:
        raise ValueError('Read the parent amendment and explicitly configure protocol_reviewed=true')
    metrics=cfg['metrics']
    if len(metrics)<2 or any(v not in ('higher','lower') for v in metrics.values()):
        raise ValueError('Every comparison metric needs an explicit higher/lower orientation')
    if len(set(cfg['degree_adjusted_metrics']))<2:
        raise ValueError('At least two explicitly defined degree adjusted metrics required')
    terms, weights=cfg['terms'],cfg['term_weights']
    if len(terms)!=7 or len(set(terms))!=7 or len(weights)!=7 or not np.isfinite(weights).all():
        raise ValueError('Exactly seven distinct terms and seven finite signed weights required')
    source_hash,protocol_hash=digest(source),digest(protocol)
    started=time.perf_counter()
    provenance=[dict(role='base_metrics',path=str(source),sha256_before=source_hash)]
    df=pd.read_parquet(source)
    for extra in cfg.get('supplementary_sources',[]):
        path=Path(extra['path']);h=digest(path)
        supplement=pd.read_parquet(path)
        key=cfg['node_id_column']
        if supplement[key].isna().any() or supplement[key].duplicated().any():
            raise ValueError('Supplementary node IDs must be complete and unique')
        if set(supplement[key])!=set(df[key]):
            raise ValueError('Supplementary node universe differs from base source')
        if 'degree' in supplement and 'degree' in df:
            degcheck=df[[key,'degree']].merge(supplement[[key,'degree']],on=key,validate='one_to_one')
            if not (degcheck.degree_x==degcheck.degree_y).all():
                raise ValueError('Supplementary degree mismatch')
        cols=[key]+extra['columns']
        if set(extra['columns'])&set(df.columns):
            raise ValueError('Supplementary source would overwrite an existing column')
        df=df.merge(supplement[cols],on=key,how='left',validate='one_to_one',sort=False)
        provenance.append(dict(role=extra['role'],path=str(path),sha256_before=h,rows=len(supplement),
                               columns=extra['columns']))
    if cfg.get('derive_pair_fractions',False):
        degree=cfg['degree_column'];pairs=df[degree]*(df[degree]-1)/2
        df['P_per_alter_pair']=df[cfg['P_column']].div(pairs.where(pairs>0))
        df['PQ_per_alter_pair']=df['PQ'].div(pairs.where(pairs>0))
    required=list(dict.fromkeys(list(metrics)+terms+[cfg[k] for k in
                        ('node_id_column','degree_column','component_column','P_column','C_column')]))
    missing=set(required)-set(df.columns)
    if missing:
        raise ValueError(f'Missing configured columns: {sorted(missing)}')
    # This source was refreshed to add ego_betweenness. Include it automatically
    # as an explicitly named metric, without guessing any other source mapping.
    if 'ego_betweenness' in df.columns and 'ego_betweenness' not in metrics:
        metrics=dict(metrics,ego_betweenness='higher')
        cfg=dict(cfg,metrics=metrics)
    node,degree,comp,p=map(cfg.get,('node_id_column','degree_column','component_column','P_column'))
    if df[node].isna().any() or df[node].duplicated().any() or df[comp].isna().any():
        raise ValueError('Node IDs must be complete/unique and component IDs complete')
    if not finite(df,[degree]).all() or (df[degree]<0).any() or (df[degree]%1 != 0).any():
        raise ValueError('Degree must be a finite nonnegative integer')
    if not finite(df,[p]).all():
        raise ValueError('P must be finite for explicit population membership')
    actual=dict(all_nodes=len(df),nonisolates=int((df[degree]>0).sum()),P_positive=int((df[p]>0).sum()))
    expected=cfg.get('expected_counts',dict(all_nodes=43414,nonisolates=6153,P_positive=1284))
    if any(actual[k]!=v for k,v in expected.items()):
        raise ValueError(f'Population mismatch: actual={actual}, expected={expected}')
    component_sizes=df.groupby(comp).size()
    # Isolates must be singleton components; otherwise cluster inference is mislabelled.
    if (df.loc[df[degree]==0,comp].map(component_sizes)!=1).any():
        raise ValueError('A supplied isolate belongs to a component with more than one node')
    largest=component_sizes[component_sizes==component_sizes.max()].index
    populations={
        'all':df, 'nonisolates':df[df[degree]>0], 'degree_ge_2':df[df[degree]>=2],
        'P_positive':df[df[p]>0],
        'largest_components':df[df[comp].isin(largest)],
        'outside_largest_nonisolates':df[(~df[comp].isin(largest)) & (df[degree]>0)]}
    core=list(populations)[:4]
    out.mkdir(parents=True,exist_ok=True)
    write_json(out/'run_status.json',dict(status='RUNNING',source=str(source),source_sha256=source_hash,
               protocol_amendment=str(protocol),protocol_sha256=protocol_hash))
    def csv(name,rows,columns=None):
        pd.DataFrame(rows,columns=columns).to_csv(out/name,index=False,encoding='utf-8')
    denominators=[]; corrs=[]; tops=[]; covs=[]; identities=[]; reversals=[];attribution=[]
    for name,frame in populations.items():
        common=finite(frame,list(metrics))
        counts=frame.groupby(comp).size()
        for metric in metrics:
            v=frame[metric].to_numpy(float); f=np.isfinite(v)
            denominators.append(dict(population=name,metric=metric,n_population=len(frame),
                n_finite=int(f.sum()),n_nonfinite=int((~f).sum()),n_zero=int((v[f]==0).sum()),
                n_unique_finite=len(np.unique(v[f])),n_common_all_metrics=int(common.sum()),
                n_components=len(counts),largest_component_share=float(counts.max()/len(frame)) if len(frame) else None,
                status='OK' if len(frame) else 'EMPTY_POPULATION'))
        for mode in ('pairwise_finite_primary','common_all_metrics_sensitivity'):
            corrs.extend(correlations(frame,metrics,name,'population',mode))
        for a,b in itertools.combinations(metrics,2):
            for mode in ('pairwise_finite_primary','common_all_metrics_sensitivity'):
                mask=common if mode=='common_all_metrics_sensitivity' else finite(frame,[a,b])
                x,y=frame.loc[mask,[a,b]].to_numpy(float).T
                x=x*(1 if metrics[a]=='higher' else -1)
                y=y*(1 if metrics[b]=='higher' else -1)
                for fraction in (.01,.05,.10):
                    tops.append(dict(population=name,metric_a=a,metric_b=b,denominator_mode=mode,
                                     n_population=len(frame),n_excluded=len(frame)-len(x),
                                     rank_direction_a=metrics[a],rank_direction_b=metrics[b],
                                     primary_top_set_convention='include_all_boundary_ties',
                                     cutoff_orientation='brokerage_oriented',
                                     **overlap(x,y,fraction)))
        if name in core:
            r,c=covariance_identity(frame,terms,weights,cfg['C_column'],cfg.get('C_constant',0),name)
            identities.extend(r);covs.extend(c)
            vf=frame.loc[finite(frame,terms+[cfg['C_column']])]
            C=vf[cfg['C_column']].to_numpy(float)
            variance=np.var(C,ddof=1) if len(C)>1 else np.nan
            shares=[]
            for term,weight in zip(terms,weights):
                cov=float(np.cov(vf[term].to_numpy(float),C,ddof=1)[0,1]) if len(C)>1 else np.nan
                share=weight*cov/variance if variance>0 else np.nan
                shares.append(share)
                attribution.append(dict(population=name,term=term,n_population=len(frame),n_valid=len(C),
                     variance_C=variance,covariance_term_C=cov,signed_weight=weight,
                     signed_covariance_share=share,ddof=1,
                     status='OK_DIAGNOSTIC_ORIGINAL_CONVENTION_UNCHECKED' if np.isfinite(share) else 'UNDEFINED_VARIANCE',
                     attribution_definition='weight*Cov(term,C)/Var(C)'))
            identities[-1]['covariance_attribution_share_sum']=float(np.sum(shares))
            identities[-1]['covariance_attribution_sum_pass']=bool(np.isclose(np.sum(shares),1,rtol=1e-8,atol=1e-10))
        adjusted=cfg['degree_adjusted_metrics']
        if not set(adjusted).issubset(metrics):
            raise ValueError('Degree adjusted metrics must be among configured metrics')
        # Reversal examples have a pair-specific valid population, consistent with
        # primary comparisons. Common-case sensitivity is in the coefficient tables.
        for a,b in itertools.combinations(adjusted,2):
            valid=frame.loc[finite(frame,[a,b])].reset_index(drop=True)
            if len(valid)<2:
                reversals.append(dict(population=name,metric_a=a,metric_b=b,n_valid=len(valid),
                                      status='INSUFFICIENT_COMMON_N_LT_2'))
                continue
            x=valid[a].to_numpy(float)*(1 if metrics[a]=='higher' else -1)
            y=valid[b].to_numpy(float)*(1 if metrics[b]=='higher' else -1)
            rx,ry=stats.rankdata(-x,method='average'),stats.rankdata(-y,method='average')
            gap=rx-ry
            # Deliberately selected explanatory examples, never prevalence estimates.
            candidates=np.unique(np.r_[np.argsort(gap)[:30],np.argsort(gap)[-30:]])
            pairs=[]
            for i,j in itertools.combinations(candidates,2):
                if (x[i]-x[j])*(y[i]-y[j])<0:
                    pairs.append((min(abs(rx[i]-rx[j]),abs(ry[i]-ry[j])),i,j))
            same_degree_pairs=[]
            for idx in valid.groupby(degree,sort=True).indices.values():
                idx=np.asarray(idx)
                order=idx[np.argsort(gap[idx])]
                selected=np.unique(np.r_[order[:10],order[-10:]])
                for i,j in itertools.combinations(selected,2):
                    if (x[i]-x[j])*(y[i]-y[j])<0:
                        same_degree_pairs.append((min(abs(rx[i]-rx[j]),abs(ry[i]-ry[j])),i,j))
            if not pairs:
                reversals.append(dict(population=name,metric_a=a,metric_b=b,n_valid=len(valid),
                                      status='NO_STRICT_REVERSAL_IN_SELECTED_CANDIDATES'))
            selected_examples=[('global_rank_shift_candidates',item) for item in sorted(pairs,reverse=True)[:5]]
            selected_examples += [('same_degree_rank_shift_candidates',item) for item in sorted(same_degree_pairs,reverse=True)[:3]]
            for example,(selection_scope,(_,i,j)) in enumerate(selected_examples,1):
                row=dict(population=name,metric_a=a,metric_b=b,example=example,n_valid=len(valid),
                         denominator_mode='pairwise_finite_primary',rank_direction_a=metrics[a],rank_direction_b=metrics[b],
                         selection_scope=selection_scope,
                         status='SELECTED_STRICT_REVERSAL_EXAMPLE',same_degree=bool(valid.loc[i,degree]==valid.loc[j,degree]),
                         same_component=bool(valid.loc[i,comp]==valid.loc[j,comp]))
                for label,k in [('node_i',i),('node_j',j)]:
                    row.update({label:valid.loc[k,node],label+'_degree':valid.loc[k,degree],
                                label+'_component':valid.loc[k,comp],label+'_a_value':valid.loc[k,a],
                                label+'_b_value':valid.loc[k,b],label+'_a_rank':rx[k],label+'_b_rank':ry[k]})
                reversals.append(row)
    csv('population_denominators.csv',denominators)
    csv('population_correlations.csv',corrs)
    csv('tie_aware_top_overlap.csv',tops)
    csv('covariance_7x7.csv',covs)
    csv('var_C_identity.csv',identities)
    csv('covariance_attribution.csv',attribution)
    csv('rank_reversal_examples.csv',reversals,columns=None if reversals else
        ['population','metric_a','metric_b','status'])
    # Fixed degree strata: no data-driven significant selection.
    strata=[]
    bins=[('0',0,0),('1',1,1),('2',2,2),('3_4',3,4),('5_9',5,9),('10_19',10,19),('20_plus',20,np.inf)]
    for label,lo,hi in bins:
        frame=df[df[degree].between(lo,hi)]
        for mode in ('pairwise_finite_primary','common_all_metrics_sensitivity'):
            strata.extend(correlations(frame,metrics,'degree_'+label,'degree_stratum',mode))
    # Exact degree conditions provide a second view without arbitrary binning.
    for value,frame in df.groupby(degree,sort=True):
        for mode in ('pairwise_finite_primary','common_all_metrics_sensitivity'):
            strata.extend(correlations(frame,metrics,'exact_degree_'+str(value),'exact_degree',mode))
    csv('degree_strata_correlations.csv',strata)
    comp_summary=[]; within=[]
    for value,frame in df.groupby(comp,sort=True):
        nvalid=int(finite(frame,list(metrics)).sum())
        comp_summary.append(dict(component=value,n=len(frame),n_common_all_metrics=nvalid,
             n_nonisolates=int((frame[degree]>0).sum()),n_P_positive=int((frame[p]>0).sum()),
             status='PAIRWISE_ELIGIBILITY_VARIES' if len(frame)>=3 else 'INSUFFICIENT_COMPONENT_N_LT_3'))
        if len(frame)>=3:
            for mode in ('pairwise_finite_primary','common_all_metrics_sensitivity'):
                within.extend(correlations(frame,metrics,str(value),'within_component',mode))
    csv('component_summary.csv',comp_summary)
    csv('within_component_correlations.csv',within,columns=None if within else
        ['population','scope','denominator_mode','n_valid','metric_a','metric_b','method','coefficient','status'])
    demeaned=[]
    for name in core:
        f=populations[name]
        for a,b in itertools.combinations(metrics,2):
            for mode in ('pairwise_finite_primary','common_all_metrics_sensitivity'):
                mask=finite(f,list(metrics)) if mode=='common_all_metrics_sensitivity' else finite(f,[a,b])
                vf=f.loc[mask]
                residual=vf[[a,b]]-vf.groupby(comp)[[a,b]].transform('mean')
                value,status=coefficient(residual[a].to_numpy(),residual[b].to_numpy(),'pearson')
                demeaned.append(dict(population=name,metric_a=a,metric_b=b,n_valid=len(vf),denominator_mode=mode,
                                      coefficient=value,status=status,method='within_component_demeaned_pearson'))
    csv('within_component_demeaned_pearson.csv',demeaned)
    cis=[]
    rng=np.random.default_rng(SEED)
    print('Point comparisons complete; starting component bootstrap',flush=True)
    for name in core:
        print('bootstrap starting '+name,flush=True)
        cis.extend(bootstrap(populations[name],cfg,name,rng))
    csv('component_bootstrap_CIs.csv',cis)
    unchanged=digest(source)==source_hash
    protocol_unchanged=digest(protocol)==protocol_hash
    for receipt in provenance:
        receipt['sha256_after']=digest(receipt['path'])
        receipt['unchanged']=receipt['sha256_after']==receipt['sha256_before']
    unchanged=unchanged and all(r['unchanged'] for r in provenance)
    write_json(out/'input_provenance.json',provenance)
    status='COMPLETE_DESCRIPTIVE' if unchanged and protocol_unchanged and all(r['status']=='PASS' for r in identities) else 'COMPLETE_WITH_FAILED_CHECKS'
    summary=dict(status=status,counts=actual,expected_counts=expected,source=str(source),
       metrics=metrics,ego_betweenness_status='INCLUDED' if 'ego_betweenness' in metrics else 'NOT_AVAILABLE',
       source_sha256_before=source_hash,source_sha256_after=digest(source),source_unchanged=unchanged,
       protocol_amendment=str(protocol),protocol_sha256=protocol_hash,protocol_unchanged=protocol_unchanged,
       protocol_reviewed=cfg['protocol_reviewed'],original_JS_convention_status='NOT_CHECKED_NO_FULL_ORIGINAL_CLAIM',
       source_variant='binary_undirected_O_equals_1_seven_term_diagnostic',
       covariance_attribution_status='DIAGNOSTIC_ORIGINAL_PAPER_ATTRIBUTION_CONVENTION_NOT_CHECKED',
       supplementary_provenance=provenance,
       seed=SEED,bootstrap_draws=DRAWS,bootstrap_status_counts=pd.Series([r['status'] for r in cis]).value_counts().to_dict(),
       covariance_identity=identities,
       rank_reversal_examples=sum(r['status']=='SELECTED_STRICT_REVERSAL_EXAMPLE' for r in reversals),
       largest_component_ties=len(largest),population_order=list(populations),
       versions=dict(python=platform.python_version(),numpy=np.__version__,pandas=pd.__version__,scipy=scipy.__version__),
       elapsed_seconds=time.perf_counter()-started,
       completed_utc=datetime.now(timezone.utc).isoformat())
    write_json(out/'report.json',summary)
    write_json(out/'run_status.json',summary)
    write_json(ROOT/'bootstrap_progress.json',dict(status='COMPLETE',populations=core,
               draws_per_population=DRAWS,seed=SEED))
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path)
    args=parser.parse_args()
    if args.config is None:
        status=dict(status='BLOCKED_MISSING_SOURCE_AND_PARENT_PROTOCOL',empirical_analysis_executed=False,
          expected_counts_user_supplied=dict(all_nodes=43414,nonisolates=6153,P_positive=1284),
          expected_counts_verified=False,source_sha256=None,protocol_reviewed=False,
          original_JS_convention_status='NOT_CHECKED_NO_FULL_ORIGINAL_CLAIM',
          ego_betweenness_status='AUTO_INCLUDE_IMPLEMENTED_EMPIRICAL_NOT_EXECUTED',
          bootstrap=dict(status='NOT_EXECUTED',draws=200,seed=20261203),
          analyses={k:'NOT_EXECUTED_MISSING_INPUTS' for k in ['common_valid_correlations',
            'degree_strata','tie_aware_overlap','component_comparisons','rank_reversals','covariance_7x7','var_C_identity']})
        write_json(ROOT/'run_status.json',status)
        write_json(ROOT/'report.json',status)
        pd.DataFrame([dict(analysis=k,status=v) for k,v in status['analyses'].items()]).to_csv(ROOT/'analysis_status.csv',index=False)
        print(json.dumps(status,indent=2))
        return 2
    try:
        cfg=json.loads(args.config.read_text(encoding='utf-8-sig'))
        print(json.dumps(clean(run(cfg,ROOT/'results')),indent=2,ensure_ascii=False))
    except Exception as exc:
        write_json(ROOT/'run_status.json',dict(status='FAILED',error_type=type(exc).__name__,error=str(exc)))
        raise
    return 0


if __name__=='__main__':
    sys.exit(main())
