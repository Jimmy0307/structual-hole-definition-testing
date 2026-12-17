"""Chunked audited grant index; retains original IDs, no inference from titles."""
import hashlib,io,json,time,zipfile
from pathlib import Path
from collections import Counter
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

BASE=Path(__file__).parent
OUT=BASE/'data_index'
SRC=Path(r'C:\NTUST_PAPER\data\patentsview_20261120\g_patent.tsv.zip')

def main():
    OUT.mkdir(exist_ok=True);start=time.time();counts=Counter();total=0;writer=None;duplicates=0;ids=set()
    target=OUT/'GRANT_INDEX.parquet'
    with zipfile.ZipFile(SRC) as z:
        member=next(n for n in z.namelist() if n.endswith('.tsv'))
        with z.open(member) as f:
            for chunk in pd.read_csv(f,sep='\t',usecols=['patent_id','patent_type','patent_date','withdrawn'],dtype=str,keep_default_na=False,chunksize=250000):
                chunk['year']=chunk.patent_date.str[:4]
                chunk['primary']=(chunk.patent_type.eq('utility') & chunk.withdrawn.eq('0') & chunk.year.between('2016','2025'))
                chunk['is_2016']=chunk.primary & chunk.year.eq('2016')
                for group,n in chunk.groupby(['year','patent_type','withdrawn'],dropna=False).size().items():counts[group]+=int(n)
                for ident in chunk.patent_id:
                    if ident in ids:duplicates+=1
                    ids.add(ident)
                table=pa.Table.from_pandas(chunk,preserve_index=False)
                if writer is None:writer=pq.ParquetWriter(target,table.schema,compression='zstd')
                writer.write_table(table);total+=len(chunk)
    if writer:writer.close()
    rows=[dict(year=y,patent_type=t,withdrawn=w,rows=n) for (y,t,w),n in sorted(counts.items())]
    pd.DataFrame(rows).to_csv(OUT/'GRANT_PARTITION_COUNTS.csv',index=False)
    primary=sum(n for (y,t,w),n in counts.items() if '2016'<=y<='2025' and t=='utility' and w=='0')
    result=dict(status='PASS_FULL_GRANT_TABLE_INDEX',rows=total,unique_ids=len(ids),duplicate_ids=duplicates,
                primary_nonwithdrawn_utility_2016_2025=primary,year_2016=counts['2016','utility','0'],
                elapsed_seconds=time.time()-start,source=str(SRC),source_release='UNVERIFIED_LOCAL_SNAPSHOT_LABEL_20261120',
                output=str(target),sha256=hashlib.file_digest(target.open('rb'),'sha256').hexdigest())
    (OUT/'GRANT_INDEX_RECEIPT.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)

if __name__=='__main__':main()
