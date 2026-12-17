import unittest
import numpy as np
import pyarrow as pa
from datetime import date
from build_views import variant_masks,read_arrays


class BoundaryTests(unittest.TestCase):
    def test_unknown_zero_and_negative_are_distinct(self):
        masks=variant_masks(np.array([-1,0,10,0]),np.array([True,True,True,False]))
        self.assertEqual(masks['exclude_negative_keep_unknown'].tolist(),[False,True,True,True])
        self.assertEqual(masks['known_nonnegative_only'].tolist(),[False,True,True,False])

    def test_actual_days_used_and_record_date_cannot_override(self):
        t=pa.table(dict(citing_grant_date=pa.array([date(2016,1,1)]*3,type=pa.date32()),
            target_grant_date=pa.array([date(2016,1,2),date(2016,1,1),None],type=pa.date32()),
            lag_days_grant_to_grant=pa.array([-1,0,None],type=pa.int64()),
            lag_negative=pa.array([True,False,None],type=pa.bool_()),
            citation_date=['1900-01-01']*3))
        lag,known=read_arrays(t)
        self.assertEqual(known.tolist(),[True,True,False])
        self.assertEqual(variant_masks(lag,known)['known_nonnegative_only'].tolist(),[False,True,False])

    def test_disagreement_in_saved_lag_is_rejected(self):
        t=pa.table(dict(citing_grant_date=pa.array([date(2016,1,1)],type=pa.date32()),
            target_grant_date=pa.array([date(2016,1,2)],type=pa.date32()),
            lag_days_grant_to_grant=[1],lag_negative=[False]))
        with self.assertRaises(AssertionError):read_arrays(t)


if __name__=='__main__':unittest.main()
