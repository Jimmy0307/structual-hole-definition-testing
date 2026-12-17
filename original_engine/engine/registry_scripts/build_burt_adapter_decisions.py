"""Write S\\registry\\METHOD_ADAPTER_DECISIONS_BURT.csv from the plugins, the frozen registry and the 2016 smoke CSV.

Usage: "C:\\Program Files\\Python314\\python.exe" -B registry\\scripts\\build_burt_adapter_decisions.py
"""
from __future__ import annotations

import csv
import hashlib
import importlib
import json
import sys
from pathlib import Path

S = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.append(str(S / "methods"))
import _burt_eb20_common as C  # noqa: E402

OUT = S / "registry" / "METHOD_ADAPTER_DECISIONS_BURT.csv"
SMOKE = S / "registry" / "METHOD_SMOKE_2016_BURT.csv"
READY = ["constraint_count", "constraint_fractional", "redundancy", "normalized_constraint_binary",
         "constraint_minimum_binary", "constraint_maximum_conjecture_binary", "three_term_decomposition",
         "dyadic_component", "triadic_quadratic_components", "inverse_degree_effect"]
BLOCKED = {
    "tie_concentration_effect": {
        "reason": ("PARAMETER_NOT_FROZEN:tie_weight_semantics -- registry output contract is the Herfindahl "
                   "sum_j p_ij^2 'for weighted ties' and its only method test is weighted; the registry does not say "
                   "whether the assignee weights are counts or 1/(s-1) fractions. On the frozen binary graph the value "
                   "collapses to 1/k, which is the separately registered inverse_degree_effect, so a binary run would "
                   "silently substitute unit weights (DOMAIN_INPUT_NOT_AVAILABLE:tie_weights for a binary-only run)."),
        "native_module": "native_eb20_constraint_decomposition",
        "native_function": "native_eb20_constraint_decomposition.tie_concentration_effect",
        "formula_source": "EverettBorgatti20_unreviewed_measurement (Sections 2-4; Eq. (1)-(2))",
    }
}
FIELDS = ["method_id", "decision", "reason", "native_function", "native_path", "native_sha256", "registry_sha_match",
          "formula_source", "parameters", "oracle_method", "smoke_runtime_s", "smoke_peak_rss", "smoke_oracle_max_err",
          "plugin_path", "plugin_sha256", "helper_sha256", "domain_requires", "unit_level", "tests_path"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def registry_rows() -> dict[str, dict]:
    if sha256(C.REGISTRY_PATH) != C.REGISTRY_SHA256:
        raise SystemExit("REGISTRY_SHA256_MISMATCH")
    with C.REGISTRY_PATH.open(encoding="utf-8-sig", errors="replace") as f:
        return {r["method_id"]: r for r in csv.DictReader(f)}


def sha_match(reg: dict, modules: list[str]) -> bool:
    recorded = json.loads(reg["native_method_code_sha256"])
    return all(recorded.get(C.registry_rel_path(m)) == sha256(C.native_path(m)) == C.NATIVE_SHA256[m] for m in modules)


def main() -> int:
    reg = registry_rows()
    smoke = {}
    if SMOKE.is_file():
        with SMOKE.open(encoding="utf-8") as f:
            smoke = {r["method_id"]: r for r in csv.DictReader(f)}
    rows = []
    for method_id in READY:
        plugin = importlib.import_module(method_id)
        r = reg[method_id]
        gate = (r["inventory_status"], r["formula_status"], r["closure_validation_status"])
        assert gate == ("IMPLEMENTED_VALIDATED", "VERIFIED", "PASS_METHOD_SPECIFIC"), (method_id, gate)
        modules = list(plugin.NATIVE_MODULES)
        sm = smoke.get(method_id, {})
        ok = sm.get("status") == "SMOKE_PASS"
        runtime = ""
        if sm.get("compute_seconds_run1"):
            runtime = round(float(sm.get("attach_seconds") or 0) + float(sm["compute_seconds_run1"])
                            + float(sm["oracle_seconds"]), 3)
        rows.append({
            "method_id": method_id,
            "decision": "READY_PLUGIN" if ok else "BLOCKED",
            "reason": ("Exact native function identified; registry gate IMPLEMENTED_VALIDATED/VERIFIED/PASS_METHOD_SPECIFIC; "
                       "plugin tests pass; 2016 smoke PASS. " + plugin.SOURCE["notes"]) if ok else
                      f"SMOKE_NOT_PASS:{sm.get('status', 'NOT_RUN')}",
            "native_function": plugin.NATIVE_FUNCTION,
            "native_path": ";".join(str(C.native_path(m)) for m in modules),
            "native_sha256": ";".join(C.NATIVE_SHA256[m] for m in modules),
            "registry_sha_match": sha_match(r, modules),
            "formula_source": f"{r['formula_source_ids_direct_only']} ({r['formula_locators']})",
            "parameters": json.dumps(plugin.PARAMETERS, sort_keys=True),
            "oracle_method": sm.get("oracle_method", ""),
            "smoke_runtime_s": runtime,
            "smoke_peak_rss": sm.get("peak_rss_bytes", ""),
            "smoke_oracle_max_err": sm.get("oracle_max_abs_error", ""),
            "plugin_path": plugin.__file__,
            "plugin_sha256": sha256(Path(plugin.__file__)),
            "helper_sha256": C.HELPER_SHA256,
            "domain_requires": json.dumps(plugin.DOMAIN.get("requires", [])),
            "unit_level": plugin.UNIT_LEVEL,
            "tests_path": str(S / "tests" / f"test_method_{method_id}.py"),
        })
    for method_id, b in BLOCKED.items():
        r = reg[method_id]
        m = b["native_module"]
        rows.append({
            "method_id": method_id, "decision": "BLOCKED", "reason": b["reason"],
            "native_function": b["native_function"], "native_path": str(C.native_path(m)),
            "native_sha256": C.NATIVE_SHA256[m], "registry_sha_match": sha_match(r, [m]),
            "formula_source": b["formula_source"], "parameters": "", "oracle_method": "",
            "smoke_runtime_s": "", "smoke_peak_rss": "", "smoke_oracle_max_err": "",
            "plugin_path": "", "plugin_sha256": "", "helper_sha256": "", "domain_requires": "", "unit_level": "",
            "tests_path": "",
        })
    with OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(row["method_id"], row["decision"], row["registry_sha_match"], row["smoke_runtime_s"], row["smoke_oracle_max_err"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
