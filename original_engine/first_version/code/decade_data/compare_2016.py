"""Exact input-pair equality with the preserved 2016 preparation baseline."""
import gzip
import json
from pathlib import Path
import time
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as csv
import pyarrow.parquet as pq
import psutil
import prepare_inputs as prep


def main():
    baseline=prep.ROOT/'data'/'structural_hole_measurement_benchmark_20261202'/'pilot_2016'
    results=[]
    universe=pq.ParquetFile(prep.HERE/'universe'/'year=2016'/'grants.parquet').read(columns=['patent_id'])
    patents=np.asarray(universe['patent_id'].to_numpy(),dtype='S16')
    for layer,filename,expected in [('ASSIGNEE','assignee_incidence_2016.tsv.gz',297978),
                                    ('CPC_CURRENT','cpc_group_incidence_2016.tsv.gz',2578742)]:
        ready=prep.HERE/'year_receipts'/layer/'2016.json'
        while not ready.exists():time.sleep(2)
        receipt=json.loads(ready.read_text())
        tables=[pq.ParquetFile(prep.HERE/item['path']).read(columns=['patent_id','entity_id'])
                for item in receipt['files'] if not item['path'].endswith('patents.parquet')]
        merged=pa.concat_tables(tables)
        entities=np.sort(np.asarray(pc.unique(merged['entity_id']).to_numpy(zero_copy_only=False),dtype='S64'))
        assert pc.max(pc.binary_length(merged['entity_id'])).as_py()<=64
        count=len(entities)
        def codes(table):
            p=np.asarray(table['patent_id'].to_numpy(zero_copy_only=False),dtype='S16')
            e=np.asarray(table['entity_id'].to_numpy(zero_copy_only=False),dtype='S64')
            pi=np.searchsorted(patents,p);ei=np.searchsorted(entities,e)
            assert (pi<len(patents)).all() and (ei<len(entities)).all()
            assert np.array_equal(patents[pi],p) and np.array_equal(entities[ei],e)
            assert pc.max(pc.binary_length(table['patent_id'])).as_py()<=16
            assert pc.max(pc.binary_length(table['entity_id'])).as_py()<=64
            return pi.astype(np.int64)*count+ei
        prepared=np.unique(codes(merged));del merged,tables
        original=np.empty(expected,dtype=np.int64);cursor=0
        path=baseline/filename
        with gzip.open(path,'rb') as stream:
            reader=csv.open_csv(stream,read_options=csv.ReadOptions(block_size=4*1024*1024),
                parse_options=csv.ParseOptions(delimiter='\t'),
                convert_options=csv.ConvertOptions(include_columns=['patent_id','entity_id'],
                    column_types={'patent_id':pa.string(),'entity_id':pa.string()},strings_can_be_null=False,null_values=[]))
            for batch in reader:
                original[cursor:cursor+len(batch)]=codes(batch);cursor+=len(batch)
        assert cursor==expected
        distinct=np.unique(original)
        assert len(prepared)==len(distinct)==expected and np.array_equal(prepared,distinct)
        results.append(dict(layer=layer,status='PASS_EXACT_PAIR_IDENTITY',baseline_path=str(path),
            baseline_sha256=prep.sha(path),baseline_raw_rows=cursor,
            unique_pairs=expected,canonical_2016_universe_nodes=len(patents),
            extra_prepared_pairs=0,missing_prepared_pairs=0,
            identity_definition='Exact (canonical patent_id, canonical entity_id), all cohort rows; no AI subgroup restriction'))
    info=psutil.Process().memory_info()
    output=dict(status='PASS_EXACT_CANONICAL_2016_INCIDENCE_EQUALITY',layers=results,
                peak_process_memory_bytes=int(getattr(info,'peak_wset',info.rss)),metric_execution='NONE')
    prep.atomic_json(prep.HERE/'COHORT_2016_IDENTITY_RECEIPT.json',output)
    print(json.dumps(output),flush=True)


if __name__=='__main__':main()
