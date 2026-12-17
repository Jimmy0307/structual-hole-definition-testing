"""Export unambiguous scalar filing dates beside preserved raw date lists."""
import json
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import prepare_inputs as prep


def main():
    total=conflicts=missing=negative=0;changes=[]
    for year in prep.YEARS:
        receipt_path=prep.HERE/'year_receipts'/'APPLICATION'/f'{year}.json'
        receipt=json.loads(receipt_path.read_text())
        universe=pq.ParquetFile(prep.HERE/'universe'/f'year={year}'/'grants.parquet').read(columns=['patent_id','patent_date'])
        for i,item in enumerate(receipt['files']):
            path=prep.HERE/item['path']
            if path.name=='patents.parquet':continue
            table=pq.ParquetFile(path).read()
            if 'filing_date' not in table.column_names:
                lengths=pc.list_value_length(table['filing_date_values'])
                raw=pc.if_else(pc.equal(lengths,1),pc.list_element(table['filing_date_values'],0),None)
                fd=prep.day_array(raw)
                loc=pc.index_in(table['patent_id'],value_set=universe['patent_id'].combine_chunks())
                assert loc.null_count==0
                grant=pc.take(universe['patent_date'],loc)
                gd=pc.cast(grant,pa.int32()).to_numpy()
                known=(fd!=prep.NULL_DAY)&(gd!=prep.NULL_DAY)
                conflict=pc.greater(lengths,1).to_numpy()
                reason=np.full(len(table),'known',dtype=object)
                reason[fd==prep.NULL_DAY]='invalid_or_missing_filing_date'
                raw_blank=pc.fill_null(pc.equal(raw,''),True).to_numpy()
                reason[raw_blank]='missing_filing_date'
                reason[conflict]='conflicting_raw_filing_dates'
                table=table.append_column('filing_date_raw',raw).append_column('filing_date',prep.dates(fd))
                table=table.append_column('grant_date',grant)
                table=table.append_column('grant_minus_filing_days',pa.array(gd.astype(np.int64)-fd.astype(np.int64),mask=~known))
                table=table.append_column('filing_date_missing_reason',pa.array(reason))
                before=item['sha256']
                updated=prep.write_table(table,path);receipt['files'][i]=updated
                changes.append(dict(path=item['path'],previous_sha256=before,final_sha256=updated['sha256']))
            else:
                receipt['files'][i]=dict(path=item['path'],rows=len(table),bytes=path.stat().st_size,sha256=prep.sha(path))
            total+=len(table)
            conflicts+=int(pc.sum(pc.cast(table['filing_date_conflict'],pa.int64())).as_py())
            missing+=table['filing_date'].null_count
            negative+=int(pc.sum(pc.cast(pc.less(table['grant_minus_filing_days'],0),pa.int64())).as_py() or 0)
        receipt['application_date_scalar_export']='Unambiguous filing_date and grant_date exported; original filing_date_values preserved'
        prep.atomic_json(receipt_path,receipt)
        prep.checkpoint('application_dates_exported',year=year,total_rows_so_far=total)
    result=dict(status='PASS_APPLICATION_DATE_EXPORT',rows=total,conflicting_date_pairs=conflicts,
        null_scalar_filing_dates=missing,negative_grant_minus_filing_days=negative,
        source_strings_and_date_lists_preserved=True,changed_partition_hashes=changes,**prep.resources())
    assert total==3247494
    prep.atomic_json(prep.HERE/'APPLICATION_EXPORT_RECEIPT.json',result)
    print(json.dumps({k:v for k,v in result.items() if k!='changed_partition_hashes'}),flush=True)


if __name__=='__main__':main()
