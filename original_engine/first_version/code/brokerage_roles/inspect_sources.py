"""Local-only extraction and formula-page rendering inside brokerage_roles."""
import hashlib
import json
from pathlib import Path

import fitz

ROOT=Path(__file__).resolve().parent
REGISTRY=ROOT.parent/'literature'/'FORMULA_REGISTRY.json'
SOURCES={'GF89':Path('C:/Users/user/Downloads/270949.pdf'),
         'OVERLAP26':Path('C:/Users/user/Downloads/1-s2.0-S037887332500084X-main.pdf')}


def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def main():
    out=ROOT/'source_evidence';out.mkdir(exist_ok=True)
    registry=json.loads(REGISTRY.read_text(encoding='utf-8'))
    excerpt={k:[r for r in registry.get(k,[]) if r.get('paper_id') in ('GouldFernandez89','Overlap26')]
             for k in ('source_gates','formulas','pdf_file_inventory')}
    (out/'REGISTRY_EXCERPT.json').write_text(json.dumps(excerpt,indent=2)+'\n',encoding='utf-8')
    receipt=[]
    for name,path in SOURCES.items():
        doc=fitz.open(path)
        (out/f'{name}_extracted.txt').write_text('\n'.join(f'===PHYSICAL PDF PAGE {i+1}===\n'+p.get_text() for i,p in enumerate(doc)),encoding='utf-8')
        pages=(9,11,13,14,18,19,23,24,25) if name=='GF89' else (2,5,6)
        for page in pages:doc[page-1].get_pixmap(matrix=fitz.Matrix(1.8,1.8)).save(out/f'{name}_page_{page:02d}.png')
        receipt.append(dict(source=name,path=str(path),sha256=sha(path),pdf_pages=len(doc),rendered_physical_pages=list(pages)))
    result=dict(local_sources=receipt,registry=str(REGISTRY),registry_sha256=sha(REGISTRY),downloads=0)
    (out/'SOURCE_RECEIPT.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result))


if __name__=='__main__':main()
