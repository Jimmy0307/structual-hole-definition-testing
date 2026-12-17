"""The frozen co-occurrence input table must equal the hash-bound P1 manifests (all 25 windows)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bridge_cooc_testutil  # noqa: E402,F401  (sets sys.path)
from _bridge_cooc_window_inputs import WINDOW_INPUTS  # noqa: E402


def test_table_matches_p1_manifests():
    assert len(WINDOW_INPUTS) == 25
    for window, spec in WINDOW_INPUTS.items():
        m = json.loads(Path(spec["p1_manifest"]["path"]).read_text(encoding="utf-8"))
        hashes = {x["path"]: x["sha256"] for x in m["input_hashes"]}
        for rec in spec["files"].values():
            assert hashes[rec["path"]] == rec["sha256"], window
        assert spec["population_n"] == m["cohort_binding"]["patent_count"]
        assert spec["expected_edge_count"] == m["graph_expectation"]["edge_count"]
        assert spec["population_source"]["sha256"] == "5e3d8144830a449805fc684fb78cc0aac734e7795e85cba59f906219fa6b9f38"
