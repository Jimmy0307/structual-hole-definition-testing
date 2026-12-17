"""Small independent oracles for raw-key dedup and exact grant mapping."""
import unittest
import numpy as np
import pyarrow as pa
import prepare_inputs as prep


class PreparationTests(unittest.TestCase):
    def test_mapping_never_truncates_or_normalizes_ids(self):
        index={'ids':np.array(['123','456','D78'],dtype='S3'),'width':3}
        positions,matched=prep.map_ids(pa.array(['123','123X','00123','D78','','999']),index)
        self.assertEqual(matched.tolist(),[True,False,False,True,False,False])
        self.assertEqual(positions[matched].tolist(),[0,2])

    def test_at_issue_dedup_retains_raw_count_and_metadata(self):
        table=pa.table(dict(patent_id=['P','P','P','P','Q'],entity_id=['A','A','B','','A'],
            raw_data_row_number=[1,2,3,4,5],cpc_type=['i','a','i','i','i'],
            cpc_action_date=['2016-01-05','2016-02-02','2016-01-05','','2017-01-01'],
            cpc_version_indicator=['2013-01-01','2015-01-01','2013-01-01','','2013-01-01']))
        result=prep.aggregate_incidence(table,'CPC_AT_ISSUE').to_pylist()
        keyed={(r['patent_id'],r['entity_id']):r for r in result}
        self.assertEqual(set(keyed),{('P','A'),('P','B'),('Q','A')})
        self.assertEqual(keyed['P','A']['raw_record_count'],2)
        self.assertEqual(set(keyed['P','A']['cpc_action_date_values']),{'2016-01-05','2016-02-02'})
        self.assertEqual(set(keyed['P','A']['cpc_version_indicator_values']),{'2013-01-01','2015-01-01'})
        self.assertEqual(sum(r['raw_record_count'] for r in result),4)

    def test_early_calendar_date_is_retained_not_repaired(self):
        days=prep.day_array(pa.array(['1074-08-14','2016-01-05','','invalid']))
        self.assertLess(days[0],int(np.datetime64('1790-01-01','D').astype(int)))
        self.assertEqual(days[2:].tolist(),[prep.NULL_DAY,prep.NULL_DAY])
        self.assertEqual(str(prep.dates(days)[0].as_py()),'1074-08-14')

    def test_impossible_calendar_date_is_not_normalized(self):
        days=prep.day_array(pa.array(['2016-02-30','2016-02-29']))
        self.assertEqual(days[0],prep.NULL_DAY)
        self.assertEqual(str(prep.dates(days)[1].as_py()),'2016-02-29')


if __name__=='__main__':unittest.main()
