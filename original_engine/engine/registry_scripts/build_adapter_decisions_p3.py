"""Build S\\registry\\METHOD_ADAPTER_DECISIONS_P3.csv: one row per (method, network_layer) in P3 scope.

Scope: the 17 CALLABLE plugins, the registry-gate-PASS methods newly examined in P3 (constraint_binary, efficiency,
local_constraint, constraint_directed_symmetrized, the 8 Gould-Fernandez directed roles, category_specific_brokerage).
Layers: every queue layer of the method whose queue status is not NOT_APPLICABLE (assignee rows included).
Read-only inputs: registry CSV, run queue, network manifest shards, plugin files, native files.
"""
from __future__ import annotations

import csv
import hashlib
import importlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

S = Path(__file__).resolve().parents[2]
I = S.parents[1]
sys.path.insert(0, str(S / "methods"))
sys.dont_write_bytecode = True
REGISTRY = I / "closure_20261207_data_preflight" / "ALGORITHM_REGISTRY_88_DATA_PREFLIGHT_20261207.csv"
QUEUE = S / "evidence" / "UPDATED_RUN_QUEUE_OFFLINE_20261207T205333740439Z_12997.csv"
OUT = S / "registry" / "METHOD_ADAPTER_DECISIONS_P3.csv"
CALLABLE_17 = [
    "Jaccard", "O_over_E_independence", "articulation", "association_strength", "bridges", "constraint_count",
    "constraint_fractional", "constraint_maximum_conjecture_binary", "constraint_minimum_binary", "cosine",
    "dyadic_component", "inclusion_index", "inverse_degree_effect", "normalized_constraint_binary", "redundancy",
    "three_term_decomposition", "triadic_quadratic_components",
]
NEW = ["constraint_binary", "efficiency", "local_constraint", "constraint_directed_symmetrized"]
GF = ["gatekeeper", "liaison", "coordinator", "consultant", "representative", "raw_directed_brokerage",
      "expected_brokerage", "fractional_brokerage"]
CATEGORY = ["category_specific_brokerage"]
PROJECTIONS = ("CPC_subclass_projection", "CPC_group_projection", "inventor_projection")
CONTRACT_GF = ("01_FINAL_MEASUREMENT_CONTRACT.md: 'Gould-Fernandez brokerage ... Not applicable unless role groups and "
               "edge direction have substantive justification. Patent citation direction alone does not create role "
               "groups.' and 'Gould-Fernandez requires a predeclared directed role partition.'; "
               "FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json network_layers.citation freezes no partition; native "
               "roles_core.gould_fernandez_roles(adjacency, groups) requires the group vector; the only 2016 labels "
               "(brokerage_roles/run_brokerage.py) are TECHNOLOGY_LABEL_SENSITIVITY_ONLY analyst choices. No partition "
               "is chosen here.")
FIELDS = ["method_id", "network_layer", "decision", "reason", "registry_gate", "native_function", "native_sha256",
          "plugin_path", "plugin_sha256", "plugin_version", "network_status", "queue_rows", "queue_status",
          "tests_path"]


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def network_status() -> dict:
    latest: dict = {}
    for shard in sorted((S / "networks").glob("NETWORK_MANIFEST*.csv")):
        with shard.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                key = (row["network_layer"], row["window_id"])
                if row["status"] == "NETWORK_PASS_BUILT_SIDECAR":
                    path = Path(row["receipt_path"])
                    ok = path.is_file() and sha256(path) == row["receipt_sha256"]
                    latest[key] = "PASS" if ok else "PASS_RECEIPT_NOT_VERIFIABLE_NOW"
                elif latest.get(key) != "PASS":
                    latest[key] = row["status"].split(":")[0] + ":" + row["status"].split(":", 1)[-1][:60]
    out = defaultdict(Counter)
    for (layer, _), status in latest.items():
        out[layer][status] += 1
    return {layer: ";".join(f"{k}={v}" for k, v in sorted(c.items())) for layer, c in out.items()}


def registry_gate() -> dict:
    with REGISTRY.open(encoding="utf-8-sig", newline="") as f:
        return {r["method_id"]: f"{r['inventory_status']}/{r['formula_status']}/{r['closure_validation_status']}"
                for r in csv.DictReader(f)}


def registry_native(method: str) -> tuple[str, str]:
    with REGISTRY.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["method_id"] == method:
                return r["native_method_code_paths"], r["native_method_code_sha256"]
    return "", ""


def queue_rows() -> dict:
    out = defaultdict(Counter)
    with QUEUE.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            status = r["status_after_offline"] or r["status_after_p1"] or r["status_post_correction"] or r["status"]
            out[(r["method_id"], r["network_layer"])][status] += 1
    return out


def plugin_info(method: str) -> dict:
    path = S / "methods" / f"{method}.py"
    module = importlib.import_module(method)
    natives = module.SOURCE.get("native_code_sha256", {})
    return {"plugin_path": str(path), "plugin_sha256": sha256(path), "plugin_version": module.PLUGIN_VERSION,
            "native_function": getattr(module, "NATIVE_FUNCTION", module.SOURCE.get("native_function", "")),
            "native_sha256": json.dumps(natives, sort_keys=True), "layers": module.DOMAIN["network_layers"]}


def decide(method: str, layer: str, info: dict | None) -> tuple[str, str]:
    if method in GF:
        return "BLOCKED_PARAMETER_NOT_FROZEN:partition", CONTRACT_GF
    if method in CATEGORY:
        return ("BLOCKED_PARAMETER_NOT_FROZEN:category_membership",
                "Native requires a node-by-category membership matrix B; no category attribute/membership for "
                "citation_directed nodes is frozen in the contracts; no plugin.")
    if method in ("redundancy", "efficiency") and layer in ("citation_directed", "inventor_patent_incidence"):
        return ("NO_PLUGIN_VARIANT_NOT_DEFINED_IN_REGISTRY",
                "Registry validation_scope: 'Borgatti 1997 binary undirected simplification only; no valued-network or "
                "native two-mode substitution' - no directed or two-mode variant is defined.")
    if method in ("articulation", "bridges") and layer == "inventor_patent_incidence":
        return ("DEFERRED_TWO_MODE_VARIANT_NEEDS_SEPARATE_PLUGIN_ID",
                "Registry scope includes bipartite simple graphs, but a plugin declares one graph_type and this layer is "
                "two_mode; network BLOCKED_INPUT (inventor release identity unproven), so no two-mode plugin this round.")
    if layer == "assignee_projection":
        if method in ("constraint_binary", "efficiency"):
            return "NO_PLUGIN_REUSE_ACCEPTED", "Queue REUSE_ACCEPTED (exact external binding to accepted receipt; do not rerun)."
        if method == "local_constraint":
            return "NO_PLUGIN_P0_ACCEPTED", "25 accepted P0 production results; never recomputed."
        return ("READY_PLUGIN_UNCHANGED_BYTE_IDENTICAL",
                "Assignee path unchanged; 2016 canonical JSONL sha old==new==accepted pilot "
                "(registry/ASSIGNEE_BYTE_IDENTITY_P3.csv). Accepted cells not recomputed.")
    if info is None or layer not in info["layers"]:
        return "NO_PLUGIN", "Layer not declared by the plugin."
    note = ""
    if layer == "inventor_projection":
        note = " Network BLOCKED_INPUT this round (inventor release identity unproven)."
    if layer == "citation_directed":
        note = " Network BLOCKED_DEFINITION_NOT_FROZEN:citation_window_boundary this round."
    if method == "constraint_fractional":
        return ("READY_PLUGIN_CONDITIONAL_ON_FROZEN_FRACTIONAL_RULE",
                "Sidecar fractional weights only if the receipt freezes semantic_contract.fractional_rule; otherwise "
                f"domain_check -> DOMAIN_INPUT_NOT_AVAILABLE:fractional_rule_not_frozen:{layer} (current CPC receipts: "
                "fractional_rule null)." + note)
    if method in NEW:
        return ("READY_NEW_PLUGIN_P3", "Gate PASS; native imported from original path after sha256 check; independent "
                "sparse/native/NetworkX oracle; hand toys + 60 seeded random graphs + determinism + isolate tests." + note)
    return ("READY_PLUGIN_EXTENDED_P3", "Layer-aware DOMAIN + receipt-verified sidecar inputs; sidecar oracle "
            "(core_constraint parity skipped, independent checks kept)." + note)


def main() -> int:
    gates, queue, nets = registry_gate(), queue_rows(), network_status()
    rows = []
    for method in CALLABLE_17 + NEW + GF + CATEGORY:
        info = plugin_info(method) if method in CALLABLE_17 + NEW else None
        layers = sorted({layer for (m, layer), c in queue.items()
                         if m == method and set(c) != {"NOT_APPLICABLE"}} | ({"assignee_projection"} if method in CALLABLE_17 else set()))
        for layer in layers:
            decision, reason = decide(method, layer, info)
            native_fn, native_sha = (info["native_function"], info["native_sha256"]) if info else registry_native(method)
            tests = ""
            if info:
                for name in (f"test_method_{method}.py", "test_p3_layer_generalisation.py"):
                    if (S / "tests" / name).is_file() and (name != "test_p3_layer_generalisation.py" or method in CALLABLE_17 + NEW[:3]):
                        tests += ("; " if tests else "") + str(S / "tests" / name)
            c = queue.get((method, layer), Counter())
            rows.append({
                "method_id": method, "network_layer": layer, "decision": decision, "reason": reason,
                "registry_gate": gates.get(method, "NOT_IN_REGISTRY"), "native_function": native_fn,
                "native_sha256": native_sha,
                "plugin_path": info["plugin_path"] if info and decision.startswith("READY") else "",
                "plugin_sha256": info["plugin_sha256"] if info and decision.startswith("READY") else "",
                "plugin_version": info["plugin_version"] if info and decision.startswith("READY") else "",
                "network_status": nets.get(layer, "assignee P0 core (not a sidecar)" if layer == "assignee_projection" else "NO_MANIFEST_ROW"),
                "queue_rows": sum(c.values()), "queue_status": ";".join(f"{k}={v}" for k, v in sorted(c.items())),
                "tests_path": tests,
            })
    with OUT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(Counter(r["decision"] for r in rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
