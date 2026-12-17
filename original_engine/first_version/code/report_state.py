"""Evidence-linked status and artifact ledger, without promoting pending stages."""
import csv,hashlib,json,platform,sys
from pathlib import Path
from datetime import datetime,timezone

BASE=Path(__file__).parent
FAMILIES={
'F01':('Classical Burt','PASS_PARTIAL','assignee exact binary/count/fractional; hierarchy source gate and other layers outstanding'),
'F02':('Constraint diagnostics','PASS_PARTIAL','binary and count-weighted O=1 seven-term covariance; EB2020 binary normalization with explicit conjectured bound and N0/1 convention; other layers outstanding'),
'F03':('Extended SH: ISH/RSH','PASS_PARTIAL','all2016assignee source-checked ISH and binary sociocentric RSH; independent source Table2 ISH reproduced; second-type and valued variants outstanding'),
'F04':('P/Q/PQ exclusivity','PASS_PARTIAL','assignee and163939CPCgroup all-node exact; assignee shortest-bypass3rho; walk-discounted and other layers pending'),
'F05':('Brokerage roles','PASS_PARTIAL','source-verified directed technology-label and overlap sensitivities; sequence-zero default allNA and sequence-one separate; no transaction behavior inference'),
'F06':('Centrality/global brokerage','PASS_PARTIAL','assignee exact raw BC/ego BC/articulation/bridges; other layers outstanding'),
'F07':('Information diffusion HIS/MaxD','PASS_PARTIAL','HIS exact-subset objective on assignee LCC3073 with9partition scenarios; restricted MaxD objective oracle; source Algorithm2 gaps retained'),
'F08':('Community HAM/SHII','PASS_PARTIAL','HAM continuous objective assignee LCC3073 m2/4/8 converged; Kmeans/SHII and original-result reproduction pending'),
'F09':('Economic utility SHCE','PASS_PARTIAL','allassignee exact dmax2 45scenario grid, uncalibrated; longer-distance and economic calibration pending'),
'F10':('Native two-mode','PASS_PARTIAL','allassignee BC18 Eq6/7 and explicitderivedEq8sum; corrected native Opsahl exact closure; other modes/layers and weighted native pending'),
'F11':('Overlapping membership','PASS_PARTIAL','allassignee rowstochastic CPCsubclass exposure B, ABcomposition, heterogeneity; fractional roles/augmented ties pending'),
'F12':('Controls/comparison diagnostics','PASS_PARTIAL','degree/strength/clustering/OE available; full metric inventory outstanding')}

def main():
    stamp=datetime.now(timezone.utc).isoformat()
    with (BASE/'METHOD_APPLICABILITY_MATRIX.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=['family','name','status','scope_and_remaining']);w.writeheader()
        for key,(name,status,scope) in FAMILIES.items():w.writerow(dict(family=key,name=name,status=status,scope_and_remaining=scope))
    entries=[]
    for p in sorted(BASE.rglob('*')):
        if not p.is_file() or p.name=='ARTIFACT_MANIFEST.json' or '__pycache__' in p.parts or '.pytest_cache' in p.parts:continue
        with p.open('rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest()
        entries.append(dict(path=str(p.relative_to(BASE)),bytes=p.stat().st_size,sha256=h))
    (BASE/'ARTIFACT_MANIFEST.json').write_text(json.dumps(dict(generated_utc=stamp,entries=entries,python=platform.python_version()),indent=2))
    print(json.dumps(dict(artifacts=len(entries),manifest=str(BASE/'ARTIFACT_MANIFEST.json'))))

if __name__=='__main__':main()
