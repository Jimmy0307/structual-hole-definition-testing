"""Supplementary read-only checks; writes JSON only beside this script."""
import ast, importlib.util, json, math, os, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
sys.dont_write_bytecode=True
import networkx, pytest
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('independent_baseline_review',HERE/'baseline_adversarial_diagnostics.py')
audit=importlib.util.module_from_spec(spec); spec.loader.exec_module(audit)
BASE=audit.BASE; REV=HERE.parent
env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
         TEMP=str(HERE), TMP=str(HERE))
test_results={}
for label,path in [('baseline',BASE/'tests/test_oracle.py'),('revision_spotcheck_suite',REV/'test_mathematics.py')]:
    command=[sys.executable,'-B','-m','pytest','-q','-p','no:cacheprovider',str(path)]
    run=subprocess.run(command,cwd=HERE,env=env,text=True,capture_output=True,encoding='utf-8',errors='replace')
    test_results[label]={'command':command,'returncode':run.returncode,'stdout':run.stdout,'stderr':run.stderr}
audit.write('pytest_execution_evidence.json',{'versions':{'python':sys.version,'pytest':pytest.__version__,'networkx':networkx.__version__},'runs':test_results})
path=REV/'metrics_v2.py'; revision_hash_before=audit.digest(path)
spec=importlib.util.spec_from_file_location('review_subject_metrics_v2',path)
v2=importlib.util.module_from_spec(spec); spec.loader.exec_module(v2)
nodes=['a','b','c','d','e']; edges=list(audit.combinations(nodes,2))
issues=[]; checked=0; max_diff=0
for mask in sorted(set([0,1,2,3,7,15,31,63,127,255,511,1023]+list(range(0,1024,29)))):
    g=audit.graph_from_edges([e for j,e in enumerate(edges) if mask&(1<<j)],nodes)
    for ego in nodes:
        checked+=1; actual=v2.score(g,ego); ref=audit.reference(g,ego)
        cols={'degree':'degree','P':'P','PQ':'PQ','PQ_exclusive':'PQ_exclusive_indicator','Q':'Q',
              'constraint':'constraint','effective_size':'effective_size','efficiency':'efficiency','closure':'triad_closure'}
        checks=[(key,actual[key],ref[col]) for key,col in cols.items()]
        checks += [(f'js{j}',actual[f'js{j}'],ref['terms'][j-1]) for j in range(1,8)]
        for key,got,expected in checks:
            if got is not None and expected is not None: max_diff=max(max_diff,abs(got-expected))
            if (got is None)!=(expected is None) or (got is not None and not math.isclose(got,expected,abs_tol=1e-12)):
                issues.append({'mask':mask,'ego':ego,'column':key,'got':got,'expected':expected})
f=json.loads((HERE/'formula_diagnostics.json').read_text(encoding='utf-8'))
motifs={}
for name,v in f['two_mode'].items():
    got=v2.native_closure_reference(v['edges']); ref=v['reference']
    motifs[name]={'actual':got,'reference_four_paths':ref['four_paths'],
                 'reference_closed_four_paths':ref['closed_by_six_cycle'],
                 'matches':got['four_paths']==ref['four_paths'] and got['closed_four_paths']==ref['closed_by_six_cycle'] and got['closure']==ref['closure']}
audit.write('revision_v2_spotcheck.json',{'source':str(path),'sha256_before':revision_hash_before,'sha256_after':audit.digest(path),
    'checked_ego_cases':checked,'mismatches':issues,'max_abs_difference':max_diff,'motifs':motifs,
    'O_caveat':'Module explicitly restricted to O_j=1; score has no organization-factor argument; js2/js3 hardcoded 0 is correct for binary uniform ego tie proportions. This is not a weighted/nonunit-O implementation.',
    'scope':'Optional source and small-graph spotcheck only. Full revision all-node output and exhaustive6 receipt not independently audited here.'})
files=['scripts/sh_measures.py','scripts/pilot_2016.py','scripts/measure_pilot_networks.py',
       'scripts/patent_inventory.py','scripts/hash_sources.py','scripts/run_oracle.py','tests/test_oracle.py',
       '01_METHOD_REGISTRY.json','03_SYNTHETIC_ORACLE.md','05_REAL_DATA_PILOT_README.md','06_CURRENT_STATUS_20261203.md']
index={}
for name in files:
    p=BASE/name; text=p.read_text(encoding='utf-8'); lines=text.splitlines()
    entry={'sha256':audit.digest(p),'line_count':len(lines)}
    if name.endswith('.py'):
        entry['functions']=[{'name':n.name,'start':n.lineno,'end':n.end_lineno} for n in ast.walk(ast.parse(text)) if isinstance(n,ast.FunctionDef)]
    if name=='01_METHOD_REGISTRY.json':
        entry['method_lines']=[{'line':i,'text':line.strip()} for i,line in enumerate(lines,1) if any(k in line for k in ['"id"','"status"','"source"'])]
    index[name]=entry
audit.write('source_code_index.json',index)
current=audit.snapshot(); before=json.loads((HERE/'baseline_snapshot_before.json').read_text(encoding='utf-8'))
audit.write('baseline_integrity_final.json',{'generated_utc':datetime.now(timezone.utc).isoformat(),
    'baseline_file_count_before':len(before),'baseline_file_count_after':len(current),
    'changed':[p for p in before if before[p]!=current.get(p)],'added':sorted(set(current)-set(before)),
    'removed':sorted(set(before)-set(current)),'revision_metrics_v2_unchanged_during_spotcheck':audit.digest(path)==revision_hash_before})
print(json.dumps({'pytest':{k:v['returncode'] for k,v in test_results.items()},'revision_ego_cases':checked,'revision_mismatches':len(issues),'baseline_changed':sum(before.get(p)!=current.get(p) for p in set(before)|set(current))}))
