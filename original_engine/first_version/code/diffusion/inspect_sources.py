"""Read local sources; retain extraction/rendering only in this sidecar."""
import hashlib
import json
from pathlib import Path

import fitz

ROOT=Path(__file__).resolve().parent
PDF=Path('C:/Users/user/Downloads/2488388.2488461.pdf')
REGISTRY=ROOT.parent/'literature'/'FORMULA_REGISTRY.json'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def main():
    out=ROOT/'source_evidence';out.mkdir(exist_ok=True)
    data=json.loads(REGISTRY.read_text(encoding='utf-8'))
    excerpt={key:[row for row in data.get(key,[]) if row.get('paper_id')=='LouTang13']
             for key in ('source_gates','formulas','pdf_file_inventory')}
    (out/'REGISTRY_EXCERPT.json').write_text(json.dumps(excerpt,indent=2)+'\n',encoding='utf-8')
    doc=fitz.open(PDF)
    text='\n'.join(f'=== OBSERVED PDF PAGE {i+1} ===\n'+page.get_text() for i,page in enumerate(doc))
    (out/'LouTang13_extracted.txt').write_text(text,encoding='utf-8')
    for page in (4,5,6,7,8):
        doc[page-1].get_pixmap(matrix=fitz.Matrix(1.8,1.8)).save(out/f'page_{page:02d}.png')
    receipt=dict(pdf=str(PDF),pdf_sha256=sha(PDF),pages=len(doc),registry=str(REGISTRY),registry_sha256=sha(REGISTRY),
                 page_locators='observed physical pages only; registry xref-coverage advisory retained; use section/equation anchors',
                 pdf_warnings=fitz.TOOLS.mupdf_warnings(),downloads=0)
    (out/'SOURCE_RECEIPT.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(receipt))


if __name__=='__main__':
    main()
