"""Build VALIDATED_NETWORK_INPUT_MANIFEST.csv and BLOCKER_REGISTER.csv (read-only on inputs).

Usage: python -B build_network_registry.py <S_dir>
All inputs are read from frozen sidecars; outputs are written only to <S_dir>/registry.
No graph is built; existing graph files are re-hashed (sha256) to verify the fingerprint binding.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict

BENCH = r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202"
REV = os.path.join(BENCH, "revision_20261203")
ENG = os.path.join(REV, "implementation_inventory_20261204", "offline_engineering_20261207")
P1E = os.path.join(ENG, "p1_multi_method_expansion_20261207", "evidence")
QUEUE = os.path.join(P1E, "UPDATED_RUN_QUEUE_P1_POST_RSH_V3C_12997.csv")
REGISTRY = os.path.join(REV, "implementation_inventory_20261204", "closure_20261207_data_preflight",
                        "ALGORITHM_REGISTRY_88_DATA_PREFLIGHT_20261207.csv")
GRAPH_MANIFEST = os.path.join(ENG, "production_execution_20261207", "GRAPH_FINGERPRINT_MANIFEST.csv")
COHORT_FP = os.path.join(ENG, "production_cohort_window_fingerprints_20261207", "COHORT_WINDOW_FINGERPRINTS_ALL_POPULATIONS.csv")
BINDING_DIR = os.path.join(P1E, "network_binding_v2")
CPC_2016_CSR = os.path.join(REV, "cpc", "group", "projection_binary_csr.npz")
CPC_2016_SUB_CSR = os.path.join(REV, "cpc", "subclass", "projection_binary_csr.npz")
YEARS = list(range(2016, 2026))
LANE_GATE = "PASS_METHOD_SPECIFIC"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(8 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_csv(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def canonical_window(label: str) -> str:
    return {"2016": "year_2016", "2016-2025": "pooled_2016_2025"}.get(label, label)


def window_years(cw: str) -> list[int]:
    if cw.startswith("year_"):
        return [int(cw[5:])]
    a, b = cw.split("_")[-2:]
    return list(range(int(a), int(b) + 1))


# --------------------------------------------------------------------------- definitions
LAYER_DEF = {
    "assignee_projection": dict(
        variant="binary_joint_assignee_undirected (core); count/fractional are separate variants",
        rule="Patent x disambiguated-assignee incidence (exact repeats deduplicated); edge if two assignees share >=1 grant; loop-free; all observed entities incl. isolates retained",
        directed="False", weight="binary (core); count = shared grants; fractional = sum 1/(s-1)",
        source="01_FINAL_MEASUREMENT_CONTRACT.md s2; FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json network_layers.assignee",
        raw="g_patent.tsv.zip; g_assignee_disambiguated.tsv.zip",
        staged=r"revision_20261203\decade_data\incidence\ASSIGNEE\year=*",
        builder=r"revision_20261203\temporal_assignee\run_temporal_core.py (executed for all 25 windows)"),
    "assignee_patent_incidence": dict(
        variant="native two-mode patent x assignee incidence (no projection)",
        rule="Deduplicated patent x assignee incidence of the window; native BC18 ego boundary; not substituted by projection",
        directed="False", weight="binary incidence",
        source="01_FINAL_MEASUREMENT_CONTRACT.md s2/s3.5; FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json",
        raw="g_patent.tsv.zip; g_assignee_disambiguated.tsv.zip",
        staged=r"revision_20261203\temporal_assignee\windows\<w>\INCIDENCE.parquet (already hashed per window)",
        builder="NONE_NEEDED_REBIND_ONLY: existing hashed INCIDENCE.parquet per window; needs a fingerprint-binding receipt like P1 network_binding_v2"),
    "CPC_group_projection": dict(
        variant="CPC subgroup-code (e.g. A01B49/06) current-CPC binary co-classification projection",
        rule="Patent x current CPC subgroup symbol; projection B^T B minus diagonal; binary edge if co-classified on >=1 grant; current and at-issue kept separate; CPC nodes are not actors",
        directed="False", weight="binary (count = co-classified grants; fractional separate)",
        source="01_FINAL_MEASUREMENT_CONTRACT.md s2; CPC_SUBGROUP_UNIT_AUDIT_20261204.md; FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json network_layers.CPC",
        raw="g_patent.tsv.zip; g_cpc_current.tsv.zip (g_cpc_at_issue.tsv.zip for at-issue variant)",
        staged=r"revision_20261203\decade_data\incidence\CPC_CURRENT\year=* (PASS_YEAR_INPUT_INTEGRITY; 2016 parity 2,578,742 rows PASS)",
        builder=r"revision_20261203\cpc\build_cpc.py is 2016-only (hard-coded pilot TSV); no window-generic production builder"),
    "CPC_subclass_projection": dict(
        variant="CPC subclass (4-char) binary co-classification projection, sensitivity layer",
        rule="Patent x current CPC subclass (distinct per patent); B^T B minus diagonal; binary; never relabelled as subgroup graph",
        directed="False", weight="binary",
        source="01_FINAL_MEASUREMENT_CONTRACT.md s2; CPC_SUBGROUP_UNIT_AUDIT_20261204.md",
        raw="g_patent.tsv.zip; g_cpc_current.tsv.zip",
        staged=r"revision_20261203\decade_data\incidence\CPC_CURRENT\year=* (subclass = first 4 chars of symbol)",
        builder=r"revision_20261203\cpc\build_cpc.py (2016-only subclass aggregation); no window-generic production builder"),
    "CPC_patent_incidence": dict(
        variant="native two-mode patent x current CPC subgroup symbol incidence",
        rule="Deduplicated patent x CPC symbol incidence; native two-mode; hierarchy level must be the subgroup symbol unless a subclass variant is separately named",
        directed="False", weight="binary incidence",
        source="01_FINAL_MEASUREMENT_CONTRACT.md s2 (Native two-mode row; CPC incidence)",
        raw="g_patent.tsv.zip; g_cpc_current.tsv.zip",
        staged=r"revision_20261203\decade_data\incidence\CPC_CURRENT\year=* (this IS the incidence; window = union of years)",
        builder="NONE_NEEDED_CONCAT_ONLY: union of staged yearly incidence parquet + fingerprint receipt; no binding script yet"),
    "citation_directed": dict(
        variant="citing grant -> cited patent; internal-window primary; historical-target boundary is a separate graph",
        rule="Directed citing->cited from g_us_patent_citation; internal-window = both endpoints primary utility grants in window (2016 pilot precedent 'internal_2016_primary'); historical-targets = all cited targets; raw negative-lag and time-order-filtered versions stored separately; application citations separate relation",
        directed="True", weight="binary (unique ordered pairs; duplicate rows counted)",
        source="NETWORK_CONSTRUCTION_PROTOCOL.md para3; 01_FINAL_MEASUREMENT_CONTRACT.md s2; FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json network_layers.citation",
        raw="g_patent.tsv.zip; g_us_patent_citation.tsv.zip (g_us_application_citation.tsv.zip separate relation)",
        staged=r"revision_20261203\citation\* (2016 only); data_index\GRANT_INDEX.parquet",
        builder=r"revision_20261203\citation\run_citation.py is 2016-only (hard-coded); shb_data_pipeline.py _build_citations is SQLite/synthetic-fixture only; no window-generic production builder"),
    "inventor_projection": dict(
        variant="binary inventor co-invention projection",
        rule="Patent x disambiguated-inventor incidence (dedup); edge if two inventors share >=1 grant; same binary/count/fractional rules as assignee",
        directed="False", weight="binary (count/fractional separate)",
        source="FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json network_layers.inventor + projection; 01_FINAL_MEASUREMENT_CONTRACT.md s2 projection rule",
        raw=r"g_patent.tsv.zip; C:\Users\user\Downloads\g_inventor_disambiguated.tsv.zip (outside data snapshot folder)",
        staged="NONE (decade_data/prepare_inputs.py staged ASSIGNEE/CPC/APPLICATION only)",
        builder="NONE (no inventor incidence/projection builder exists)"),
    "inventor_patent_incidence": dict(
        variant="native two-mode patent x inventor incidence",
        rule="Deduplicated patent x disambiguated-inventor incidence; native two-mode, separate from projection",
        directed="False", weight="binary incidence",
        source="FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json network_layers.inventor",
        raw=r"g_patent.tsv.zip; C:\Users\user\Downloads\g_inventor_disambiguated.tsv.zip",
        staged="NONE",
        builder="NONE"),
}


def load_cost(path: str) -> dict:
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def cost_for(layer: str, years: list[int], cost: dict) -> dict:
    """Upper-bound build-cost estimate from read-only yearly scans (no graph built)."""
    out = {"est_incidence_rows": "", "est_entities": "", "est_edges_upper": "", "est_peak_memory_gb": "",
           "est_build_minutes": "", "cost_basis": ""}
    cpc, inv, cit = cost.get("cpc_current", {}), cost.get("inventor", {}), cost.get("citation", {})
    if layer in ("CPC_group_projection", "CPC_patent_incidence", "CPC_subclass_projection") and cpc:
        key = "subclass" if layer == "CPC_subclass_projection" else "group"
        rows = sum(cpc[str(y)][f"incidence_rows_{key}"] for y in years)
        pairs = sum(cpc[str(y)][f"pair_upper_bound_{key}"] for y in years)
        ent = max(cpc[str(y)][f"entities_{key}"] for y in years) if len(years) == 1 else \
            (cpc.get(f"pooled_entities_{key}") if len(years) == 10 else f"<= {cpc.get(f'pooled_entities_{key}')}")
        ratio_2016 = (8339697 / cpc["2016"]["pair_upper_bound_group"]) if key == "group" else (42309 / cpc["2016"]["pair_upper_bound_subclass"])
        edges = rows if layer == "CPC_patent_incidence" else int(min(pairs, pairs * ratio_2016 * 1.0))
        if key == "subclass" and layer != "CPC_patent_incidence":
            edges = min(edges, 700 * 699 // 2)
        mem = (rows * 16 * 3 + (0 if layer == "CPC_patent_incidence" else edges * 2 * 8 * 3)) / 1e9
        out.update(est_incidence_rows=rows, est_entities=ent, est_edges_upper=edges,
                   est_peak_memory_gb=round(mem, 2), est_build_minutes=round(max(0.5, 28 / 60 * pairs / cpc["2016"]["pair_upper_bound_group"]), 1),
                   cost_basis=f"pair contributions {pairs:,} x 2016 dedup ratio {ratio_2016:.3f} (annual ratio; pooled dedup is stronger so this is an upper bound); 2016 build 28 s; memory = CSR + 3x sparse-product temporaries")
    elif layer in ("inventor_projection", "inventor_patent_incidence") and inv:
        rows = sum(inv[str(y)]["incidence_rows"] for y in years)
        pairs = sum(inv[str(y)]["pair_upper_bound"] for y in years)
        cw = f"year_{years[0]}" if len(years) == 1 else (f"pooled_2016_2025" if len(years) == 10 else f"rolling{len(years)}_{years[0]}_{years[-1]}")
        ent = inv.get("window_entities", {}).get(cw, "")
        edges = rows if layer == "inventor_patent_incidence" else pairs
        mem = (rows * 16 * 3 + (0 if layer == "inventor_patent_incidence" else edges * 2 * 8 * 3)) / 1e9
        maxteam = max(inv[str(y)]["max_team"] for y in years)
        out.update(est_incidence_rows=rows, est_entities=ent, est_edges_upper=edges, est_peak_memory_gb=round(mem, 2),
                   est_build_minutes=round(2 + rows / 5e6, 1),
                   cost_basis=f"exact dedup incidence rows; edges = pair-contribution upper bound (no dedup); max team size {maxteam}; plus one streaming pass of the 2.3 GB inventor TSV (~2-4 min)")
    elif layer == "citation_directed" and cit:
        mat = cit["citing_cited_primary_matrix"]
        idx = [y - 2016 for y in years]
        internal = sum(mat[i][j] for i in idx for j in idx)
        hist = sum(cit["citing_rows_by_year"][str(y)] for y in years)
        out.update(est_incidence_rows=hist, est_entities=f"internal nodes = cohort patents; historical nodes > cohort",
                   est_edges_upper=f"internal={internal}; historical_targets={hist}",
                   est_peak_memory_gb=round(hist * 40 / 1e9 + 0.5, 2), est_build_minutes=round(4 + hist / 2.5e6, 1),
                   cost_basis="exact raw-row counts from one streaming pass of g_us_patent_citation (no dedup; 2016 dup rate 111/5.6M); 2016 extraction 133 s for full 152.6M-row scan")
    elif layer in ("assignee_projection", "assignee_patent_incidence"):
        out.update(cost_basis="already built; see GRAPH_FINGERPRINT_MANIFEST.csv")
    return out


def main(s_dir: str) -> None:
    reg_dir = os.path.join(s_dir, "registry")
    queue = read_csv(QUEUE)
    methods = {r["method_id"]: r for r in read_csv(REGISTRY)}
    graphs = {r["window_id"]: r for r in read_csv(GRAPH_MANIFEST)}
    cohort_fp = {r["window_id"]: r["sorted_patent_id_sha256"] for r in read_csv(COHORT_FP) if r["cohort_id"] == "ALL_UTILITY"}
    raw = {r["filename"]: r for r in read_csv(os.path.join(reg_dir, "RAW_INPUT_SHA256_RECHECK.csv"))}
    cost = load_cost(os.path.join(reg_dir, "LAYER_BUILD_COST_ESTIMATE.json"))

    # ---- re-hash existing assignee graph files listed in the P1 v2 binding receipts
    binding = {}
    for fn in sorted(os.listdir(BINDING_DIR)):
        with open(os.path.join(BINDING_DIR, fn), encoding="utf-8") as fh:
            rec = json.load(fh)
        files = {}
        for path, meta in rec["graph_file_hashes"].items():
            actual = sha256_file(path) if os.path.isfile(path) else "MISSING"
            files[os.path.basename(path)] = {"path": path, "expected": meta["sha256"], "actual": actual,
                                              "ok": actual == meta["sha256"]}
        binding[rec["window_id"]] = {"files": files, "network_fp": rec["network_fingerprint_sha256"], "contract": rec["graph_contract"]}

    cpc2016 = {"group": sha256_file(CPC_2016_CSR), "subclass": sha256_file(CPC_2016_SUB_CSR)}

    def raw_status(names: list[str]) -> str:
        parts = []
        for n in names:
            r = raw.get(n)
            parts.append(f"{n}:{r['status'] if r else 'NOT_LISTED'}")
        return "; ".join(parts)

    raw_files = {
        "assignee": ["g_patent.tsv.zip", "g_assignee_disambiguated.tsv.zip"],
        "CPC": ["g_patent.tsv.zip", "g_cpc_current.tsv.zip"],
        "citation": ["g_patent.tsv.zip", "g_us_patent_citation.tsv.zip"],
        "inventor": ["g_patent.tsv.zip", "g_inventor_disambiguated.tsv.zip"],
    }

    combos = Counter((q["network_layer"], q["window"]) for q in queue)
    net_block = Counter((q["network_layer"], q["window"]) for q in queue if "NETWORK" in q["current_blocking_gates"])
    rows = []
    for (layer, win), n in sorted(combos.items()):
        cw = canonical_window(win)
        yrs = window_years(cw)
        d = LAYER_DEF.get(layer)
        base = {"network_layer": layer, "queue_window_label": win, "canonical_window": cw,
                "grant_years": f"{yrs[0]}-{yrs[-1]}", "queue_cells": n, "queue_cells_with_NETWORK_gate": net_block[(layer, win)],
                "cohort_id": "ALL_UTILITY", "cohort_fingerprint_sha256": cohort_fp.get(cw, "")}
        if layer == "CPC_and_assignee_layers" or (layer == "assignee_projection" and win == "2016-2025"):
            for q in [q for q in queue if q["network_layer"] == layer and q["window"] == win]:
                coh = q["cohort_id_post_correction"]
                r = dict(base, queue_cells=1, queue_cells_with_NETWORK_gate=int("NETWORK" in q["current_blocking_gates"]),
                         network_variant=q["queue_id"], cohort_id=coh,
                         cohort_fingerprint_sha256=q["cohort_fingerprint_sha256_post_correction"])
                if q["network_fingerprint_gate_post_correction"].startswith("PASS"):
                    b = binding["pooled_2016_2025"]
                    r.update(classification="NETWORK_PASS_EXISTING",
                             graph_path=os.path.dirname(b["files"]["PROJECTION_EDGES.parquet"]["path"]),
                             graph_files_sha256_verified=all(f["ok"] for f in b["files"].values()),
                             network_fingerprint_sha256=q["network_fingerprint_sha256_post_correction"],
                             node_count=b["contract"]["node_count"], edge_count=b["contract"]["edge_count"],
                             fingerprint_gate_status=q["network_fingerprint_gate_post_correction"],
                             definition_source="DECISION_REGISTER D02 (subgroup tags on full all-utility graph)",
                             unblock_requirement="Network OK. Row is MULTI_METHOD: expand to exact validated method cells (METHOD gate).",
                             notes=f"assignee_subgroup_link_fingerprint={q['assignee_subgroup_link_fingerprint']}")
                else:
                    r.update(classification="BLOCKED_DEFINITION_NOT_FROZEN",
                             fingerprint_gate_status=q["network_fingerprint_gate_post_correction"],
                             definition_source="DECISION_REGISTER_POST_COHORT.csv " + ("D03" if coh == "MATCHED_GENERAL_CONTROLS" else "D04"),
                             unblock_requirement=("Freeze matching unit, covariates, caliper/weighting and overlap rule (human decision), then build cohort and graphs"
                                                  if coh == "MATCHED_GENERAL_CONTROLS" else
                                                  "Define the all-category universe (which granted categories) and which CPC/assignee layers it composes; then build as a separate cohort; raw g_patent is local"),
                             raw_inputs=raw_status(raw_files["CPC"] + raw_files["assignee"][1:]))
                rows.append(r)
            continue
        r = dict(base, network_variant=d["variant"], definition_rule=d["rule"], directed=d["directed"],
                 weight_rule=d["weight"], definition_source=d["source"], raw_inputs=d["raw"],
                 staged_inputs=d["staged"], builder=d["builder"])
        r.update(cost_for(layer, yrs, cost))
        mem = r.get("est_peak_memory_gb")
        r["resource_flag"] = ("" if mem in ("", None) else
                              "EXCEEDS_PRIOR_RSS_CAPS(1.5-2GB)_FEASIBLE_ON_31.7GB_HOST_NEEDS_CAP_DECISION_OR_BLOCKWISE" if float(mem) > 1.5 else "WITHIN_PRIOR_RSS_CAPS")
        if layer == "assignee_projection":
            b = binding.get(cw)
            g = graphs.get(cw, {})
            ok = b is not None and all(f["ok"] for f in b["files"].values())
            r.update(classification="NETWORK_PASS_EXISTING" if ok else "BLOCKED_INPUT_MISSING",
                     graph_path=os.path.dirname(b["files"]["PROJECTION_EDGES.parquet"]["path"]) if b else "",
                     graph_files_sha256_verified=ok,
                     graph_files_sha256=json.dumps({k: v["actual"] for k, v in b["files"].items()}) if b else "",
                     network_fingerprint_sha256=b["network_fp"] if b else "",
                     node_count=g.get("node_count", ""), edge_count=g.get("edge_count", ""),
                     fingerprint_gate_status=g.get("status", ""),
                     raw_inputs_sha256_status=raw_status(raw_files["assignee"]),
                     unblock_requirement="Binary core: none. Variant cells (count/fractional/weighted/second-type, 2016-label rows with NETWORK gate) need a separately fingerprinted variant graph derived from the hashed PROJECTION_EDGES.shared_patent_count / INCIDENCE.parquet in this folder (deterministic, offline).",
                     notes=("window label '2016' is an alias of year_2016; " if win == "2016" else "") +
                           "count weights (shared_patent_count) and team sizes (INCIDENCE.parquet) are in the same hashed folder but are NOT in P0 load_assignee_binary_graph(); no variant fingerprint yet")
        elif layer == "assignee_patent_incidence":
            b = binding.get(cw)
            inc = b["files"].get("INCIDENCE.parquet") if b else None
            r.update(classification="BUILDABLE_DEFINITION_FROZEN_INPUTS_LOCAL",
                     graph_path=inc["path"] if inc else "", graph_files_sha256_verified=bool(inc and inc["ok"]),
                     graph_files_sha256=inc["actual"] if inc else "",
                     node_count=graphs.get(cw, {}).get("node_count", ""),
                     est_incidence_rows=graphs.get(cw, {}).get("incidence_rows", ""),
                     fingerprint_gate_status="NO_INCIDENCE_LAYER_FINGERPRINT (incidence file is hash-bound only as part of the projection binding)",
                     raw_inputs_sha256_status=raw_status(raw_files["assignee"]),
                     est_peak_memory_gb=round(int(graphs.get(cw, {}).get("incidence_rows", 0) or 0) * 48 / 1e9 + 0.2, 2),
                     est_build_minutes=0.5,
                     unblock_requirement="Write a native-incidence fingerprint receipt for the existing hashed INCIDENCE.parquet (no rebuild), then resource preflight per method",
                     notes="2016 native assignee BC18 already computed (native_two_mode/NATIVE_TWO_MODE_RECEIPT.json) but on pilot-era inputs; production binding still required")
        elif layer.startswith("CPC_"):
            note = ""
            if cw == "year_2016" and layer == "CPC_group_projection":
                note = f"existing 2016 artifact cpc/group/projection_binary_csr.npz sha256={cpc2016['group']} (163,939 nodes; 8,339,697 edges) built from pilot TSV whose 2,578,742 rows match staged decade CPC_CURRENT 2016 (parity PASS) - rebind candidate, not production-fingerprinted"
            if cw == "year_2016" and layer == "CPC_subclass_projection":
                note = f"existing 2016 artifact cpc/subclass/projection_binary_csr.npz sha256={cpc2016['subclass']} (665 nodes; 42,309 edges) - rebind candidate"
            if layer == "CPC_group_projection":
                note += ("; " if note else "") + "JS7 (JS_seven_binary_O1/JS_seven_count_O1) cells on this layer are BLOCKED_RESOURCE (high-degree CPC subgroup nodes; 2016 max degree 11,044; blockwise V4 preflight 32/40 egos censored at bound) - graph build itself is not the blocker"
            r.update(classification="BUILDABLE_DEFINITION_FROZEN_INPUTS_LOCAL",
                     fingerprint_gate_status="BLOCKED_LAYER_OR_VARIANT_FINGERPRINT_MISSING",
                     raw_inputs_sha256_status=raw_status(raw_files["CPC"]),
                     unblock_requirement=("Write window-generic CPC builder reading staged decade CPC_CURRENT parquet (port build_cpc.py), build + fingerprint + parity vs 2016 artifact"
                                          if layer != "CPC_patent_incidence" else
                                          "Concatenate staged yearly CPC_CURRENT incidence for the window and write a fingerprint receipt (no projection)"),
                     notes=note + ("; queue layer name says 'group' but frozen artifact unit is the CPC subgroup symbol (see CPC_SUBGROUP_UNIT_AUDIT)" if layer == "CPC_group_projection" else
                                   "; queue cell does not name hierarchy level - bind to subgroup symbol (contract s2) or register a subclass incidence variant" if layer == "CPC_patent_incidence" else ""))
        elif layer == "citation_directed":
            r.update(classification="BUILDABLE_DEFINITION_FROZEN_INPUTS_LOCAL",
                     fingerprint_gate_status="BLOCKED_LAYER_OR_VARIANT_FINGERPRINT_MISSING",
                     raw_inputs_sha256_status=raw_status(raw_files["citation"]),
                     unblock_requirement="Confirm queue cell binds to the internal-window primary boundary (pilot precedent) with historical-target and time-order-filter graphs as separately named variants; port run_citation.py to windows; build + fingerprint",
                     notes="2016 internal graph exists (citation/INTERNAL_2016_UNIQUE_EDGES.parquet, 10,580 edges; historical 5,624,467 edges) from the same g_us_patent_citation sha; rebind candidate for 2016" if cw == "year_2016" else "")
        elif layer.startswith("inventor_"):
            r.update(classification="BUILDABLE_DEFINITION_FROZEN_INPUTS_LOCAL",
                     fingerprint_gate_status="BLOCKED_COHORT_OR_NETWORK_FINGERPRINT_NOT_BUILT; INVENTOR_FILE_SOURCE_VERIFIED",
                     raw_inputs_sha256_status=raw_status(raw_files["inventor"]),
                     unblock_requirement="Write inventor staging (extend decade_data/prepare_inputs.py pattern) + incidence/projection builder; build + fingerprint; copy/pin the inventor ZIP path (currently in Downloads)",
                     notes="release identity: adjudication-correction recorded PRESENT_CRC_PASS_RELEASE_IDENTITY_UNVERIFIED; latest queue gate says INVENTOR_FILE_SOURCE_VERIFIED")
        rows.append(r)

    fields = ["network_layer", "queue_window_label", "canonical_window", "grant_years", "queue_cells", "queue_cells_with_NETWORK_gate",
              "classification", "network_variant", "graph_path", "graph_files_sha256_verified", "graph_files_sha256",
              "network_fingerprint_sha256", "node_count", "edge_count", "fingerprint_gate_status", "cohort_id",
              "cohort_fingerprint_sha256", "definition_rule", "directed", "weight_rule", "definition_source", "raw_inputs",
              "raw_inputs_sha256_status", "staged_inputs", "builder", "est_incidence_rows", "est_entities", "est_edges_upper",
              "est_peak_memory_gb", "est_build_minutes", "resource_flag", "cost_basis", "unblock_requirement", "notes"]
    with open(os.path.join(reg_dir, "VALIDATED_NETWORK_INPUT_MANIFEST.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print("manifest rows", len(rows), Counter(r["classification"] for r in rows))
    build_blockers(queue, methods, reg_dir)


# --------------------------------------------------------------------------- blocker register
JS7_METHODS = {"JS_seven_binary_O1", "JS_seven_count_O1"}
NEEDS_EXTRA_INPUT = {"constraint_count", "constraint_fractional", "association_strength", "O_over_E_independence",
                     "cosine", "Jaccard", "inclusion_index"}


def classify_row(q: dict, methods: dict) -> tuple[str, str]:
    st, gates, layer, mid = q["status_after_p1"], q["current_blocking_gates"], q["network_layer"], q["method_id"]
    if st == "ACCEPTED_PRODUCTION_RESULT":
        return "ACCEPTED", ""
    if st == "REUSE_ACCEPTED":
        return "REUSE", ""
    if st == "NOT_APPLICABLE":
        return "NOT_APPLICABLE", ""
    if "COHORT" in gates:
        return "COHORT_NOT_BUILT_OR_DEFINITION_NOT_FROZEN", ""
    if layer == "CPC_group_projection" and mid in JS7_METHODS:
        return "BLOCKED_RESOURCE_JS7_CPC_SUBGROUP_HIGH_DEGREE", ""
    if gates == "RESOURCE;EXECUTOR" and layer == "assignee_projection":
        status = methods.get(mid, {}).get("closure_validation_status", "NOT_IN_REGISTRY")
        if status == LANE_GATE:
            sub = "NEEDS_WEIGHT_OR_COOCCURRENCE_INPUT" if mid in NEEDS_EXTRA_INPUT else "BINARY_GRAPH_SUFFICIENT"
            return "EXECUTOR_ONLY_LANE_GATE_ELIGIBLE", sub
        return "EXECUTOR_ONLY_LANE_BLOCKED_REQUIRING_METHOD_DECISION", status
    if "NETWORK" in gates and "METHOD" in gates:
        return "METHOD_GATE_AND_NETWORK_FINGERPRINT_MISSING", ""
    if "NETWORK" in gates:
        if layer == "assignee_projection":
            return "NETWORK_VARIANT_FINGERPRINT_MISSING", ""
        return "NETWORK_FINGERPRINT_MISSING", ""
    if "METHOD" in gates:
        return "METHOD_GATE", ""
    return "OTHER_" + gates.replace(";", "_"), ""


BLOCKER_TEXT = {
    "ACCEPTED": ("Accepted production result (25 P0 local_constraint + 25 P1 RSH_weighted)", "none", "yes", "no"),
    "REUSE": ("Exact external binding to accepted historical receipt (PASS_EXACT_EXTERNAL_BINDING)", "none", "yes", "no"),
    "NOT_APPLICABLE": ("Method domain does not apply to this layer (e.g. undirected formula on citation_directed)", "none (permanent)", "yes", "no"),
    "EXECUTOR_ONLY_LANE_GATE_ELIGIBLE": ("Network+cohort+method gates PASS; only executor and per-cell resource preflight missing",
                                         "Hash-bound plugin + oracle + 2016 double-run pilot via offline supervisor (handled by separate agent)", "yes", "no"),
    "EXECUTOR_ONLY_LANE_BLOCKED_REQUIRING_METHOD_DECISION": ("Queue method gate PASS but registry closure_validation_status is not PASS_METHOD_SPECIFIC",
                                                             "Method-specific closure (source oracle + boundary tests) or explicit human acceptance of the carried/restricted status", "no", "yes"),
    "METHOD_GATE": ("Network OK (assignee core) but method_validation_gate BLOCKED (source ambiguity / no direct formula / unspecified parameters) or MULTI_METHOD placeholder",
                    "Method source adjudication / parameter freeze; expand MULTI_METHOD rows", "no", "yes"),
    "METHOD_GATE_AND_NETWORK_FINGERPRINT_MISSING": ("Both method gate BLOCKED and layer/window network fingerprint missing",
                                                    "Method decision first, then build+fingerprint layer", "no", "yes"),
    "NETWORK_FINGERPRINT_MISSING": ("Method gate PASS; layer/window graph not built or not fingerprinted",
                                    "Build window graph from local verified raw/staged inputs, fingerprint, resource preflight, executor", "yes", "no"),
    "NETWORK_VARIANT_FINGERPRINT_MISSING": ("Assignee binary core exists but the method needs a weighted/variant graph not fingerprinted (2016-labelled rows)",
                                            "Derive variant from hashed PROJECTION_EDGES/INCIDENCE parquet and fingerprint it", "yes", "no"),
    "BLOCKED_RESOURCE_JS7_CPC_SUBGROUP_HIGH_DEGREE": ("JS seven-term on CPC subgroup-code projection: 2016 estimate ~3.8e11 nested iterations; blockwise V4 kernel censored 32/40 high-degree egos at 2 s/ego bound",
                                                      "Accept a bounded/blockwise kernel with larger per-ego budget or a different exact algorithm; also needs CPC graph build", "no", "yes"),
    "COHORT_NOT_BUILT_OR_DEFINITION_NOT_FROZEN": ("Matched/general controls (no frozen matching design, D03) and all-category universe (not built, D04)",
                                                  "Human design decision for matching; define + build all-category cohort", "no", "yes"),
}


def build_blockers(queue: list[dict], methods: dict, reg_dir: str) -> None:
    agg = defaultdict(lambda: {"cells": 0, "methods": set(), "windows": set(), "detail": Counter()})
    for q in queue:
        cls, detail = classify_row(q, methods)
        gate = q["current_blocking_gates"] or "(blank)"
        a = agg[(cls, gate, q["network_layer"], detail)]
        a["cells"] += 1
        a["methods"].add(q["method_id"])
        a["windows"].add(q["window"])
    rows = []
    for (cls, gate, layer, detail), a in sorted(agg.items()):
        reason, unblock, offline, human = BLOCKER_TEXT.get(cls, ("", "", "", ""))
        if cls == "EXECUTOR_ONLY_LANE_GATE_ELIGIBLE" and detail == "NEEDS_WEIGHT_OR_COOCCURRENCE_INPUT":
            reason += "; plugin also needs count/fractional weights or co-occurrence counts that are NOT in P0 load_assignee_binary_graph() but exist hash-bound in temporal_assignee/windows/<w>/ (PROJECTION_EDGES.shared_patent_count, INCIDENCE.parquet)"
        if cls == "EXECUTOR_ONLY_LANE_BLOCKED_REQUIRING_METHOD_DECISION":
            reason += f" (registry status: {detail})"
        if cls == "ACCEPTED" and gate != "(blank)":
            reason += "; NOTE current_blocking_gates text is stale for these accepted rows (not cleared by P1 v3c queue update)"
        rows.append({"blocker_class": cls, "sub_class": detail, "gate": gate, "network_layer": layer,
                     "method_id_count": len(a["methods"]), "window_count": len(a["windows"]), "cell_count": a["cells"],
                     "method_ids": ";".join(sorted(a["methods"])) if len(a["methods"]) <= 25 else f"{len(a['methods'])} methods",
                     "exact_reason": reason, "unblock_requirement": unblock,
                     "can_be_done_offline_deterministically": offline, "needs_human_or_method_decision": human})
    total = sum(r["cell_count"] for r in rows)
    assert total == len(queue) == 12997, total
    with open(os.path.join(reg_dir, "BLOCKER_REGISTER.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    summary = Counter()
    for r in rows:
        summary[r["blocker_class"]] += r["cell_count"]
    print("blocker classes", dict(summary), "total", total)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
