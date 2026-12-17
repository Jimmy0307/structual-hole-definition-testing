"""Sparse identity review on independent small graphs; never runs main/job."""
import hashlib,json,random,sys
from datetime import datetime,timezone
from itertools import combinations
from pathlib import Path
sys.dont_write_bytecode=True
import numpy as np
from scipy import sparse
HERE=Path(__file__).resolve().parent;REV=HERE.parent;sys.path.insert(0,str(REV))
import cpc_pair_quality as subject
path=REV/'cpc_pair_quality.py'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
before=sha(path)
def expected(g):
    n=len(g);pq=np.zeros(n);ex=np.zeros(n);P=np.zeros(n,dtype=int)
    for ego in g:
        for a,b in combinations(g[ego],2):
            if b in g[a]:continue
            c=sum(a in g[x] and b in g[x] for x in g)
            P[ego]+=1;pq[ego]+=1/c;ex[ego]+=(c==1)
    distance2_pairs=sum(b not in g[a] and bool(g[a]&g[b]) for a,b in combinations(g,2))
    return pq,ex,P,distance2_pairs
def build(n,edges):
    g={i:set() for i in range(n)}
    for a,b in edges:g[a].add(b);g[b].add(a)
    return g
fixtures={
 'edgeless':build(7,[]),'single_edge':build(7,[(0,1)]),
 'clique':build(7,combinations(range(7),2)),
 'star':build(7,[(0,j) for j in range(1,7)]),
 'cycle4_plus_isolates':build(7,[(0,1),(1,2),(2,3),(3,0)]),
 'K2_3_plus_isolates':build(7,[(a,b) for a in [0,1] for b in [2,3,4]]),
 'triangle_tail':build(7,[(0,1),(1,2),(0,2),(2,3),(3,4)]),
 'external_competitor':build(7,[(0,1),(0,2),(1,3),(2,3)]),
 'two_cliques_bridge':build(7,list(combinations([0,1,2],2))+list(combinations([3,4,5],2))+[(2,3)])}
rng=random.Random(20261203)
for no in range(64):
    n=7+no%5;prob=.03+.94*(no/63)
    fixtures[f'random_{no}']=build(n,[e for e in combinations(range(n),2) if rng.random()<prob])
maxerr=0;errors=[];cases=0;checks=[]
for name,g in fixtures.items():
    n=len(g);rr=[];cc=[]
    for i in g:
        for j in g[i]:rr.append(i);cc.append(j)
    A=sparse.csr_matrix((np.ones(len(rr),dtype=np.int32),(rr,cc)),shape=(n,n))
    refpq,refex,P,d2=expected(g)
    orders=[list(range(n)),list(reversed(range(n))),rng.sample(list(range(n)),n)]
    for order in orders:
        for batch in [1,3,16]:
            pq=np.zeros(n);ex=np.zeros(n)
            for start in range(0,n,batch):
                p,e=subject.contribution(A,np.asarray(order[start:start+batch],dtype=np.int64));pq+=p;ex+=e
            err=float(abs(pq-refpq).max());maxerr=max(maxerr,err);cases+=n
            if err>1e-12 or not np.array_equal(ex,refex):errors.append({'graph':name,'batch':batch,'order':order,'PQ_error':err,'exclusive_error':float(abs(ex-refex).max())})
            if abs(pq.sum()-d2)>1e-12:errors.append({'graph':name,'global_distance2_identity_error':float(pq.sum()-d2)})
    if not name.startswith('random_'):checks.append({'graph':name,'P':P.tolist(),'PQ':refpq.tolist(),'exclusive':refex.tolist(),'distance2_unordered_pairs':int(d2)})
evidence={'generated_utc':datetime.now(timezone.utc).isoformat(),'gate':'PASS_RESTRICTED_SPARSE_IDENTITY' if not errors else 'FAIL',
 'source':str(path),'sha256_before':before,'sha256_after':sha(path),
 'assumptions':['A symmetric','A binary 0/1','A diagonal zero','endpoint batches cover every row exactly once','counts evaluated on whole graph'],
 'algebra':{'C_ab':'sum_i A_ai A_bi = whole-network common-neighbor count',
 'mask':'C - C.multiply(Arows) removes direct edges only because A is binary; explicit global-row diagonal removal excludes a=b',
 'PQ_i':'one half sum_a sum_b A_ai A_bi I(a!=b,A_ab=0,C_ab>0)/C_ab',
 'exclusive_i':'same sum replacing 1/C_ab by I(C_ab=1)',
 'global_identity':'sum_i PQ_i = number of unordered endpoint pairs at distance exactly two',
 'checkpoint_note':'Partial endpoint batches can have half-integer exclusive contributions; no integer requirement until all endpoint rows are covered.',
 'integer_safety':'For simple binary n-node graph, every C_ab <= n, so n=163939 cannot overflow int32 common-neighbor counts.'},
 'independent_graphs':len(fixtures),'graph_batch_order_configurations':len(fixtures)*9,
 'ego_checks':cases,'max_PQ_error':maxerr,'mismatches':errors,'analytic_fixtures':checks,
 'scope':'No live CPC adjacency, checkpoint payload or running output was loaded; no main/profile/oracle writer invoked. Small CSR graphs only.'}
(HERE/'cpc_pair_quality_review_evidence.json').write_text(json.dumps(evidence,indent=2,allow_nan=False),encoding='utf-8')
print(json.dumps({k:evidence[k] for k in ['gate','independent_graphs','graph_batch_order_configurations','ego_checks','max_PQ_error','mismatches','sha256_before','sha256_after']},indent=2))
