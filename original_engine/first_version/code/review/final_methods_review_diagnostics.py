"""Restricted final gate: small graphs and saved tables only; no main/raw scan."""
import hashlib,json,math,random,sys
from collections import Counter
from fractions import Fraction as F
from itertools import combinations,product
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
import numpy as np
import pandas as pd
import networkx as nx
HERE=Path(__file__).resolve().parent;REV=HERE.parent;sys.path.insert(0,str(REV))
import normalized_constraint as norm
import weighted_js as wjs
import shce_two_step as shce
import opsahl_native as ops
import bypass_exclusivity as bypass
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
files=[REV/x for x in ['normalized_constraint.py','weighted_js.py','shce_two_step.py','opsahl_native.py','bypass_exclusivity.py',
 'normalized_constraint/ASSIGNEE_NORMALIZED_CONSTRAINT.parquet','weighted_js/WEIGHTED_JS_NODE_LEVEL.parquet',
 'weighted_js/WEIGHTED_FULL_COVARIANCE.csv','weighted_js/WEIGHTED_VARIANCE_ATTRIBUTION.csv',
 'shce/SHCE_SCENARIO_NODE_VALUES.parquet','shce/SHCE_PARAMETER_SENSITIVITY.csv',
 'opsahl/ASSIGNEE_NATIVE_CLOSURE.parquet','bypass/ASSIGNEE_SHORTEST_BYPASS_QUALITY.parquet']]
before={str(p):sha(p) for p in files}
def graph(edges,nodes=()):
    g={i:set() for i in nodes}
    for a,b in edges:g.setdefault(a,set()).add(b);g.setdefault(b,set()).add(a)
    return g
def constraint(g,e):
    if not g[e]:return None
    return float(sum(((F(1,len(g[e]))+sum((F(1,len(g[e])*len(g[q])) for q in g[e] if q!=j and j in g[q]),F(0)))**2 for j in g[e]),F(0)))
boundary=[]
for k in range(1,25):
    clique=graph(combinations(range(k+1),2)); star=graph([(0,i) for i in range(1,k+1)])
    shadow=graph([(0,i) for i in range(1,k+1)]+[(1,i) for i in range(2,k+1)])
    lo,hi=norm.bounds(k)
    boundary.append({'degree':k,'star':constraint(star,0),'clique':constraint(clique,0),'shadow':constraint(shadow,0),
      'published_min':lo,'published_max':hi,'candidate_max_error':abs(max(constraint(clique,0),constraint(shadow,0))-hi)})
def terms_exact(g,e):
    N=list(g[e]);k=len(N)
    if not k:return [None]*7
    def p(a,b):return F(g[a].get(b,0),sum(g[a].values()))
    ps=[p(e,j) for j in N];t=[F(1,k),k*sum(((x-F(1,k))**2 for x in ps),F(0))/k,F(0),F(0),F(0),F(0),F(0)]
    for j,q in product(N,N):
        if j==q:continue
        t[3]+=2*p(e,j)*p(e,q)*p(q,j);t[4]+=(p(e,q)*p(q,j))**2
        for r in N:
            if r in {j,q}:continue
            t[6 if r in g[q] else 5]+=p(e,q)*p(q,j)*p(e,r)*p(r,j)
    return list(map(float,t))
rng=random.Random(20261203);cases=0;maxterm=0;errors=[];bypass_cases=0
nodes=list(range(6));pairs=list(combinations(nodes,2));masks=[0,1,7,31,(1<<15)-1]+[rng.randrange(1<<15) for _ in range(48)]
small_graphs=[]
for mask in masks:
    g=graph([edge for j,edge in enumerate(pairs) if mask&(1<<j)],nodes);small_graphs.append(g)
    W={i:{j:1+((i+1)*(j+1)+mask)%11 for j in g[i]} for i in g}
    for e in g:
        cases+=1;expected=terms_exact(W,e);actual=wjs.decompose(W,e)
        if expected[0] is not None:
            err=max(abs(a-b) for a,b in zip(expected,actual));maxterm=max(maxterm,err)
            if err>1e-12:errors.append(['weightedJS',mask,e,err])
        elif actual!=expected:errors.append(['weightedJS_isolate',mask,e])
        # Independent Floyd-Warshall after ego deletion, not the subject BFS.
        keep=[i for i in nodes if i!=e];pos={v:i for i,v in enumerate(keep)};D=[[0 if a==b else (1 if b in g[a] else 999) for b in keep] for a in keep]
        for h in range(len(keep)):
            for a in range(len(keep)):
                for b in range(len(keep)):D[a][b]=min(D[a][b],D[a][h]+D[h][b])
        hist=Counter()
        for a,b in combinations(g[e],2):
            if b not in g[a]:hist[None if D[pos[a]][pos[b]]==999 else D[pos[a]][pos[b]]]+=1
        score,actual_hist=bypass.score(g,e);bypass_cases+=1
        if hist!=actual_hist:errors.append(['bypass_hist',mask,e])
        for rho in [.25,.5,.75]:
            val=sum(n*(1-rho**(d-1) if d is not None else 1) for d,n in hist.items())
            if abs(val-score[f'PQ_bypass_rho_{rho}'])>1e-12:errors.append(['bypass_quality',mask,e,rho])
ops_cases=0
for mask in range(512):
    es=[edge for j,edge in enumerate(product(range(3),range(3,6))) if mask&(1<<j)]
    L={i:set() for i in range(3)};R={j:set() for j in range(3,6)}
    for a,b in es:L[a].add(b);R[b].add(a)
    for e in L:
        expected=closed=0
        for r,s in combinations(L[e],2):
            for a,b in product(R[r]-{e},R[s]-{e}):
                if a==b:continue
                expected+=1;closed+=bool((L[a]&L[b])-{r,s})
        actual=ops.local(L,R,e);ops_cases+=1
        if (expected,closed)!=(actual['four_paths'],actual['closed_four_paths']):errors.append(['opsahl',mask,e,expected,closed,actual])
gh_cases=0;gh_error=0
for g in small_graphs[:5]+small_graphs[5:13]:
    if not sum(map(len,g.values())):continue
    G=nx.Graph(g);d2={i:sum(nx.shortest_path_length(G,i,j)==2 for j in G if j!=i and nx.has_path(G,i,j)) for i in G}
    pq={i:sum(1/len(g[a]&g[b]) for a,b in combinations(g[i],2) if b not in g[a]) for i in g}
    for delta,gamma,eta in product([.25,.5,.75],[0,.5,1],[0,1]):
        # Source geodesic sum, independently enumerate ordered distance-two endpoints.
        S={i:0. for i in g};H={i:0. for i in g}
        for a,b in product(g,g):
            if a==b or b in g[a]:continue
            mids=g[a]&g[b]
            if not mids:continue
            S[a]+=delta
            for mid in mids:H[mid]+=delta/len(mids)
        factor=1+sum(S.values())/sum(map(len,g.values()));subject=shce.independent_geodesic(g,delta,gamma,eta)
        for i in g:
            gh_cases+=1;expected=len(g[i])+gamma*S[i]+(1-gamma)*H[i]-eta*factor*len(g[i])
            gh_error=max(gh_error,abs(subject[i]-expected),abs(S[i]-delta*d2[i]),abs(H[i]-2*delta*pq[i]))
        if gh_error>1e-10:errors.append(['GH20',gh_error])
binary=pd.read_parquet(REV/'assignee_2016/NODE_LEVEL_METRIC_COMPARISON.parquet').set_index('node_id')
n=pd.read_parquet(REV/'normalized_constraint/ASSIGNEE_NORMALIZED_CONSTRAINT.parquet').set_index('node_id')
valid=n.degree.ge(2);lo=1/n.loc[valid,'degree'];hi=np.array([norm.bounds(int(k))[1] for k in n.loc[valid,'degree']])
normal={'rows':len(n),'raw_isolate_missing':bool(n.loc[n.degree.eq(0),'raw_constraint'].isna().all()),
 'source_boundary_equals1':bool(n.loc[~valid,'normalized_constraint_EB20'].eq(1).all()),
 'max_stored_identity_error':float(abs(n.loc[valid,'normalized_constraint_EB20']-(n.loc[valid,'raw_constraint']-lo)/(hi-lo)).max()),
 'all_bounds_candidate_max_error':max(x['candidate_max_error'] for x in boundary),'normalized_min':float(n.normalized_constraint_EB20.min()),'normalized_max':float(n.normalized_constraint_EB20.max())}
w=pd.read_parquet(REV/'weighted_js/WEIGHTED_JS_NODE_LEVEL.parquet');cols=[f't{i}' for i in range(1,8)]
cov=pd.read_csv(REV/'weighted_js/WEIGHTED_FULL_COVARIANCE.csv');attr=pd.read_csv(REV/'weighted_js/WEIGHTED_VARIANCE_ATTRIBUTION.csv');cv=[]
for label,sub in [('nonisolates',w[w.degree>0]),('degree_ge2',w[w.degree>=2])]:
    mat=sub[cols].to_numpy();C=np.cov(mat,rowvar=False,ddof=0);v=float(np.var(sub.constraint));stored=cov[cov.population.eq(label)].pivot(index='term_a',columns='term_b',values='covariance').loc[cols,cols].to_numpy()
    at=attr[attr.population.eq(label)].set_index('term').loc[cols,'share'].to_numpy()
    cv.append({'population':label,'n':len(sub),'matrix_max_error':float(abs(C-stored).max()),'sum_cov_minus_var':float(C.sum()-v),'attribution_max_error':float(abs(C.sum(axis=0)/v-at).max()),'share_sum':float(at.sum())})
weighted={'rows':len(w),'max_sum_error':float(abs(w.loc[w.degree>0,cols].sum(axis=1)-w.loc[w.degree>0,'constraint']).max()),'covariance_checks':cv,'small_graph_cases':cases,'small_graph_max_term_error':maxterm}
o=pd.read_parquet(REV/'opsahl/ASSIGNEE_NATIVE_CLOSURE.parquet');P=int(o.four_paths.sum());Q=int(o.closed_four_paths.sum())
op={'rows':len(o),'paths':P,'closed':Q,'global_closure':Q/P,'local_ratio_max_error':float(abs(o.native_closure-o.closed_four_paths/o.four_paths.replace(0,np.nan)).max()),'small_center_cases':ops_cases}
b=pd.read_parquet(REV/'bypass/ASSIGNEE_SHORTEST_BYPASS_QUALITY.parquet').set_index('node_id');br=json.loads((REV/'bypass/BYPASS_RECEIPT.json').read_text())
bp={'rows':len(b),'P_sum':int(b.P.sum()),'P_matches_binary':bool(b.P.eq(binary.loc[b.index,'P']).all()),'histogram_sum':sum(br['distance_histogram'].values()),'small_ego_cases':bypass_cases,
 'all_PQ_between0andP':bool(all((b[f'PQ_bypass_rho_{r}'].between(-1e-10,b.P+1e-10)).all() for r in [.25,.5,.75])),
 'rho_order_valid':bool((b['PQ_bypass_rho_0.25']+1e-10>=b['PQ_bypass_rho_0.5']).all() and (b['PQ_bypass_rho_0.5']+1e-10>=b['PQ_bypass_rho_0.75']).all()),
 'zeroP_Q_missing':bool(all(b.loc[b.P.eq(0),f'Q_bypass_rho_{r}'].isna().all() for r in [.25,.5,.75]))}
v=pd.read_parquet(REV/'shce/SHCE_SCENARIO_NODE_VALUES.parquet');grid=pd.read_csv(REV/'shce/SHCE_PARAMETER_SENSITIVITY.csv');g1=v[v.scenario.eq('d0.25_g1.0_e0.0')].set_index('node_id').SHCE
D2=(g1-binary.loc[g1.index,'degree'])/.25;edge2=float(binary.degree.sum());maxerr=0;sumerr=0
for r in grid.itertuples(index=False):
    actual=v[v.scenario.eq(r.scenario)].set_index('node_id').SHCE;ids=actual.index;factor=1+r.delta*D2.sum()/edge2
    expected=binary.loc[ids,'degree']+r.gamma*r.delta*D2.loc[ids]+(1-r.gamma)*2*r.delta*binary.loc[ids,'PQ']-r.eta*factor*binary.loc[ids,'degree']
    maxerr=max(maxerr,float(abs(actual-expected).max()));sumerr=max(sumerr,abs(actual.sum()-(1-r.eta)*(edge2+r.delta*D2.sum())))
gh={'rows':len(v),'scenarios':len(grid),'nodes_per_scenario':sorted(map(int,v.groupby('scenario').size().unique())),
 'saved_utility_identity_max_error':maxerr,'saved_total_utility_identity_max_error':sumerr,
 'D2_inferred_from_gamma1_scenario_integer_error':float(abs(D2-D2.round()).max()),
 'source_fixture_ego_parameter_checks':gh_cases,'source_fixture_max_error':gh_error,
 'scope':'Saved all-scenario identities use D2 inferred from gamma=1; real-network distance-two counts were not independently reconstructed.'}
out={'generated_utc':datetime.now(timezone.utc).isoformat(),'severe_small_graph_mismatches':errors,
 'normalization':normal,'bound_candidate_fixtures':boundary,'weighted_JS':weighted,'SHCE':gh,'Opsahl':op,'bypass':bp,
 'reviewed_hashes_before':before,'reviewed_source_changes':[p for p,h in before.items() if sha(Path(p))!=h],
 'restrictions':['Published binary normalization maximum remains a conjecture; finite checks do not prove it.',
  'Weighted JS is positive undirected count weights with O=1 only.', 'SHCE is uniform b=1, dmax=2, specified parameter grid only.',
  'Opsahl is simple binary paths in assignee primary mode.', 'Bypass is chosen rho distance transform, not common-neighbor base Q or walk multiplicity.']}
(HERE/'final_methods_review_evidence.json').write_text(json.dumps(out,indent=2,allow_nan=False),encoding='utf-8')
print(json.dumps({'mismatches':len(errors),'normalization':normal,'weighted':weighted,'SHCE':gh,'Opsahl':op,'bypass':bp,'changes':out['reviewed_source_changes']},indent=2))
