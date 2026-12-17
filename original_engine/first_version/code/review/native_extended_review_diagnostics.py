"""Independent small-graph/source-boundary checks. No raw data scan or main()."""
import hashlib, importlib.util, json, math, random, sys
from fractions import Fraction as F
from itertools import combinations, product
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
import numpy as np
import pandas as pd
HERE=Path(__file__).resolve().parent; REV=HERE.parent
sys.path.insert(0,str(REV))
import native_two_mode as native
import extended_measures as ext
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
registry=json.loads((REV/'literature/FORMULA_REGISTRY.json').read_text(encoding='utf-8'))
ids={'BC18_redundancy_unweighted','BC18_effective_size','BC18_constraint_dyadic','YU17_ISH','BURT15_RSH'}
forms=[x for x in registry['formulas'] if x['formula_id'] in ids]
sources={x['source']['local_path']:x['source']['sha256'] for x in forms}
files=[REV/'native_two_mode.py',REV/'extended_measures.py',REV/'weighted_projection.py',
 REV/'literature/FORMULA_REGISTRY.json',REV/'native_two_mode/ASSIGNEE_NATIVE_NODE_METRICS.parquet',
 REV/'native_two_mode/NATIVE_TWO_MODE_RECEIPT.json',REV/'native_two_mode/NATIVE_VS_BINARY_PROJECTION.csv.gz',
 REV/'extended/ASSIGNEE_ISH_RSH.parquet',REV/'extended/EXTENDED_RECEIPT.json']+[Path(p) for p in sources]
before={str(p):sha(p) for p in files}

def incidence(edges,left=()):
    L={i:set() for i in left};R={}
    for a,b in edges:L.setdefault(a,set()).add(b);R.setdefault(b,set()).add(a)
    return L,R
def native_expected(L,R,e):
    # Rectangular incidence matrix restricted to ego's original columns.
    actors=list(L); cols=sorted(R); B=[[int(p in L[a]) for p in cols] for a in actors]
    ie=actors.index(e); u=[j for j,v in enumerate(B[ie]) if v]
    neigh=[i for i,a in enumerate(actors) if i!=ie and any(B[i][j] for j in u)]
    k=len(neigh);active=sum(sum(B[i][j] for i in range(len(actors)))>1 for j in u)
    red=F(0);csum=F(0)
    for j in neigh:
        overlapping=sum(any(B[j][c] and B[q][c] for c in u) for q in neigh if q!=j)
        red+=F(overlapping,k)
        csum+=F(sum(B[j][c] for c in u),active)**2
    es=F(k)-red
    return dict(same_class_contacts=k,effective_size_native=float(es),redundancy_sum=float(red),
        efficiency_derived=float(es/k) if k else None,constraint_sum_derived=float(csum) if k else None)
def graph(edges,nodes=()):
    g={n:set() for n in nodes}
    for a,b in edges:g.setdefault(a,set()).add(b);g.setdefault(b,set()).add(a)
    return g
def extended_expected(g,e):
    # Fraction arithmetic, ordered source RSH and degree-derived source ISH.
    N=list(g[e]); degree={i:len(g[i]) for i in g}
    def p(a,b):
        return F(degree[a]+degree[b],sum(degree[a]+degree[x] for x in g[a])) if b in g[a] else F(0)
    ordered={}
    for b,a in product(N,N):
        if a==b:continue
        ordered[f'{b}->{a}']=F(0) if a in g[b] else sum((F(1,degree[b]) for q in g[b] if q not in {a,b} and a not in g[q]),F(0))
    rsh=sum(ordered.values(),F(0))/2
    ish=sum(((p(e,j)+sum((p(e,q)*p(q,j) for q in N if q!=j),F(0)))**2 for j in N),F(0)) if N else None
    return dict(ISH=float(ish) if ish is not None else None,RSH=float(rsh),
                normalized=float(rsh/F(len(N)*(len(N)-1),2)) if len(N)>1 else None,
                ordered={k:float(v) for k,v in ordered.items()})
errors=[];native_cases=0
all_edges=list(product(['e','a','b'],['p','q','r']))
for mask in range(512):
    L,R=incidence([edge for j,edge in enumerate(all_edges) if mask&(1<<j)],['e','a','b'])
    for e in L:
        expected=native_expected(L,R,e);native_cases+=1
        for label,actual in [('optimized',native.optimized(L,R,e)),('reference',native.reference(L,R,e))]:
            for key,value in expected.items():
                if (actual[key] is None)!=(value is None) or (value is not None and abs(actual[key]-value)>1e-12):
                    errors.append([mask,e,label,key,actual[key],value])
fixtures={
 'figure3': [('i','x'),('j','x'),('i','y'),('k','y'),('l','y')],
 'two_separate_contacts':[('e','p'),('a','p'),('e','q'),('b','q')],
 'external_alter_tie':[('e','p'),('a','p'),('e','q'),('b','q'),('a','r'),('b','r')],
 'with_pendant':[('e','p'),('a','p'),('e','q'),('b','q'),('e','solo')],
 'three_contacts_one_affiliation':list(product(['e','a','b','c'],['p'])),
 'isolated':[]}
native_fixtures={}
for name,edges in fixtures.items():
    L,R=incidence(edges,['e'] if name!='figure3' else ['i']);e='i' if name=='figure3' else 'e'
    native_fixtures[name]={'edges':edges,'actual':native.optimized(L,R,e),'expected':native_expected(L,R,e)}

rng=random.Random(20261203);nodes=list(range(6));pairs=list(combinations(nodes,2));extended_cases=0;max_ish=max_rsh=0
for mask in [0,1,3,7,31,(1<<15)-1]+[rng.randrange(1<<15) for _ in range(64)]:
    g=graph([p for j,p in enumerate(pairs) if mask&(1<<j)],nodes)
    W={i:{j:float(len(g[i])+len(g[j])) for j in g[i]} for i in g}
    for e in g:
        extended_cases+=1;expected=extended_expected(g,e)
        ish=ext.score_weighted(W,e)['constraint'];rsh=ext.rsh_fast(g,e);ref=ext.rsh_reference(g,e)
        if ish is not None:max_ish=max(max_ish,abs(ish-expected['ISH']))
        max_rsh=max(max_rsh,abs(rsh-expected['RSH']),abs(ref-expected['RSH']))
        if (ish is None)!=(expected['ISH'] is None) or (ish is not None and abs(ish-expected['ISH'])>1e-12) or abs(rsh-expected['RSH'])>1e-12 or abs(ref-expected['RSH'])>1e-12:
            errors.append(['extended',mask,e,expected,ish,rsh,ref])
yu_edges=[(1,4),(1,10),(2,4),(3,4),(4,5),(5,6),(5,10),(6,10),(6,7),(7,8),(7,9)]
yu=graph(yu_edges);printed=[.5041,1,1,.2552,.4956,.5069,.3469,1,1,.5236]
yu_checks=[]
for n,value in enumerate(printed,1):
    expected=extended_expected(yu,n)
    W={i:{j:float(len(yu[i])+len(yu[j])) for j in yu[i]} for i in yu}
    actual=ext.score_weighted(W,n)['constraint']
    yu_checks.append({'node':n,'actual':actual,'independent':expected['ISH'],'paper_4dp':value,'matches_4dp':round(actual,4)==value})
rsh_graphs={'star':graph([(0,1),(0,2),(0,3)]),
 'one_sided_support':graph([(0,1),(0,2),(1,3)]),
 'asymmetric_support':graph([(0,1),(0,2),(1,3),(1,4)]),
 'two_sided_support':graph([(0,1),(0,2),(1,3),(2,4)]),
 'common_competitor':graph([(0,1),(0,2),(1,3),(2,3)]),
 'paper_person1_two_4cliques':graph([(0,1),(0,5)]+list(combinations([1,2,3,4],2))+list(combinations([5,6,7,8],2))),
 'isolate':graph([], [0]),'degree1':graph([(0,1)])}
rsh_fixtures={name:{'reference':extended_expected(g,0),'actual_fast':ext.rsh_fast(g,0),'actual_reference':ext.rsh_reference(g,0)} for name,g in rsh_graphs.items()}
native_data=pd.read_parquet(REV/'native_two_mode/ASSIGNEE_NATIVE_NODE_METRICS.parquet')
extended=pd.read_parquet(REV/'extended/ASSIGNEE_ISH_RSH.parquet')
binary=pd.read_parquet(REV/'assignee_2016/NODE_LEVEL_METRIC_COMPARISON.parquet',columns=['node_id','degree','effective_size','P'])
joined=native_data.merge(binary,on='node_id',validate='one_to_one')
ext_join=extended.merge(binary,on='node_id',validate='one_to_one',suffixes=('','_binary'))
valid=joined.degree.gt(0);ex=ext_join.degree.ge(2)
diff=joined.loc[valid,'effective_size_native']-joined.loc[valid,'effective_size']
outputchecks={'native_rows':len(native_data),'extended_rows':len(extended),
 'native_unique_ids':bool(native_data.node_id.is_unique),'extended_unique_ids':bool(extended.node_id.is_unique),
 'native_degree_matches_binary':bool(joined.same_class_contacts.eq(joined.degree).all()),
 'native_ES_identity_max_error':float(abs(joined.effective_size_native-(joined.same_class_contacts-joined.redundancy_sum)).max()),
 'native_efficiency_identity_max_error':float(abs(joined.loc[valid,'efficiency_derived']-joined.loc[valid,'effective_size_native']/joined.loc[valid,'degree']).max()),
 'native_isolate_ES_zero':bool(joined.loc[~valid,'effective_size_native'].eq(0).all()),
 'native_isolate_derived_constraint_missing':bool(joined.loc[~valid,'constraint_sum_derived'].isna().all()),
 'native_minus_binary_min':float(diff.min()),'native_minus_binary_max':float(diff.max()),
 'native_below_binary_count':int((diff < -1e-10).sum()),'native_above_binary_count':int((diff > 1e-10).sum()),
 'native_binary_equal_count':int((abs(diff)<=1e-10).sum()),
 'native_binary_spearman':float(joined.loc[valid,'effective_size_native'].corr(joined.loc[valid,'effective_size'],method='spearman')),
 'ISH_isolate_missing':bool(ext_join.loc[ext_join.degree.eq(0),'ISH_degree_weighted_constraint'].isna().all()),
 'RSH_raw_min':float(extended.RSH_binary_whole_network.min()),'RSH_raw_max':float(extended.RSH_binary_whole_network.max()),
 'RSH_negative_count':int((extended.RSH_binary_whole_network < -1e-12).sum()),
 'RSH_normalized_min':float(extended.RSH_normalized_by_alter_pairs.min()),'RSH_normalized_max':float(extended.RSH_normalized_by_alter_pairs.max()),
 'RSH_normalized_identity_error':float(abs(ext_join.loc[ex,'RSH_normalized_by_alter_pairs']-ext_join.loc[ex,'RSH_binary_whole_network']/(ext_join.loc[ex,'degree']*(ext_join.loc[ex,'degree']-1)/2)).max()),
 'RSH_above_P_count':int((ext_join.RSH_binary_whole_network>ext_join.P+1e-10).sum()),
 'RSH_low_degree_raw_zero':bool(ext_join.loc[~ex,'RSH_binary_whole_network'].eq(0).all()),
 'RSH_low_degree_normalized_missing':bool(ext_join.loc[~ex,'RSH_normalized_by_alter_pairs'].isna().all()),
 'scope':'All saved rows checked for identities/ranges/joins; real-network measures were not independently recomputed from incidence.'}
# Paper section 4.3 explains weighted global max-strength effects. Construct one.
edges=[('e','p'),('a','p'),('b','p')]+[(a,p) for a in ['a','x'] for p in ['r1','r2','r3']]+[(a,p) for a in ['b','y'] for p in ['s1','s2','s3']]
L,R=incidence(edges);g={a:set().union(*(R[p] for p in L[a]))-{a} for a in L}
W={a:{b:float(len(L[a]&L[b])) for b in g[a]} for a in g}
comparator={'edges':edges,'native_ES':native.optimized(L,R,'e')['effective_size_native'],
 'global_binary_ES':float(len(g['e'])-sum(b in g[a] for a,b in combinations(g['e'],2))*2/len(g['e'])),
 'global_count_weighted_ES':ext.score_weighted(W,'e')['effective_size'],
 'independent_count_weighted_ES':5/3,'meaning':'Native >= global binary is a theorem for this variant, not a replication of the paper weighted-global comparator behavior.'}
evidence={'generated_utc':datetime.now(timezone.utc).isoformat(),
 'source_formulas':forms,'source_PDF_hash_matches':{p:before[p]==v for p,v in sources.items()},
 'source_locators':{'BC18':'PDF pp4-5 Eqs6-8, p8 section4.3; printed14-15,18',
                    'Yu17':'PDF p3 Figure1/Table2/Eqs2-3; p4 and p9 score direction',
                    'Burt15':'PDF pp5-6, printed153-154, main additive RSH and normalization'},
 'native_small_bipartite_cases':native_cases,'native_fixtures':native_fixtures,
 'extended_small_graph_ego_cases':extended_cases,'max_ISH_error':max_ish,'max_RSH_error':max_rsh,
 'mismatches':errors,'Yu17_figure1_edges':yu_edges,'Yu17_table2':yu_checks,
 'RSH_fixtures':rsh_fixtures,'output_checks':outputchecks,'comparator_fixture':comparator,
 'reviewed_file_hashes_before':before,'reviewed_source_changes':[p for p,h in before.items() if sha(Path(p))!=h]}
(HERE/'native_extended_review_evidence.json').write_text(json.dumps(evidence,indent=2,allow_nan=False),encoding='utf-8')
print(json.dumps({'native_cases':native_cases,'extended_cases':extended_cases,'mismatches':len(errors),
                 'Yu17_all_10_rounded_values_match':all(x['matches_4dp'] for x in yu_checks),
                 'output_checks':outputchecks,'comparator':comparator},indent=2))
