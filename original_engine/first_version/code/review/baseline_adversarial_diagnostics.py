"""Read-only baseline audit. Every write is confined to this script's directory.

Run: python -B baseline_adversarial_diagnostics.py --stage core|raw
Independent expected values do not call baseline functions. Baseline imports are
used only as subjects under test. No baseline main()/run() writer is invoked.
"""
from __future__ import annotations
import argparse, ast, csv, gzip, hashlib, importlib.util, io, json, math
import platform, sys, time, zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from itertools import combinations, product
from pathlib import Path

sys.dont_write_bytecode = True
REVIEW = Path(__file__).resolve().parent
BASE = REVIEW.parents[1]
ROOT = Path('C:/NTUST_PAPER')
RAW = ROOT / 'data/patentsview_20261120'
DATA = ROOT / 'data/structural_hole_measurement_benchmark_20261202/pilot_2016'
sys.path.insert(0, str(BASE / 'scripts'))

def write(name, obj):
    target = REVIEW / name
    assert target.parent == REVIEW and target.suffix == '.json'
    target.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda: f.read(4*1024*1024), b''): h.update(b)
    return h.hexdigest()

def snapshot():
    return {str(p.relative_to(BASE)): {'bytes': p.stat().st_size, 'sha256': digest(p)}
            for p in BASE.rglob('*') if p.is_file() and 'revision_20261203' not in p.relative_to(BASE).parts}

def load_json(name): return json.loads((BASE / 'work' / name).read_text(encoding='utf-8'))

def graph_from_edges(edges, nodes=()):
    g = {n: set() for n in nodes}
    for a,b in edges:
        g.setdefault(a,set()).add(b); g.setdefault(b,set()).add(a)
    return g

def reference(g, ego, O=None):
    """Independent unordered-pair and sparse target-centered reference; J&S Eq 4."""
    ns = sorted(g[ego]); k = len(ns)
    pairs = list(combinations(ns,2)); closed = sum(b in g[a] for a,b in pairs)
    open_pairs = [(a,b) for a,b in pairs if b not in g[a]]
    shares = [1/len(g[a] & g[b]) for a,b in open_pairs]
    out = {'degree': k, 'triad_possible_alter_pairs':len(pairs),
           'triad_closed_alter_pairs':closed, 'triad_open_alter_pairs':len(open_pairs),
           'triad_closure': closed/len(pairs) if pairs else None,
           'triad_open_ratio':len(open_pairs)/len(pairs) if pairs else None,
           'effective_size':k-2*closed/k if k else None,
           'efficiency':1-2*closed/k**2 if k else None,
           'P':len(open_pairs), 'PQ':sum(shares),
           'Q':sum(shares)/len(shares) if shares else None,
           'PQ_exclusive_indicator':sum(s==1 for s in shares)}
    if not k: return {**out, 'constraint':None, 'terms':[None]*7}
    weights = {n:float(O.get(n,1)) if O else 1.0 for n in ns}
    terms = [sum(weights.values())/k**2, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    constraint = 0.0
    for target in ns:
        intermediates = sorted(set(ns) & g[target])
        indirect = [1/(k*len(g[q])) for q in intermediates]
        constraint += weights[target]*(1/k + sum(indirect))**2
        terms[3] += weights[target]*2/k*sum(indirect)
        terms[4] += weights[target]*sum(x*x for x in indirect)
        for (q,x),(r,y) in combinations(list(zip(intermediates,indirect)),2):
            terms[6 if r in g[q] else 5] += 2*weights[target]*x*y
    return {**out, 'constraint':constraint, 'terms':terms}

def simple_four_paths(edges):
    """Canonical unordered endpoints; three distinct left + two distinct right nodes."""
    L=defaultdict(set); R=defaultdict(set)
    for a,b in edges: L[a].add(b); R[b].add(a)
    paths=[]
    for middle in sorted(L):
        for r1,r2 in combinations(sorted(L[middle]),2):
            for a,b in product(sorted(R[r1]-{middle}), sorted(R[r2]-{middle})):
                if a == b: continue
                paths.append({'path':[a,r1,middle,r2,b],
                              'closing_rights':sorted((L[a]&L[b])-{r1,r2})})
    return {'four_paths':len(paths), 'closed_by_six_cycle':sum(bool(p['closing_rights']) for p in paths),
            'closure':sum(bool(p['closing_rights']) for p in paths)/len(paths) if paths else None,
            'paths':paths}

def core():
    before=snapshot(); write('baseline_snapshot_before.json',before)
    import sh_measures as sh
    import measure_pilot_networks as metric
    spec=importlib.util.spec_from_file_location('review_subject_tests',BASE/'tests/test_oracle.py')
    tests=importlib.util.module_from_spec(spec); spec.loader.exec_module(tests)
    def run_tests():
        out=[]
        for name in sorted(vars(tests)):
            if name.startswith('test_'):
                try: getattr(tests,name)(); out.append({'test':name,'status':'PASS'})
                except Exception as e: out.append({'test':name,'status':'FAIL','error':repr(e)})
        return out
    test_runs={'baseline':run_tests()}
    saved_js=tests.johnson_sasson_terms; saved_two=tests.native_two_mode_four_paths
    # Mutations are in-memory test namespace only. They never touch source files.
    tests.johnson_sasson_terms=lambda g,e: {'terms':[sh.burt_constraint(g,e),0,0,0,0,0,0], 'difference':0}
    tests.native_two_mode_four_paths=lambda edges: {'four_paths':1,'closure':0}
    test_runs['wrong_semantic_implementations_in_test_namespace']=run_tests()
    tests.johnson_sasson_terms=saved_js; tests.native_two_mode_four_paths=saved_two
    small={
        'isolated':graph_from_edges([],['e']),
        'one_neighbor':graph_from_edges([('e','a')]),
        'triangle_P0':graph_from_edges([('e','a'),('e','b'),('a','b')]),
        'open_star':graph_from_edges([('e','a'),('e','b')]),
        'closed_ego':graph_from_edges(combinations(['e','a','b','c','d'],2)),
        'shadow':graph_from_edges([('e','a'),('e','b'),('a','s'),('s','b')])}
    boundaries={}
    for name,g in small.items():
        boundaries[name]={'reference':reference(g,'e'), 'actual_score':metric.score_ego(g,'e',500),
                          'actual_pair':sh.pair_opportunity(g,'e')}
    O={'a':0.2,'b':0.8}
    semantics={'O_semantics':'alter organization/concentration, not graph openness',
               'triangle_nonunit_O':{'O':O,'reference':reference(small['triangle_P0'],'e',O),
                                     'actual':sh.johnson_sasson_terms(small['triangle_P0'],'e',O)}}
    motifs={
        'open_simple_P4':[('a','x'),('b','x'),('b','y'),('c','y')],
        'simple_C6':[('a','x'),('b','x'),('b','y'),('c','y'),('c','z'),('a','z')],
        'K2_2':list(product(['a','b'],['x','y'])),
        'K2_3':list(product(['a','b'],['x','y','z'])),
        'baseline_fixture':[('p1','i1'),('p1','i2'),('p2','i1'),('p2','i2'),('p2','i3'),('p3','i2'),('p3','i3')]}
    two={name:{'edges':edges,'actual':sh.native_two_mode_four_paths(edges),
               'reference':simple_four_paths(edges)} for name,edges in motifs.items()}
    exhaustive={'graphs':0,'egos':0,'mismatches':[], 'max_term_error':0.0}
    nodes=['a','b','c','d','e']; all_edges=list(combinations(nodes,2))
    for mask in range(1<<len(all_edges)):
        g=graph_from_edges([e for j,e in enumerate(all_edges) if mask&(1<<j)],nodes)
        exhaustive['graphs']+=1
        for ego in nodes:
            exhaustive['egos']+=1; expected=reference(g,ego)
            actual=metric.score_ego(g,ego,500)
            for key,val in expected.items():
                if key == 'terms':
                    got=sh.johnson_sasson_terms(g,ego)['terms']
                    for j,(a,b) in enumerate(zip(got,val)):
                        if a is not None and b is not None:
                            exhaustive['max_term_error']=max(exhaustive['max_term_error'],abs(a-b))
                        if (a is None)!=(b is None) or (a is not None and not math.isclose(a,b,abs_tol=1e-12)):
                            exhaustive['mismatches'].append([mask,ego,'term',j,a,b])
                elif (actual[key] is None)!=(val is None) or (val is not None and not math.isclose(float(actual[key]),val,abs_tol=1e-12)):
                    exhaustive['mismatches'].append([mask,ego,key,actual[key],val])
    write('formula_diagnostics.json',{'test_runs':test_runs,'boundaries':boundaries,
                                    'johnson_sasson':semantics,'two_mode':two,'exhaustive_five_nodes':exhaustive})
    print('formula diagnostics complete',flush=True)
    pilot=load_json('pilot_2016_results.json'); layers={}; assignee_graph=None
    for layer in ['assignee','cpc_group']:
        path=DATA/f'{layer}_incidence_2016.tsv.gz'
        by_patent=defaultdict(set); populations={}; row_count=0; repeats=0; mixed=0
        with gzip.open(path,'rt',newline='',encoding='utf-8') as f:
            for r in csv.DictReader(f,delimiter='\t'):
                row_count+=1; pid=r['patent_id']; ent=r['entity_id']
                repeats += ent in by_patent[pid]; by_patent[pid].add(ent)
                mixed += pid in populations and populations[pid]!=r['population']
                populations[pid]=r['population']
        counts=Counter(); ai_nodes=set(); ai_patents=set(); pair_counts=Counter(); graph=defaultdict(set)
        for pid,entities in by_patent.items():
            counts.update(entities)
            if populations[pid]=='AI_DECISION': ai_nodes.update(entities); ai_patents.add(pid)
            for e in entities:
                if layer=='assignee': graph[e].update(entities-{e})
            if layer=='assignee': pair_counts.update(combinations(sorted(entities),2))
        all_top=pilot['layers'][layer]['top_pairs_OE']; top_checks=[]
        # Recount only recorded CPC pairs; avoid full CPC projection.
        selected_pairs={(r['entity_a'],r['entity_b']) for r in all_top}
        if layer=='cpc_group':
            index=defaultdict(set)
            for a,b in selected_pairs: index[a].add(b)
            for ents in by_patent.values():
                for a in ents & index.keys():
                    for b in ents & index[a]: pair_counts[a,b]+=1
        for r in all_top:
            a,b=r['entity_a'],r['entity_b']; obs=pair_counts[a,b]
            expected=counts[a]*counts[b]/pilot['selected_utility_grants']
            top_checks.append({'a':a,'b':b,'observed':obs,'E':expected,
                'matches': obs==r['O'] and math.isclose(expected,r['E_independence'],abs_tol=1e-12)
                 and math.isclose(obs/expected,r['O_over_E_independence'],abs_tol=1e-12)})
        summary={'path':str(path),'sha256':digest(path),'rows':row_count,
                 'patents_with_entity':len(by_patent),'unique_entities':len(counts),
                 'AI_patents_with_entity':len(ai_patents),'AI_entities':len(ai_nodes),
                 'AI_incidence_rows':sum(len(by_patent[p]) for p in ai_patents),
                 'duplicate_patent_entity_rows':repeats,'mixed_population_rows':mixed,
                 'top_OE_checks':top_checks}
        if layer=='assignee':
            assignee_graph=dict(graph); summary.update({'nodes':len(graph),
                'edges':sum(map(len,graph.values()))//2,
                'degree_histogram':dict(sorted(Counter(map(len,graph.values())).items())),
                'ai_nodes':sorted(ai_nodes)})
        else:
            summary['AI_prefix_matching_group_counts']=dict(Counter(e for pid in ai_patents for e in by_patent[pid]
                                                     if e.startswith(('G06N','G06V','G06F18','G10L'))))
            summary['AI_patent_ids']=sorted(ai_patents)
        layers[layer]=summary
        print(f'{layer} incidence complete: {row_count} rows',flush=True)
    with gzip.open(BASE/'work/pilot_2016_assignee_metrics.csv.gz','rt',newline='',encoding='utf-8') as f:
        rows=list(csv.DictReader(f))
    g=assignee_graph; errors=[]; status=Counter(); max_errors=defaultdict(float)
    deg_hist=Counter(); p0=0; js_nonnull=0; isolated_examples=[]; js_error=0
    expected_targets=sorted(g,key=lambda n:(-len(g[n]),n))[:1000]
    got_targets=[r['entity_id'] for r in rows if r['population'].startswith('ALL_UTILITY')]
    for r in rows:
        ego=r['entity_id']; ref=reference(g,ego); deg_hist[int(r['degree'])]+=1
        status.update([f'{k}::{r[k]}' for k in ['metric_status','js_status','pair_metric_status']])
        p0 += r['P']=='0'
        if r['js_sum_constraint_difference']:
            js_nonnull+=1; js_error=max(js_error,abs(float(r['js_sum_constraint_difference'])))
        if len(g[ego])==0 and len(isolated_examples)<3: isolated_examples.append(r)
        for key,val in ref.items():
            if key=='terms':
                names=['js_term_1_inverse_degree','js_term_2_tie_heterogeneity','js_term_3_covariance',
                       'js_term_4_balanced_triadic','js_term_5_indirect_triadic','js_term_6_shadow_ego','js_term_7_quadriad']
                checks=list(zip(names,val))
            else: checks=[(key,val)]
            for col,exp in checks:
                got=float(r[col]) if r[col] else None
                if got is not None and exp is not None: max_errors[col]=max(max_errors[col],abs(got-exp))
                if (got is None)!=(exp is None) or (got is not None and not math.isclose(got,exp,abs_tol=1e-12)):
                    errors.append({'entity':ego,'column':col,'actual':got,'expected':exp})
    metrics={'rows':len(rows),'unique_entities':len({r['entity_id'] for r in rows}),
        'population_counts':dict(Counter(r['population'] for r in rows)),
        'duplicate_entity_across_populations':len(rows)-len({r['entity_id'] for r in rows}),
        'degree_histogram':dict(sorted(deg_hist.items())), 'zero_degree_rows':deg_hist[0],
        'one_degree_rows':deg_hist[1],'P0_rows':p0,'js_nonnull_rows':js_nonnull,
        'max_recorded_js_sum_error':js_error,'status_counts':dict(status),
        'isolated_examples':isolated_examples,'numeric_mismatches':errors,
        'max_independent_numeric_errors':dict(max_errors),
        'top1000_selection_matches':expected_targets==got_targets,
        'ai_entity_selection_matches':set(layers['assignee']['ai_nodes'])=={r['entity_id'] for r in rows if r['population']=='AI_DECISION_ALL_NODES'}}
    write('incidence_metrics_diagnostics.json',{'layers':layers,'metrics':metrics})
    # Direct test: citation_inventory does not inspect its dates argument.
    import pilot_2016 as pilot_module
    class DateAccessMustFail(dict):
        def __getitem__(self,key): raise AssertionError('dates accessed')
        def get(self,*args): raise AssertionError('dates accessed')
    fake='patent_id\tcitation_patent_id\tcitation_category\nA\tB\tx\nA\tC\tx\n'
    class Closer:
        def close(self): pass
    old=pilot_module.rows_from_zip
    pilot_module.rows_from_zip=lambda path:(Closer(),csv.DictReader(io.StringIO(fake),delimiter='\t'))
    try: lag=pilot_module.citation_inventory({'A','B'},DateAccessMustFail())
    finally: pilot_module.rows_from_zip=old
    write('citation_lag_contract_diagnostic.json',{'input_citations':fake,'dates_raise_on_access':True,
         'actual':lag,'lag_value_or_distribution_output':False,
         'function_source':str(BASE/'scripts/pilot_2016.py')})
    after=snapshot()
    write('baseline_integrity_core.json',{'before_count':len(before),'after_count':len(after),
         'changed':[p for p in before if before[p]!=after.get(p)],
         'added':sorted(set(after)-set(before)), 'removed':sorted(set(before)-set(after)),
         'python':sys.version,'platform':platform.platform(),'generated_utc':datetime.now(timezone.utc).isoformat()})
    print('core complete',flush=True)

def zip_rows(name):
    with zipfile.ZipFile(RAW/name) as z:
        member=next(n for n in z.namelist() if n.endswith('.tsv'))
        with z.open(member) as f:
            yield from csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig',newline=''),delimiter='\t')

def raw():
    start=time.time(); inv=load_json('patent_inventory.json'); counts=Counter(); rawcounts=Counter()
    dates={}; selected=set(); min_date='9999'; max_date=''; total=0; by_type=Counter()
    for r in zip_rows('g_patent.tsv.zip'):
        total+=1; d=r['patent_date']; by_type[r['patent_type']]+=1
        min_date=min(min_date,d); max_date=max(max_date,d)
        if r['patent_type']=='utility':
            rawcounts[d[:4]]+=1
            if r['withdrawn']!='1':
                counts[d[:4]]+=1
                if d[:4]=='2016': selected.add(r['patent_id'])
        dates[r['patent_id']]=d
    grant={'total_rows':total,'by_type':dict(by_type),'min_date':min_date,'max_date':max_date,
           'utility_by_year':dict(sorted(rawcounts.items())), 'utility_nonwithdrawn_by_year':dict(sorted(counts.items())),
           'primary_raw_2016_2025':sum(rawcounts[str(y)] for y in range(2016,2026)),
           'primary_nonwithdrawn_2016_2025':sum(counts[str(y)] for y in range(2016,2026)),
           'all_year_counts_match_inventory':dict(rawcounts)==inv['grant_inventory']['utility_by_year'] and dict(counts)==inv['grant_inventory']['utility_nonwithdrawn_by_year']}
    write('raw_grant_diagnostics.json',grant); print('raw grant recount complete',flush=True)
    manifest=load_json('source_manifest.json'); checks=[]
    for rec in manifest['records']:
        p=Path(rec['local_path'])
        if p.exists():
            h=digest(p)
            with zipfile.ZipFile(p) as z:
                members=[{'name':i.filename,'date_time':i.date_time,'bytes':i.file_size,'CRC':i.CRC} for i in z.infolist()]
            checks.append({'name':p.name,'sha256':h,'hash_matches':h==rec['sha256'],
                           'bytes':p.stat().st_size,'bytes_match':p.stat().st_size==rec['bytes'],'zip_members':members})
        else: checks.append({'name':p.name,'exists':False})
    write('archive_hash_diagnostics.json',{'checks':checks,'note':'Local hash agreement proves identity with recorded local bytes, not official release provenance.'})
    evidence=json.loads((REVIEW/'incidence_metrics_diagnostics.json').read_text(encoding='utf-8'))
    ai=set(evidence['layers']['cpc_group']['AI_patent_ids'])
    at_issue=defaultdict(set); current=defaultdict(set); prefix=('G06N','G06V','G06F18','G10L')
    action_after_grant=0; examples=[]; at_issue_rows=0
    for r in zip_rows('g_cpc_at_issue.tsv.zip'):
        pid=r['patent_id']
        if pid not in ai: continue
        at_issue_rows+=1; at_issue[pid].add(r['cpc_group'])
        action=r.get('cpc_action_date','')
        if action and action > dates[pid]:
            action_after_grant+=1
            if len(examples)<8: examples.append({'patent_id':pid,'grant':dates[pid],'action':action,'group':r['cpc_group']})
    with gzip.open(DATA/'cpc_group_incidence_2016.tsv.gz','rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):
            if r['patent_id'] in ai: current[r['patent_id']].add(r['entity_id'])
    current_matches={p:sorted(x for x in current[p] if x.startswith(prefix)) for p in ai}
    issue_matches={p:sorted(x for x in at_issue[p] if x.startswith(prefix)) for p in ai}
    lost=sorted(p for p in ai if not issue_matches[p]); details=[]
    for p in lost[:15]: details.append({'patent_id':p,'grant_date':dates[p],
                                     'current_AI_groups':current_matches[p],
                                     'at_issue_groups':sorted(at_issue[p])})
    write('temporal_cpc_diagnostics.json',{'pilot_AI_patents':len(ai),'at_issue_rows':at_issue_rows,
          'at_issue_patents_found':len(at_issue),'AI_patents_retaining_prefix_at_issue':len(ai)-len(lost),
          'AI_patents_without_strict_prefix_at_issue':len(lost),'lost_patent_ids':lost,'examples':details,
          'at_issue_rows_action_after_grant':action_after_grant,'late_action_examples':examples,
          'current_prefix_patent_counts':dict(Counter(pref for p in ai for pref in prefix if any(x.startswith(pref) for x in current[p]))),
          'interpretation':'Diagnostic reclassifies the existing 216 only, not all-2016 at-issue AI prevalence.'})
    print('at-issue temporal contrast complete',flush=True)
    # Stream complete citation archive; calculate grant-date differences independently.
    stats=Counter(); lag_min=None; lag_max=None; sample=[]; known_same=0; same_lags=Counter()
    for r in zip_rows('g_us_patent_citation.tsv.zip'):
        pid=r['patent_id']
        if pid not in selected: continue
        stats['citation_rows_from_2016_utility']+=1; target=r['citation_patent_id']
        if target in selected: stats['same_year_selected_targets']+=1
        d=dates.get(target)
        if not d: stats['target_missing_full_grant_table']+=1; continue
        delta=(date.fromisoformat(dates[pid])-date.fromisoformat(d)).days
        stats['lag_calculable_from_full_grant_table']+=1
        if delta<0: stats['negative_grant_lag']+=1
        lag_min=delta if lag_min is None else min(lag_min,delta)
        lag_max=delta if lag_max is None else max(lag_max,delta)
        if target in selected: known_same+=1; same_lags[delta]+=1
        if len(sample)<12: sample.append({'citing':pid,'cited':target,'citing_grant':dates[pid],
                    'cited_grant':d,'grant_lag_days':delta,'citation_date_field':r.get('citation_date')})
    write('raw_citation_diagnostics.json',{'counts':dict(stats),'grant_lag_min_days':lag_min,
          'grant_lag_max_days':lag_max,'same_year_lag_histogram_days':dict(sorted(same_lags.items())),
          'examples':sample,'elapsed_seconds_entire_raw_stage':time.time()-start})
    print('raw citation recount complete',flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--stage',choices=['core','raw'],required=True)
    args=parser.parse_args()
    (core if args.stage=='core' else raw)()
