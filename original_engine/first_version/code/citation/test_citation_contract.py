"""Independent small oracles for direction, deduplication, isolates and date joins."""
from pathlib import Path
import io
import tempfile
import unittest

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

import run_citation as replay


class ContractTests(unittest.TestCase):
    def test_arrow_raw_filter_preserves_strings_and_row_positions(self):
        raw = ('patent_id\tcitation_sequence\tcitation_patent_id\tcitation_date\trecord_name\twipo_kind\tcitation_category\n'
               'outside\t0\tA\t1990-01-01\tName\tA\tcited by examiner\n'
               'S1\t01\tNA\t\t"Name\twith tab"\tB2\tcited by applicant\n'
               'S2\t2\tD123\t2017-03-01\tName\tA\tcited by examiner\n').encode()
        batches = list(replay.selected_chunks(io.BytesIO(raw), np.array(['S1','S2'], dtype='S2'), 250000))
        self.assertEqual(len(batches), 1)
        n, frame, offsets = batches[0]
        self.assertEqual(n, 3)
        self.assertEqual(offsets.tolist(), [1,2])
        self.assertEqual(frame.citation_sequence.tolist(), ['01','2'])
        self.assertEqual(frame.citation_patent_id.tolist(), ['NA','D123'])
        self.assertEqual(frame.citation_date.iloc[0], '')
        self.assertEqual(frame.record_name.iloc[0], 'Name\twith tab')

    def test_exact_ids_and_full_historical_dates(self):
        ids = np.array(['100000', '9000000', 'D12345'], dtype='S8')
        pos, found = replay.find_ids(['100000', 'D12345', 'missing', ''], ids)
        self.assertEqual(found.tolist(), [True, True, False, False])
        self.assertEqual(ids[pos[:2]].tolist(), [b'100000', b'D12345'])
        days = replay.day_array(['1976-02-29', '2016-03-01', '', 'invalid', '2017-03-01'])
        self.assertEqual(int(days[1])-int(days[0]), 14611)
        self.assertEqual(int(days[1])-int(days[4]), -365)
        self.assertEqual(days[2:4].tolist(), [replay.SENTINEL]*2)

    def test_exact_duplicate_rows_do_not_conflate_categories(self):
        old = replay.HERE
        with tempfile.TemporaryDirectory(dir=old, prefix='test-fixture-') as td:
            replay.HERE = Path(td)
            try:
                columns = ['patent_id', 'citation_sequence', 'citation_patent_id',
                           'citation_date','record_name','wipo_kind','citation_category']
                row = ['A','0','B','1990-01-01','Name','A','cited by examiner']
                other = row.copy()
                other[-1] = 'cited by applicant'
                table = pa.table({key: [row[i], row[i], other[i]] for i,key in enumerate(columns)})
                path = Path(td)/'part.parquet'
                pq.write_table(table, path)
                result = replay.exact_raw_duplicates([path], columns)
                self.assertEqual((result['raw_rows'],result['unique_raw_rows'],result['duplicate_raw_rows']), (3,2,1))
            finally:
                replay.HERE = old

    def test_direction_dedup_and_isolate_independent_oracle(self):
        # Three eligible sources, a historical target, plus padding source isolates
        # exercise the production population-preservation assertion as well.
        old = replay.HERE
        with tempfile.TemporaryDirectory(dir=old, prefix='test-fixture-') as td:
            replay.HERE = Path(td)
            try:
                universe = np.array([f'S{i:06d}' for i in range(303049)], dtype='S8')
                pq.write_table(pa.table({'patent_id': universe.astype(str)}), Path(td)/'CITING_UNIVERSE.parquet')
                nodes = np.concatenate([universe, np.array(['TARGET'], dtype='S8')])
                # A->B twice, B->A, B->historical, C->C; all others isolated.
                rows = np.array([0,0,1,1,2], dtype=np.int32)
                cols = np.array([1,1,0,303049,2], dtype=np.int32)
                result = replay.graph_metrics('TOY', rows, cols, nodes, 5)
                df = pq.read_table(Path(td)/'TOY_NODE_DIAGNOSTICS.parquet').to_pandas()
                self.assertEqual(result['unique_directed_edges'], 4)
                self.assertEqual(result['duplicate_ordered_edge_rows'], 1)
                self.assertEqual(result['weak_components'], 303048)
                self.assertEqual(result['largest_weak_component_nodes'], 3)
                self.assertEqual(df.in_degree.iloc[:3].tolist(), [1,1,1])
                self.assertEqual(df.out_degree.iloc[:3].tolist(), [1,2,1])
                self.assertEqual(df.weak_neighbor_degree.iloc[:3].tolist(), [1,2,0])
                self.assertEqual(result['citing_universe_zero_outdegree_nodes'], 303046)
            finally:
                replay.HERE = old


if __name__ == '__main__':
    unittest.main()
