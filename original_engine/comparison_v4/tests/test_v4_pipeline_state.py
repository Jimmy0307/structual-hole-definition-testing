import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from scripts import v4_pipeline as pipeline
from scripts import v4_runner


class V4PipelineStateTests(unittest.TestCase):
    def test_r12_manifest_uses_declared_repeatability_field(self):
        self.assertTrue(pipeline._r12_manifest_is_repeatable({
            "status": "FROZEN_EXPLORATORY_COMPARISON_VERSION (descriptive; staging evidence; not BENCHMARK_COMPLETE)", "rerun_identical": True,
        }))
        self.assertFalse(pipeline._r12_manifest_is_repeatable({
            "status": "FROZEN_EXPLORATORY_COMPARISON_VERSION (descriptive; staging evidence; not BENCHMARK_COMPLETE)", "all_identical": True,
        }))
        self.assertFalse(pipeline._r12_manifest_is_repeatable({
            "status": "FAIL", "rerun_identical": True,
        }))

    def test_selection_bias_denominator_excludes_reuse_na_and_sidecars(self):
        account = [
            {"queue_id": "a", "method_id": "m1", "network_layer": "CPC_subclass_projection", "window": "year_2017", "effective_status": "ACCEPTED_PRODUCTION_RESULT", "reason_family": ""},
            {"queue_id": "b", "method_id": "m1", "network_layer": "CPC_subclass_projection", "window": "year_2017", "effective_status": "BLOCKED", "reason_family": "METHOD"},
            {"queue_id": "c", "method_id": "m1", "network_layer": "CPC_subclass_projection", "window": "year_2017", "effective_status": "REUSE_ACCEPTED", "reason_family": ""},
            {"queue_id": "d", "method_id": "m1", "network_layer": "CPC_subclass_projection", "window": "year_2017", "effective_status": "NOT_APPLICABLE", "reason_family": ""},
            {"queue_id": "e", "method_id": "m1", "network_layer": "CPC_subclass_projection", "window": "year_2017", "effective_status": "NOT_APPLICABLE_DOMAIN", "reason_family": ""},
            {"queue_id": "f", "method_id": "m1", "network_layer": "CPC_subclass_projection", "window": "year_2017", "effective_status": "ACCEPTED_VIA_EXTENSION", "reason_family": ""},
            {"queue_id": "g", "method_id": "m1", "network_layer": "CPC_subclass_projection", "window": "year_2017", "effective_status": "EQUIVALENCE_SIDECAR", "reason_family": ""},
        ]
        ledger = [{"method_id": "m1", "category": "STRUCTURAL_HOLE", "family_id": "Burt", "family_name": "Burt"}]
        mapping = [{"method_id": "m1", "weight_use": "binary"}]
        rows = pipeline._build_selection_bias_rows(account, ledger, mapping)
        overall = next(r for r in rows if r["dimension"] == "OVERALL")
        self.assertEqual(overall["selection_denominator_accepted_plus_blocked"], 2)
        self.assertEqual(overall["accepted_inclusion_rate"], 0.5)
        self.assertEqual(overall["reuse_cells_excluded_from_rate"], 1)
        self.assertEqual(overall["domain_not_applicable_cells"], 1)
        self.assertEqual(overall["extension_covered_cells_not_counted_as_new_accepted"], 1)
        self.assertEqual(overall["equivalence_sidecar_cells_not_counted_as_new_accepted"], 1)

    def test_temporal_numeric_extraction_preserves_zero_and_skips_null(self):
        rows = [{"rho": "0"}, {"rho": "0.5"}, {"rho": ""}, {"rho": "nan"}]
        self.assertEqual(pipeline._finite_numeric_values(rows, "rho"), [0.0, 0.5])

    def test_fallacy_scan_covers_distinct_risks_and_residual_limits(self):
        items = pipeline.FALLACY_SCAN_ITEMS
        self.assertEqual(len(items), 11)
        self.assertEqual(len({item["risk"] for item in items}), 11)
        self.assertTrue(all(item.get("control") and item.get("residual") for item in items))
        self.assertTrue(any("rolling and pooled windows" in item["control"] for item in items))

    def test_resource_stop_never_replaces_verified_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            unit = Path(directory)
            checkpoint = unit / "CHECKPOINT.json"
            prior = {"status": "PASS", "unit_input_sha256": "input-a", "outputs": {}}
            checkpoint.write_text(json.dumps(prior), encoding="utf-8")
            changed = pipeline._write_unstarted_blocked_checkpoint(
                unit, {"status": "BLOCKED_RESOURCE", "unit_input_sha256": "input-a"}
            )
            self.assertFalse(changed)
            self.assertEqual(json.loads(checkpoint.read_text(encoding="utf-8")), prior)

    def test_resource_stop_does_not_replace_terminal_block(self):
        with tempfile.TemporaryDirectory() as directory:
            unit = Path(directory)
            checkpoint = unit / "CHECKPOINT.json"
            prior = {"status": "BLOCKED", "reason": "formula error", "unit_input_sha256": "input-a"}
            checkpoint.write_text(json.dumps(prior), encoding="utf-8")
            self.assertFalse(pipeline._write_unstarted_blocked_checkpoint(
                unit, {"status": "BLOCKED_RESOURCE", "unit_input_sha256": "input-a"}
            ))
            self.assertEqual(json.loads(checkpoint.read_text(encoding="utf-8")), prior)

    def test_resource_stop_converts_interrupted_running_unit(self):
        with tempfile.TemporaryDirectory() as directory:
            unit = Path(directory)
            checkpoint = unit / "CHECKPOINT.json"
            checkpoint.write_text(json.dumps({"status": "RUNNING", "unit_input_sha256": "input-a"}), encoding="utf-8")
            changed = pipeline._write_unstarted_blocked_checkpoint(
                unit, {"status": "BLOCKED_RESOURCE", "reason": "gate", "unit_input_sha256": "input-a"}
            )
            self.assertTrue(changed)
            self.assertEqual(json.loads(checkpoint.read_text(encoding="utf-8"))["status"], "BLOCKED_RESOURCE")

    def test_casebook_sampling_keeps_missing_degree_as_its_own_stratum(self):
        ids = [f"n{i:05d}" for i in range(6001)]
        degree = np.arange(6001, dtype=float)
        degree[-1] = np.nan
        sampled_a, rule_a = pipeline._casebook_sample_indices(ids, degree, "fixed-seed")
        sampled_b, rule_b = pipeline._casebook_sample_indices(ids, degree, "fixed-seed")
        self.assertEqual(sampled_a.tolist(), sampled_b.tolist())
        self.assertEqual(rule_a, rule_b)
        self.assertIn(6000, sampled_a.tolist())
        self.assertIn("MISSING", rule_a)
        self.assertLessEqual(len(sampled_a), 5 * pipeline.CASEBOOK_SAMPLE_PER_DEGREE_QUINTILE + 1)

    def test_aggregate_uses_only_hash_valid_pass_units(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            units = root / "units"
            passed = units / "unit_pass"
            blocked = units / "unit_blocked"
            passed.mkdir(parents=True)
            blocked.mkdir(parents=True)
            name = "V4_MEASUREMENT_AGREEMENT.csv"
            columns = pipeline.OUTPUT_SCHEMA_COLUMNS[name]
            passed_file = passed / name
            pipeline.write_csv(passed_file, [{"comparison_id": "ok"}], columns)
            output_hash = pipeline.sha256(passed_file)
            pipeline.write_json(passed / "CHECKPOINT.json", {
                "status": "PASS", "unit_input_sha256": "digest",
                "outputs": {name: output_hash},
            })
            pipeline.write_csv(blocked / name, [{"comparison_id": "must-not-appear"}], columns)
            pipeline.write_json(blocked / "CHECKPOINT.json", {
                "status": "BLOCKED_RESOURCE", "unit_input_sha256": "other",
            })
            output = root / name
            count = pipeline._aggregate_units(units, name, output)
            rows = pipeline.read_csv(output)
            self.assertEqual(count, 1)
            self.assertEqual([row["comparison_id"] for row in rows], ["ok"])

    def test_checkpoint_input_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            unit = Path(directory)
            checkpoint = unit / "CHECKPOINT.json"
            checkpoint.write_text(json.dumps({"status": "RUNNING", "unit_input_sha256": "old"}), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                pipeline._write_unstarted_blocked_checkpoint(
                    unit, {"status": "BLOCKED_RESOURCE", "unit_input_sha256": "new"}
                )

    def test_runner_lock_is_exclusive_across_processes(self):
        with tempfile.TemporaryDirectory() as directory:
            lock_path = Path(directory) / "runner.lock"
            child_code = (
                "import pathlib,sys,time; sys.path.insert(0,sys.argv[2]); "
                "from scripts.v4_runner import _acquire_lock,_release_lock; "
                "f=_acquire_lock(pathlib.Path(sys.argv[1])); "
                "print('LOCKED' if f else 'REFUSED',flush=True); time.sleep(2); "
                "_release_lock(f) if f else None"
            )
            process = subprocess.Popen(
                [sys.executable, "-B", "-c", child_code, str(lock_path), str(pipeline.V4 / "scripts")],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            try:
                self.assertEqual(process.stdout.readline().strip(), "LOCKED")
                self.assertIsNone(v4_runner._acquire_lock(lock_path))
            finally:
                process.wait(timeout=5)
            acquired = v4_runner._acquire_lock(lock_path)
            self.assertIsNotNone(acquired)
            v4_runner._release_lock(acquired)

    def test_output_manifest_excludes_mutating_runner_files_only(self):
        for path in (
            "RUNNER_STATUS.json",
            "RUNNER_PROGRESS.json",
            "logs/v4_runner.jsonl",
            "logs/v4_runner.stdout.20261214T120000000.log",
            "logs/v4_runner.stderr.20261214T120000000.log",
            "state/v4_runner.lock",
        ):
            with self.subTest(path=path):
                self.assertTrue(pipeline._is_volatile_output(path))
        for path in (
            "V4_LAUNCH_RECEIPT_20261214T120000000.json",
            "V4_AUTOMATED_AUDIT_RECEIPT.json",
            "results/units/unit_abc/CHECKPOINT.json",
        ):
            with self.subTest(path=path):
                self.assertFalse(pipeline._is_volatile_output(path))

    def test_named_target_absence_is_reported_without_changing_pilot_pass_logic(self):
        targets = {"B27J": {"present": True}, "G02C": {"present": False}}
        self.assertEqual(
            pipeline._named_target_audit(targets)["status"],
            "INCONCLUSIVE_TARGET_NOT_IN_COMMON_DEFINED_NODE_SET",
        )
        self.assertEqual(
            pipeline._named_target_audit({"B27J": {"present": True}, "G02C": {"present": True}})["status"],
            "VERIFIED",
        )


if __name__ == "__main__":
    unittest.main()
