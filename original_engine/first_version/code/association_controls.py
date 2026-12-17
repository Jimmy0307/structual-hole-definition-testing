"""Full observed assignee pair diagnostics; all zero pairs implicit."""
import csv,gzip,json,math
from pathlib import Path
from collections import Counter,defaultdict
from itertools import combinations
import pandas as pd
BASE=Path(__file__).parent;OUT=BASE/'controls'
SRC=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')

def main():
    OUT.mkdir(exist_ok=True);by=defaultdict(set)
    with gzip.open(SRC,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):by[r['patent_id']].add(r['entity_id'])
    degree=Counter();pairs=Counter()
    for ns in by.values():
        degree.update(ns);pairs.update(combinations(sorted(ns),2))
    N=303049;rows=[]
    for (a,b),O in sorted(pairs.items()):
        da,db=degree[a],degree[b];E=da*db/N
        rows.append(dict(a=a,b=b,observed=O,N_patents=N,degree_a=da,degree_b=db,expected_independence=E,
                         O_over_E_independence=O/E,association_strength_O_over_da_db=O/(da*db),
                         cosine=O/math.sqrt(da*db),jaccard=O/(da+db-O),
                         inclusion_min_frequency=O/min(da,db),conditional_b_given_a=O/da,conditional_a_given_b=O/db))
    pd.DataFrame(rows).to_parquet(OUT/'ASSIGNEE_PAIR_ASSOCIATION_CONTROLS.parquet',index=False)
    receipt=dict(status='PASS_ALL_OBSERVED_2016_ASSIGNEE_PAIRS',observed_pairs=len(rows),total_entities=len(degree),N_patents=N,
                 covered_patents=len(by),uncovered_patents=N-len(by),implicit_zero_pairs=math.comb(len(degree),2)-len(rows),
                 note='O/E simple independence diagnostic, association_strength=O/(d_a*d_b), so O/E=N*association_strength in same population; zero pairs not materialized. No Burt label, no structural-hole existence test.')
    (OUT/'CONTROL_RECEIPT.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
if __name__=='__main__':main()
