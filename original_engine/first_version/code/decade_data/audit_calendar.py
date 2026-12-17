"""Independent ISO-calendar audit of persisted dates, using Python's calendar parser."""
from collections import Counter
from datetime import date
import json
from pathlib import Path
import pyarrow.compute as pc
import pyarrow.parquet as pq
import prepare_inputs as prep


def run():
    fields={'CPC_AT_ISSUE':['cpc_action_date','cpc_version_indicator'], 'APPLICATION':['filing_date']}
    summaries=[]
    for layer,columns in fields.items():
        distinct={field:set() for field in columns}
        paths=sorted((prep.HERE/'raw_attributes'/layer).rglob('part-*.parquet'))
        for path in paths:
            table=pq.ParquetFile(path).read(columns=columns)
            for field in columns:distinct[field].update(pc.unique(table[field]).to_pylist())
        invalid={}
        for field,values in distinct.items():
            bad=[]
            for value in values:
                if not value:continue
                try:
                    parsed=date.fromisoformat(value)
                    if parsed.isoformat()!=value:bad.append(value)
                except ValueError:bad.append(value)
            invalid[field]=set(bad)
        by_year={str(y):Counter() for y in prep.YEARS}
        for path in paths:
            table=pq.ParquetFile(path).read(columns=columns+[f+'_parsed' for f in columns])
            year=path.parent.name.removeprefix('year=')
            for field in columns:
                raw=table[field];parsed=table[field+'_parsed']
                # Independent date.fromisoformat rejects impossible month/day pairs.
                blank=pc.equal(raw,'')
                invalid_mask=pc.is_in(raw,value_set=prep.pa.array(sorted(invalid[field]),type=prep.pa.string()))
                must_null=pc.or_(blank,invalid_mask)
                bad_nonnull=pc.and_(must_null,pc.is_valid(parsed))
                null_on_valid=pc.and_(pc.invert(must_null),pc.is_null(parsed))
                by_year[year][field+'::invalid_nonblank_rows']+=int(pc.sum(pc.cast(invalid_mask,prep.pa.int64())).as_py())
                by_year[year][field+'::invalid_or_blank_but_parsed_rows']+=int(pc.sum(pc.cast(bad_nonnull,prep.pa.int64())).as_py())
                by_year[year][field+'::valid_but_null_rows']+=int(pc.sum(pc.cast(null_on_valid,prep.pa.int64())).as_py())
        summaries.append(dict(layer=layer,unique_raw_dates={f:len(v) for f,v in distinct.items()},
            invalid_raw_date_values={f:sorted(v) for f,v in invalid.items()},by_year={y:dict(c) for y,c in by_year.items()}))
        prep.checkpoint('independent_calendar_audited',layer=layer)
    errors=sum(v for s in summaries for stats in s['by_year'].values() for k,v in stats.items()
               if k.endswith('::invalid_or_blank_but_parsed_rows') or k.endswith('::valid_but_null_rows'))
    result=dict(status='PASS_INDEPENDENT_ISO_CALENDAR_AUDIT' if errors==0 else 'FAIL_PARSED_DATE_DISAGREEMENT',
                discrepancies=errors,layers=summaries,raw_dates_never_repaired=True)
    prep.atomic_json(prep.HERE/'CALENDAR_AUDIT_RECEIPT.json',result)
    print(json.dumps(result),flush=True)
    assert errors==0,'Persisted parsed dates disagree with independent calendar validity; preserve evidence before correction'
    return result


if __name__=='__main__':run()
