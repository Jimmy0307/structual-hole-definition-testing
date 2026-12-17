"""2016 internal citations: technology-labelled brokerage SENSITIVITIES only.

All writes are beneath this script's brokerage_roles directory. The primary
section is cpc_sequence==0 from finalized at-issue raw rows, never CPC-current.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import time
import traceback

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import scipy
from scipy import sparse

from roles_core import ROLES,eligible_paths,hard_scores,overlap_scores,gf_expected,path_role_ids,group_permutation_probabilities

ROOT=Path(__file__).resolve().parent
REV=ROOT.parent
RAW=REV/'decade_data'/'raw_attributes'/'CPC_AT_ISSUE'/'year=2016'
UNIVERSE=REV/'citation'/'CITING_UNIVERSE.parquet'
EDGES=REV/'citation'/'INTERNAL_2016_UNIQUE_EDGES.parquet'
NEGATIVE=REV/'citation'/'NEGATIVE_LAG_EDGES.parquet'
SECTIONS=np.array(list('ABCDEFGHY'))
START=time.perf_counter()


def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def write_json(path,data):
    temporary=path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(data,indent=2,allow_nan=False)+'\n',encoding='utf-8');temporary.replace(path)


def table(path,data):
    frame=pa.Table.from_pylist(data) if isinstance(data,list) else pa.table(data)
    pq.write_table(frame,path,compression='zstd')


def log(stage,**data):
    print(json.dumps({'stage':stage,'elapsed_seconds':round(time.perf_counter()-START,3),**data}),flush=True)


def fingerprint():
    paths=[UNIVERSE,EDGES,NEGATIVE,REV/'literature'/'FORMULA_REGISTRY.json',
           REV/'decade_data'/'CPC_AT_ISSUE_SCAN_RECEIPT.json',REV/'decade_data'/'SOURCE_PROVENANCE.json',
           Path('C:/Users/user/Downloads/270949.pdf'),Path('C:/Users/user/Downloads/1-s2.0-S037887332500084X-main.pdf'),
           ROOT/'roles_core.py',Path(__file__),*sorted(RAW.glob('*.parquet'))]
    return {str(p):dict(bytes=p.stat().st_size,sha256=sha(p)) for p in paths}


def prepare():
    out=ROOT/'inputs';out.mkdir(exist_ok=True)
    universe=pq.read_table(UNIVERSE,columns=['patent_id','patent_date'])
    labels=universe['patent_id'].to_pylist();n=len(labels);assert n==303049
    ids=np.asarray(labels,dtype='S16');order=np.argsort(ids);sorted_ids=ids[order]
    def lookup(values):
        values=np.asarray(values,dtype='S16');pos=np.searchsorted(sorted_ids,values)
        assert np.all(pos<n) and np.array_equal(sorted_ids[pos],values)
        return order[pos].astype(np.int32)
    raw_count=0;invalid_sections=0
    membership=np.zeros((n,len(SECTIONS)),dtype=bool)
    section_rows=np.zeros((n,len(SECTIONS)),dtype=np.int32)
    primary_bits=np.zeros(n,dtype=np.uint16);primary_rows=np.zeros(n,dtype=np.int32)
    first_bits=np.zeros(n,dtype=np.uint16);first_rows=np.zeros(n,dtype=np.int32)
    sequence_counts=Counter()
    primary_first_row=np.full(n,np.iinfo(np.int64).max,dtype=np.int64)
    source_files=[]
    for p in sorted(RAW.glob('*.parquet')):
        columns=['patent_id','cpc_sequence','cpc_section','raw_data_row_number']
        part=pq.ParquetFile(p).read(columns=columns,use_threads=False)
        indices=lookup(part['patent_id'].to_numpy())
        sections=np.asarray(part['cpc_section'].to_numpy(),dtype='U2')
        s=np.searchsorted(SECTIONS,sections);valid=(s<len(SECTIONS))&(SECTIONS[np.minimum(s,len(SECTIONS)-1)]==sections)
        raw_count+=len(part);invalid_sections+=int((~valid).sum())
        membership[indices[valid],s[valid]]=True
        np.add.at(section_rows,(indices[valid],s[valid]),1)
        seq=pc.cast(part['cpc_sequence'],pa.int32()).to_numpy()
        sequence_counts.update(map(int,seq))
        zero=seq==0
        np.add.at(primary_rows,indices[zero],1)
        selected=zero&valid
        np.bitwise_or.at(primary_bits,indices[selected],np.left_shift(np.uint16(1),s[selected].astype(np.uint16)))
        raw_row=part['raw_data_row_number'].to_numpy()
        np.minimum.at(primary_first_row,indices[selected],raw_row[selected])
        one=seq==1;np.add.at(first_rows,indices[one],1)
        selected_one=one&valid
        np.bitwise_or.at(first_bits,indices[selected_one],np.left_shift(np.uint16(1),s[selected_one].astype(np.uint16)))
        source_files.append(dict(path=str(p),rows=len(part)))
    assert raw_count==1939141
    bitcounts=np.array([i.bit_count() for i in range(1<<len(SECTIONS))],dtype=np.int8)
    unique=bitcounts[primary_bits]==1
    groups=np.full(n,-1,dtype=np.int16)
    for s in range(len(SECTIONS)):groups[unique&((primary_bits&(1<<s))>0)]=s
    first_groups=np.full(n,-1,dtype=np.int16)
    first_unique=bitcounts[first_bits]==1
    for s in range(len(SECTIONS)):first_groups[first_unique&((first_bits&(1<<s))>0)]=s
    reasons=np.full(n,'',dtype=object)
    reasons[primary_rows==0]='no_sequence_zero_at_issue_row'
    reasons[(primary_rows>0)&(primary_bits==0)]='no_valid_section_in_sequence_zero_rows'
    reasons[bitcounts[primary_bits]>1]='conflicting_sequence_zero_sections'
    assert np.all(reasons[groups<0]!='')
    counts=membership.sum(axis=1)
    B=np.divide(membership,counts[:,None],out=np.zeros(membership.shape,dtype=float),where=counts[:,None]>0)
    valid_B=counts>0;assert np.allclose(B[valid_B].sum(axis=1),1.)
    primary_labels=[str(SECTIONS[g]) if g>=0 else None for g in groups]
    table(out/'TECHNOLOGY_LABELS.parquet',dict(entity_index=np.arange(n,dtype=np.int32),patent_id=labels,
         primary_at_issue_section=primary_labels,primary_section_valid=groups>=0,primary_missing_reason=reasons.tolist(),
         sequence_zero_rows=primary_rows,sequence_zero_distinct_sections=bitcounts[primary_bits],
         sequence_one_rows=first_rows,sequence_one_first_listed_section=[str(SECTIONS[g]) if g>=0 else None for g in first_groups],
         sequence_one_section_valid=first_groups>=0,
         sequence_zero_first_raw_row=pa.array(primary_first_row,mask=primary_first_row==np.iinfo(np.int64).max),
         all_at_issue_distinct_section_count=counts.astype(np.int16),all_section_membership_valid=valid_B))
    sparse.save_npz(out/'ALL_AT_ISSUE_SECTION_BINARY_M_CSR.npz',sparse.csr_matrix(membership,dtype=np.int32))
    sparse.save_npz(out/'ALL_AT_ISSUE_SECTION_ROWSTOCHASTIC_B_CSR.npz',sparse.csr_matrix(B))
    table(out/'SECTION_LABELS.parquet',dict(section_index=np.arange(len(SECTIONS),dtype=np.int16),section=SECTIONS))
    dates=universe['patent_date'].to_numpy().astype('datetime64[D]').astype(np.int64)
    edges=pq.read_table(EDGES)
    src=lookup(edges['citing_patent_id'].to_numpy());dst=lookup(edges['cited_patent_id'].to_numpy())
    assert len(src)==10580 and np.all(src!=dst)
    lag=dates[src]-dates[dst];negative=lag<0
    known=pq.read_table(NEGATIVE)
    known_internal=known.filter(pc.equal(known['target_primary_2016'],True))
    known_pairs=set(zip(known_internal['patent_id'].to_pylist(),known_internal['citation_patent_id'].to_pylist()))
    actual_pairs={(labels[s],labels[t]) for s,t in zip(src[negative],dst[negative])}
    assert actual_pairs==known_pairs and len(known)==32 and negative.sum()==1
    table(out/'INTERNAL_CITATION_EDGES.parquet',dict(source_index=src,target_index=dst,
         citing_patent_id=edges['citing_patent_id'],cited_patent_id=edges['cited_patent_id'],
         grant_lag_days=lag,negative_grant_lag=negative))
    table(out/'EXCLUDED_NEGATIVE_INTERNAL_EDGE.parquet',dict(citing_patent_id=[labels[s] for s in src[negative]],
          cited_patent_id=[labels[t] for t in dst[negative]],grant_lag_days=lag[negative]))
    full=sparse.csr_matrix((np.ones(len(src),dtype=np.int32),(src,dst)),shape=(n,n));assert full.nnz==10580
    cleaned=sparse.csr_matrix((np.ones(int((~negative).sum()),dtype=np.int32),(src[~negative],dst[~negative])),shape=(n,n))
    sparse.save_npz(out/'CITATION_AS_RECORDED_ALL_CSR.npz',full)
    sparse.save_npz(out/'CITATION_AS_RECORDED_NONNEGATIVE_GRANT_LAG_CSR.npz',cleaned)
    receipt=dict(status='PASS_INPUTS',nodes=n,internal_edges=10580,known_negative_outgoing_citation_rows=32,
        known_negative_internal_edges=1,nonnegative_grant_lag_internal_edges=cleaned.nnz,
        at_issue_raw_files=len(source_files),at_issue_raw_rows=raw_count,invalid_section_rows=invalid_sections,
        primary_labelled_nodes=int((groups>=0).sum()),primary_missing_nodes=int((groups<0).sum()),
        primary_conflicting_nodes=int((bitcounts[primary_bits]>1).sum()),
        primary_group_sizes={str(SECTIONS[i]):int((groups==i).sum()) for i in range(len(SECTIONS))},
        sequence_zero_rows_observed=int(primary_rows.sum()),sequence_one_rows_observed=int(first_rows.sum()),
        sequence_one_labelled_nodes=int((first_groups>=0).sum()),
        sequence_one_group_sizes={str(SECTIONS[i]):int((first_groups==i).sum()) for i in range(len(SECTIONS))},
        sequence_histogram={str(k):v for k,v in sorted(sequence_counts.items())},
        selector_mismatch='NO literal sequence-zero rows in all 1,939,141 selected raw rows; sequence one is a SEPARATE analyst first-listed sensitivity',
        all_section_labelled_nodes=int(valid_B.sum()),all_section_missing_nodes=int((~valid_B).sum()),
        all_section_membership_choice='ANALYST: equal mass across DISTINCT observed at-issue CPC sections; not per-row code frequency',
        primary_choice='TECHNOLOGY_LABEL_SENSITIVITY_ONLY: literal cpc_sequence==0 at issue; unique section or NA',
        missing_category_policy='NA, never a synthetic tenth category; exclude incomplete triples from classified-role sums',
        raw_source='finalized decade_data/raw_attributes/CPC_AT_ISSUE/year=2016; sequence retained',
        citation_direction='citing patent -> cited patent as recorded; not inferred real information flow')
    write_json(out/'INPUT_PREPARATION_RECEIPT.json',receipt)
    log('prepared',**receipt)
    return full,cleaned,labels,groups,B,receipt,first_groups


def categorical_output(out,labels,groups,paths,denominators):
    out.mkdir(parents=True,exist_ok=True)
    raw,partial,meta=hard_scores(len(labels),paths,denominators,groups)
    columns=dict(entity_index=np.arange(len(labels),dtype=np.int32),patent_id=labels,
        technology_section=[str(SECTIONS[g]) if g>=0 else None for g in groups],
        category_valid=meta['category_valid'],roles_complete=meta['complete'],
        raw_total_all_open_paths=meta['all_paths'],partial_total_all_open_paths=meta['all_partial'],
        eligible_paths_complete_technology=meta['known_paths'],unclassified_open_paths=meta['unclassified_paths'])
    for j,role in enumerate(ROLES):
        columns[f'{role}_raw']=pa.array(raw[:,j],mask=~meta['complete'])
        columns[f'{role}_partial']=pa.array(partial[:,j],mask=~meta['complete'])
        columns[f'{role}_raw_known_only']=raw[:,j]
        columns[f'{role}_partial_known_only']=partial[:,j]
    table(out/'GF89_TECHNOLOGY_ROLE_VALUES.parquet',columns)
    return raw,partial,meta


def overlap_output(out,labels,B,paths):
    score,meta=overlap_scores(B,paths)
    columns=dict(entity_index=np.arange(len(labels),dtype=np.int32),patent_id=labels,
        membership_valid=meta['category_valid'],roles_complete=meta['complete'],
        eligible_paths_complete_memberships=meta['known_paths'],unclassified_open_paths=meta['unclassified_paths'])
    for j,role in enumerate(ROLES):
        columns[f'{role}_membership_fractional']=pa.array(score[:,j],mask=~meta['complete'])
        columns[f'{role}_membership_fractional_known_only']=score[:,j]
    table(out/'ALL_SECTION_OVERLAP26_MEMBERSHIP_FRACTIONAL_ROLES.parquet',columns)
    return score,meta


def expected(out,a,labels,groups):
    started=time.perf_counter();known=np.flatnonzero(groups>=0);classified=a[known][:,known].tocsr();g=groups[known]
    if len(known)<3:
        result=dict(status='NOT_APPLICABLE_FEWER_THAN_THREE_KNOWN_CATEGORY_NODES',nodes=len(known),
                    reason='literal cpc_sequence==0 selector absent in supplied 2016 at-issue data; no labels imputed')
        write_json(out/'SOURCE_EXPECTATIONS_RECEIPT.json',result)
        return result
    paths,denominators,pathmeta=eligible_paths(classified)
    raw,partial,_=hard_scores(len(known),paths,denominators,g)
    expectation,expected_partial,meta=gf_expected(g,classified.nnz)
    columns=dict(entity_index=known.astype(np.int32),patent_id=[labels[i] for i in known],technology_section=SECTIONS[g])
    for j,role in enumerate(ROLES):
        columns[f'{role}_observed_raw_known_induced']=raw[:,j]
        columns[f'{role}_observed_partial_known_induced']=partial[:,j]
        columns[f'{role}_source_expected_raw']=expectation[:,j]
        columns[f'{role}_source_expected_partial']=expected_partial[:,j]
    table(out/'GF89_SOURCE_EXPECTATIONS_KNOWN_TECH_INDUCED.parquet',columns)
    result=dict(status='PASS_SOURCE_EXPECTATIONS',**meta,known_induced_path_counts=pathmeta,
                observed_raw_global=raw.sum(axis=0).tolist(),observed_partial_global=partial.sum(axis=0).tolist(),
                expected_raw_global=expectation.sum(axis=0).tolist(),expected_partial_global=expected_partial.sum(axis=0).tolist(),
                missing_scope='separate known-technology induced graph; do not compare partial denominators with full graph if missing categories exist',
                inference='DESCRIPTIVE_SOURCE_IID_EDGE_NULL_ONLY; NO_Z_SCORE_OR_P_VALUE',seconds=time.perf_counter()-started)
    write_json(out/'SOURCE_EXPECTATIONS_RECEIPT.json',result)
    return result


def permutation(out,paths,denominators,groups,replicates=199,seed=20261203):
    started=time.perf_counter();known=np.flatnonzero(groups>=0);valid=(groups[paths]>=0).all(axis=1)
    complete=paths[valid];g=denominators[valid];base_groups=groups[known];rng=np.random.default_rng(seed)
    null=[];shuffled=groups.copy()
    for replicate in range(replicates):
        shuffled[known]=rng.permutation(base_groups)
        role,_=path_role_ids(shuffled,complete)
        raw=np.bincount(role,minlength=5);partial=np.bincount(role,weights=1./g,minlength=5)
        null.append(dict(replicate=replicate,seed=seed,**{f'{r}_raw':int(raw[j]) for j,r in enumerate(ROLES)},
                         **{f'{r}_partial':float(partial[j]) for j,r in enumerate(ROLES)}))
    table(out/'ANALYST_FIXED_GRAPH_GROUP_PERMUTATIONS.parquet',null)
    probabilities=group_permutation_probabilities(base_groups)
    role,_=path_role_ids(groups,complete);observed=np.bincount(role,minlength=5);observed_partial=np.bincount(role,weights=1./g,minlength=5)
    rows=[]
    for j,r in enumerate(ROLES):
        for suffix,total,obs in [('raw',len(complete),observed[j]),('partial',float(np.sum(1./g)),observed_partial[j])]:
            sample=np.array([row[f'{r}_{suffix}'] for row in null])
            rows.append(dict(role=r,measure=suffix,observed=float(obs),exact_label_permutation_mean=float(total*probabilities[j]),
                       monte_carlo_mean=float(sample.mean()),monte_carlo_sd=float(sample.std(ddof=1)),replicates=replicates))
    table(out/'GROUP_PERMUTATION_SUMMARY.parquet',rows)
    result=dict(status='PASS_ANALYST_LABEL_PERMUTATION_SENSITIVITY',seed=seed,replicates=replicates,
        known_label_nodes=len(known),complete_tech_paths=len(complete),
        group_sizes_exactly_preserved=True,NA_positions_fixed=True,graph_fixed=True,
        all_mediator_competition_denominators_fixed=True,
        role_probabilities=probabilities.tolist(),null='ANALYST fixed graph, random labels with observed group counts; DISTINCT FROM GF89 edge-Bernoulli null',
        inference='DESCRIPTIVE_NULL_DIAGNOSTIC; NO_CAUSAL_OR_NORMAL_INFERENCE',seconds=time.perf_counter()-started)
    write_json(out/'GROUP_PERMUTATION_RECEIPT.json',result)
    return result


def scenario(name,a,labels,groups,B,first_groups):
    out=ROOT/'scenarios'/name;out.mkdir(parents=True,exist_ok=True)
    started=time.perf_counter();paths,g,pathmeta=eligible_paths(a)
    sparse.save_npz(out/'ADJACENCY_CSR.npz',a)
    table(out/'ELIGIBLE_DIRECTED_TWO_PATHS.parquet',dict(a=paths[:,0],b=paths[:,1],c=paths[:,2],all_intermediary_g_ac=g))
    zero_out=out/'requested_sequence_zero'
    _,_,hard_meta=categorical_output(zero_out,labels,groups,paths,g)
    one_out=out/'sequence_one_first_listed_sensitivity'
    raw,partial,first_meta=categorical_output(one_out,labels,first_groups,paths,g)
    overlap,overlap_meta=overlap_output(out,labels,B,paths)
    zero_expected=expected(zero_out,a,labels,groups)
    expectation=expected(one_out,a,labels,first_groups)
    perm=permutation(one_out,paths,g,first_groups)
    result=dict(status='PASS_TECHNOLOGY_LABELLED_CITATION_SENSITIVITY',scenario=name,**pathmeta,
        requested_primary_roles='LITERAL_SEQUENCE_ZERO_IS_NA: no source rows satisfy requested selector',
        first_listed_roles='GF89 raw and partial 1/g_ac using SEPARATE cpc_sequence==1 first-listed technology sensitivity',
        overlap_roles='OVERLAP26 Eq.5 membership-fractional roles on all distinct at-issue sections',
        no_unverified_weight_hybrid=True,sequence_one_raw_role_totals_known=raw.sum(axis=0).tolist(),
        partial_role_totals_known=partial.sum(axis=0).tolist(),overlap_role_totals_known=overlap.sum(axis=0).tolist(),
        primary_unknown_category_nodes=int((~hard_meta['category_valid']).sum()),
        primary_unclassified_paths=int(hard_meta['unclassified_paths'].sum()),
        sequence_one_unknown_category_nodes=int((~first_meta['category_valid']).sum()),
        sequence_one_unclassified_paths=int(first_meta['unclassified_paths'].sum()),
        requested_sequence_zero_expectation=zero_expected['status'],
        overlap_unclassified_paths=int(overlap_meta['unclassified_paths'].sum()),
        expected=expectation['status'],permutation=perm['status'],elapsed_seconds=time.perf_counter()-started,
        interpretation='DIRECTED_CITATION_MEDIATION_ACROSS_TECH_CATEGORIES_PROXY; NO_TRANSACTION_BEHAVIOR_OR_ACTUAL_FLOW_CLAIM',
        direction='as recorded citing->cited' if name.startswith('recorded') else 'reversed cited->citing: knowledge-flow ORIENTATION SENSITIVITY ONLY, not observed flow')
    write_json(out/'SCENARIO_RECEIPT.json',result);log('scenario_complete',**result)
    return paths,g,raw,partial,overlap,result


def main():
    assert json.loads((ROOT/'ORACLE_RECEIPT.json').read_text())['status']=='PASS'
    inputs=fingerprint();write_json(ROOT/'SOURCE_INPUT_HASHES.json',inputs)
    full,cleaned,labels,groups,B,preparation,first_groups=prepare()
    results={}
    for name,a in [('recorded_all_internal',full),('recorded_nonnegative_grant_lag',cleaned),
                   ('reversed_orientation_all_internal',full.T.tocsr()),('reversed_orientation_nonnegative_grant_lag',cleaned.T.tocsr())]:
        results[name]=scenario(name,a,labels,groups,B,first_groups)
    # Reversal must exchange representative/gatekeeper and preserve other roles.
    permutation_roles=[0,2,1,3,4]
    for suffix in ('all_internal','nonnegative_grant_lag'):
        forward=results['recorded_'+suffix];reverse=results['reversed_orientation_'+suffix]
        assert len(forward[0])==len(reverse[0])
        for index in (2,3,4):
            assert np.allclose(forward[index],reverse[index][:,permutation_roles],rtol=0,atol=1e-12)
    changes=[]
    for family in ('recorded','reversed_orientation'):
        old=results[family+'_all_internal'];new=results[family+'_nonnegative_grant_lag']
        for index,measure in ((2,'sequence_one_raw'),(3,'sequence_one_partial'),(4,'overlap_membership_fractional')):
            changed=np.flatnonzero(np.any(np.abs(old[index]-new[index])>1e-13,axis=1))
            for i in changed:
                for j,r in enumerate(ROLES):
                    if abs(old[index][i,j]-new[index][i,j])>1e-13:
                        changes.append(dict(direction=family,entity_index=int(i),patent_id=labels[i],measure=measure,role=r,
                                            all_internal=float(old[index][i,j]),nonnegative_grant_lag=float(new[index][i,j])))
    if changes:table(ROOT/'NEGATIVE_EDGE_EXCLUSION_ROLE_CHANGES.parquet',changes)
    else:table(ROOT/'NEGATIVE_EDGE_EXCLUSION_ROLE_CHANGES.parquet',dict(direction=pa.array([],type=pa.string()),entity_index=pa.array([],type=pa.int32())))
    assert fingerprint()==inputs,'Input or implementation changed during execution'
    receipt=dict(status='PASS_SOURCE_VERIFIED_TECHNOLOGY_BROKERAGE_SENSITIVITIES_ONLY',nodes=303049,
        internal_edges=10580,nonnegative_internal_edges=10579,scenarios=4,
        raw_GF89='PASS_GENERIC_ORACLE_AND_SEQUENCE_ONE_TECH_SENSITIVITY_SOURCE_EQ1_2',partial_GF89='PASS_SOURCE_1_OVER_gac_EQ3_ON_SEQUENCE_ONE_SENSITIVITY',
        requested_sequence_zero_primary='NA_ALL_303049_NODES_NO_MATCHING_RAW_ROWS; NOT_SILENTLY_REPLACED',
        expected_GF89='PASS_SOURCE_TABLES1_3_ON_SEPARATE_SEQUENCE_ONE_KNOWN_CATEGORY_VARIANTS',
        overlap26='PASS_SOURCE_EQ5_BINARY_SECTION_MEMBERSHIP_ROW_NORMALIZED',
        analyst_group_permutations=199,group_permutation_seed=20261203,
        reversal_role_swap_identity='PASS',negative_edge_role_change_rows=len(changes),
        preparation=preparation,source_and_input_hashes_unchanged=True,
        write_scope=str(ROOT),elapsed_seconds=time.perf_counter()-START,
        versions=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__,pyarrow=pa.__version__),
        no_full_F05_pass=True,no_whole_benchmark_pass=True,no_information_flow_inference=True,
        limitations=['technology category labels are explicit sensitivities, not transaction roles',
                     'citation direction preserved; reverse orientation is not observed knowledge flow',
                     'no source variance/z scores/p values or empirical brokerage validation',
                     'missing categories NA, no synthetic group; known-only role sums explicitly labelled',
                     'literal requested sequence-zero technology labels are all NA; separate sequence-one sensitivity is not a substitute PASS',
                     'current CPC and assignee labels are not substituted for at-issue technology labels'])
    write_json(ROOT/'EXECUTION_RECEIPT.json',receipt)
    write_json(ROOT/'STATUS.json',{k:receipt[k] for k in ('status','raw_GF89','partial_GF89','requested_sequence_zero_primary','expected_GF89','overlap26','no_full_F05_pass','no_information_flow_inference')})
    log('complete',**receipt)


if __name__=='__main__':
    try:main()
    except BaseException as exc:
        write_json(ROOT/f'FAILURE_{time.time_ns()}.json',dict(error=repr(exc),traceback=traceback.format_exc()))
        raise
