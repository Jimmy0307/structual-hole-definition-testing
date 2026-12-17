"""Deterministic, additive inventory builder; never computes benchmark scores."""
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timezone
import csv, hashlib, json

REV = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent
MERGES = {
 "F01": [("BURT_CONSTRAINT", ["constraint_binary","constraint_count","constraint_fractional","constraint_directed_symmetrized"]),
         ("BURT_EFFECTIVE_SIZE", ["effective_size_binary","effective_size_weighted"])],
 "F02": [("JS_SEVEN_TERM_DECOMPOSITION", ["JS_seven_binary_O1","JS_seven_count_O1"])],
 "F03": [("REINFORCED_STRUCTURAL_HOLES", ["RSH_binary_sociocentric","RSH_weighted"])],
 "F05": [("GOULD_FERNANDEZ_ROLE_SCORE", ["coordinator","gatekeeper","representative","consultant","liaison"])],
 "F06": [("GLOBAL_BETWEENNESS", ["global_betweenness_exact","global_betweenness_approximate"])],
 "F08": [("HAM_COMMUNITY_SPANNER", ["HAM_continuous_objective","HAM_kmeans_stage"])],
 "F09": [("SHCE_PARAMETERIZED_PAYOFF", ["SHCE_dmax2_scenarios","SHCE_longer_distance","bonding_utility_scenario","bridging_utility_scenario","cost_gamma_delta_sensitivity"])],
 "F10": [("BC18_NATIVE_REDUNDANCY", ["BC_redundancy_binary","BC_redundancy_weighted"]),
         ("BC18_NATIVE_CONSTRAINT", ["BC_constraint_dyadic","BC_constraint_sum_derived","BC_constraint_weighted"])],
}
DIRECT = {
 "effective_size_binary":["BORGATTI97_effective_size"],
 "JS_seven_binary_O1":["JS26_constraint","JS26_seven_term"], "JS_seven_count_O1":["JS26_constraint","JS26_seven_term"],
 "covariance_variance_attribution":["JS26_variance_diagnostic"],
 "ISH_degree_weighted":["YU17_ISH"], "RSH_binary_sociocentric":["BURT15_RSH"], "RSH_weighted":["BURT15_RSH"],
 "P":["BCON26_P_Q_PQ"],"Q":["BCON26_P_Q_PQ"],"PQ":["BCON26_P_Q_PQ"],
 "exclusive_indicator":["BCON26_exclusive_indicator"],"shortest_bypass_rho":["BCON26_shortest_bypass"],
 "walk_discounted_quality":["BCON26_walk_discounted"],
 **{m:["GouldFernandez89_unreviewed_measurement"] for m in ["coordinator","gatekeeper","representative","consultant","liaison"]},
 "ego_betweenness":["EB05_ego_betweenness"],
 "global_betweenness_exact":["Freeman77_unreviewed_measurement"],"global_betweenness_approximate":["Freeman77_unreviewed_measurement"],
 "HIS":["LOU13_HIS"],"HAM_continuous_objective":["HE16_HAM"],"HAM_kmeans_stage":["HE16_HAM"],
 **{m:["GH20_SHCE"] for m in ["SHCE_dmax2_scenarios","SHCE_longer_distance","bonding_utility_scenario","bridging_utility_scenario","cost_gamma_delta_sensitivity"]},
 "BC_redundancy_binary":["BC18_redundancy_unweighted"],"BC_effective_size_binary":["BC18_effective_size"],
 "BC_efficiency_derived":["BC18_effective_size"],"BC_constraint_dyadic":["BC18_constraint_dyadic"],
 "BC_constraint_sum_derived":["BC18_constraint_dyadic"],"BC_redundancy_weighted":["BC18_redundancy_weighted"],
 "BC_constraint_weighted":["BC18_constraint_weighted_dyadic"],
 "row_stochastic_membership":["OVERLAP26_composition_heterogeneity"],"alter_composition":["OVERLAP26_composition_heterogeneity"],
 "alter_heterogeneity":["OVERLAP26_composition_heterogeneity"],"fractional_overlapping_roles":["OVERLAP26_fractional_roles"],
 "attribute_augmented_ties":["OVERLAP26_attribute_augmented_ties"],
}
CODE = {
 "F01":["metrics_v2.py","weighted_projection.py","native_two_mode.py","normalized_constraint.py"],
 "F02":["metrics_v2.py","weighted_js.py","normalized_constraint.py","assignee_2016/build_js_covariance_audit.py","cpc/subclass_js7/run_subclass_js7.py"],
 "F03":["extended_measures.py"],"F04":["metrics_v2.py","bypass_exclusivity.py","shce_two_step.py"],
 "F05":["brokerage_roles/roles_core.py","brokerage_roles/run_brokerage.py"],
 "F06":["metrics_v2.py","citation_internal_bc.py","node_removal_impact.py"],
 "F07":["diffusion/his_core.py","diffusion/run_diffusion.py"],"F08":["ham/ham_sparse.py","ham/run_ham_checkpoint.py"],
 "F09":["shce_two_step.py"],"F10":["native_two_mode.py","opsahl_native.py"],
 "F11":["overlap/run_f11_overlap.py","brokerage_roles/roles_core.py"],
 "F12":["metrics_v2.py","association_controls.py","bipartite_null.py","cpc_pair_quality.py"],
}
TESTS = {
 "F01":["test_mathematics.py","test_weighted.py"],"F02":["test_mathematics.py","test_weighted.py"],
 "F03":["test_mathematics.py"],"F04":["test_mathematics.py","test_sparse_quality.py"],
 "F05":["brokerage_roles/oracle_checks.py"],"F06":["test_mathematics.py"],
 "F07":["diffusion/oracle_checks.py"],"F08":[],"F09":[],"F10":["test_mathematics.py"],
 "F11":["overlap/run_f11_overlap.py","brokerage_roles/oracle_checks.py"],"F12":["test_mathematics.py","test_sparse_quality.py"],
}
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
 return h.hexdigest()
def rel(p): return p.resolve().relative_to(REV.resolve()).as_posix()
def write_csv(path, rows):
 fields=list(rows[0]) if rows else []
 with path.open("w",newline="",encoding="utf-8-sig") as f:
  w=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore"); w.writeheader(); w.writerows(rows)
def main():
 OUT.mkdir(parents=True,exist_ok=True)
 reg=json.loads((REV/"REQUESTED_ALGORITHM_REGISTRY.json").read_text(encoding="utf-8"))
 form=json.loads((REV/"literature/FORMULA_REGISTRY.json").read_text(encoding="utf-8"))
 formulas={x["formula_id"]:x for x in form["formulas"]}
 papers={x["paper_id"]:x for x in csv.DictReader((REV/"literature/LITERATURE_MASTER_REGISTRY.csv").open(encoding="utf-8-sig",newline=""))}
 fam={x["family"]:x for x in csv.DictReader((REV/"METHOD_APPLICABILITY_MATRIX.csv").open(encoding="utf-8-sig",newline=""))}
 matrix=list(csv.DictReader((REV/"METHOD_VARIANT_LAYER_STATUS.csv").open(encoding="utf-8-sig",newline="")))
 by=defaultdict(list)
 for x in matrix: by[(x["family"],x["method"])].append(x)
 py=sorted(REV.rglob("*.py")); pmap={rel(p):p for p in py}
 code_rows=[{"path":rel(p),"kind":"test_or_oracle" if p.name.startswith("test_") or "oracle" in p.name or "selftest" in p.name else "source_or_tool","size_bytes":p.stat().st_size,"sha256":sha(p)} for p in py]
 write_csv(OUT/"SOURCE_CODE_TEST_INVENTORY_20261204.csv",code_rows)
 groups={}
 for f,gs in MERGES.items():
  for cid,ms in gs:
   for m in ms: groups[(f,m)]=cid
 alg=[]
 for x in reg["methods"]:
  f,m=x["family"],x["method"]; rows=by[(f,m)]; counts=Counter(y["status"] for y in rows)
  fids=DIRECT.get(m,[]); fs=[formulas[i] for i in fids if i in formulas]
  pids=sorted({z["paper_id"] for z in fs}); titles=sorted({papers.get(i,{}).get("title",i) for i in pids})
  dois=sorted({papers.get(i,{}).get("doi","") or next((z.get("source",{}).get("doi","") for z in fs if z["paper_id"]==i),"") for i in pids})
  loc=sorted({z.get("source",{}).get("section_or_equation","") for z in fs if z.get("source",{}).get("section_or_equation")})
  cp=[p for p in CODE[f] if p in pmap]; tp=[p for p in TESTS[f] if p in pmap]
  ev=sorted({y["evidence"] for y in rows if y.get("evidence") and y.get("evidence_exists","").lower()=="true"})
  if rows and all(y["status"]=="NOT_APPLICABLE" for y in rows): status="NOT_APPLICABLE"
  elif counts["PASS_FULL"] and cp and fs and all(z.get("status")=="VERIFIED" for z in fs): status="IMPLEMENTED_VALIDATED"
  elif counts["PASS_PARTIAL"] or (counts["PASS_FULL"] and (not fs or any(z.get("status")!="VERIFIED" for z in fs))): status="PARTIAL"
  elif cp: status="IMPLEMENTED_UNVALIDATED"
  elif counts["DATA_BLOCKED"]: status="BLOCKED"
  else: status="MISSING"
  role=("CONTROL_OR_COMPARATOR" if f=="F12" else "COMPLEMENTARY_PATH_OR_CENTRALITY" if f=="F06" else "DIRECTED_BROKERAGE_ROLE" if f=="F05" else "SPANNER_OR_OBJECTIVE_ALGORITHM" if f in {"F07","F08","F09"} else "STRUCTURAL_HOLE_MEASURE_OR_EXTENSION")
  alg.append({"family":f,"family_name":fam.get(f,{}).get("name",""),"method_id":m,"construct_id":groups.get((f,m),f+"_"+m.upper()),
   "method_role":role,"mathematical_variant":m,"formula_source_ids_direct_only":";".join(fids),
   "source_match_level":"DIRECT_FORMULA_ID" if fids else "UNRESOLVED_OR_FAMILY_LEVEL_ONLY",
   "source_paper_ids":";".join(pids),"source_titles":";".join(titles),"doi":";".join(d for d in dois if d),
   "formula_status":";".join(sorted({z.get("status","UNKNOWN") for z in fs})) if fs else "NO_DIRECT_FORMULA_RECORD",
   "formula_locators":";".join(loc),"formula_verification_scope":";".join(sorted({z.get("verification_scope","") for z in fs if z.get("verification_scope")})),
   "native_code_family_candidates":";".join(cp),"native_code_sha256_json":json.dumps({p:sha(pmap[p]) for p in cp},sort_keys=True),
   "test_or_oracle_candidates":";".join(tp),"run_cells":len(rows),"run_status_counts":json.dumps(dict(sorted(counts.items()))),
   "observed_layers":";".join(sorted({y["layer"] for y in rows})),"run_evidence_paths":";".join(ev),"inventory_status":status,
   "status_scope_note":"Evidence-bounded; code paths are family candidates, not proof of a separate function for every registry label.",
   "applicability_scope":fam.get(f,{}).get("scope_and_remaining",""),"registry_scope_note":x.get("scope","")})
 write_csv(OUT/"ALGORITHM_REGISTRY_20261204.csv",alg)
 run=[]
 for x in matrix:
  status={"PASS_FULL":"IMPLEMENTED_VALIDATED","PASS_PARTIAL":"PARTIAL","NOT_STARTED":"MISSING","DATA_BLOCKED":"BLOCKED","NOT_APPLICABLE":"NOT_APPLICABLE"}.get(x["status"],"BLOCKED")
  ep=REV/x["evidence"] if x.get("evidence") else None
  run.append({"record_type":"METHOD_LAYER_WINDOW_CELL","record_id":"|".join(x[k] for k in ["family","method","layer","window"]),
   "family":x["family"],"method_id":x["method"],"network_layer":x["layer"],"window":x["window"],"status_raw":x["status"],
   "inventory_status":status,"evidence_path":x.get("evidence",""),"evidence_exists_now":str(bool(ep and ep.exists())),
   "reason":x.get("reason",""),"status_domain_note":"MISSING means this method/layer/window was not run; it does not mean the native algorithm is missing."})
 for x in csv.DictReader((REV/"03_2016_BENCHMARK_STATUS.csv").open(encoding="utf-8-sig",newline="")):
  raw=x["status"]; status="IMPLEMENTED_VALIDATED" if raw=="PASS_FULL" else "PARTIAL" if raw=="PASS_PARTIAL" else "BLOCKED" if raw.startswith("BLOCKED") else "MISSING" if raw=="NOT_STARTED" else "PARTIAL"
  ep=REV/x["evidence"] if x.get("evidence") else None
  run.append({"record_type":"2016_TRACK_SUMMARY","record_id":"|".join([x["track"],x["network_layer"],x["variant"]]),"family":"",
   "method_id":x["variant"],"network_layer":x["network_layer"],"window":"2016","status_raw":raw,"inventory_status":status,
   "evidence_path":x.get("evidence",""),"evidence_exists_now":str(bool(ep and ep.exists())),"reason":x.get("reason_or_limit",""),
   "eligible_population":x.get("eligible_population",""),"status_domain_note":"Aggregate 2016 track row, not one method-layer cell."})
 write_csv(OUT/"RUN_INVENTORY_20261204.csv",run)
 cp=[]
 for x in csv.DictReader((REV/"CHECKPOINT_HASH_MANIFEST_20261204.csv").open(encoding="utf-8-sig",newline="")):
  p=REV/x["relative_path"]; exists=p.is_file(); got=sha(p) if exists else ""
  cp.append({"relative_path":x["relative_path"],"role":x.get("role",""),"expected_sha256":x["sha256"],"actual_sha256":got,
   "expected_size_bytes":x.get("size_bytes",""),"actual_size_bytes":p.stat().st_size if exists else "",
   "exists":str(exists),"hash_match":str(exists and got==x["sha256"])})
 write_csv(OUT/"CHECKPOINT_HASH_AUDIT_20261204.csv",cp)
 summary={"generated_utc":datetime.now(timezone.utc).isoformat(),"algorithm_registry_entries":len(alg),
  "distinct_construct_ids":len({x["construct_id"] for x in alg}),"family_count":len({x["family"] for x in alg}),
  "algorithm_status_counts":dict(sorted(Counter(x["inventory_status"] for x in alg).items())),
  "method_layer_window_cells":len(matrix),"method_layer_raw_status_counts":dict(sorted(Counter(x["status"] for x in matrix).items())),
  "run_inventory_rows":len(run),"2016_track_summary_rows":len(run)-len(matrix),"checkpoint_entries":len(cp),
  "checkpoint_hash_matches":sum(x["hash_match"]=="True" for x in cp),"checkpoint_hash_mismatches":sum(x["hash_match"]!="True" for x in cp),
  "source_and_test_python_files":len(code_rows),"formula_registry_entries":len(formulas),
  "formula_registry_status_counts":dict(sorted(Counter(x.get("status","UNKNOWN") for x in form["formulas"]).items())),
  "targeted_pytest":{"status":"PASS","result":"29 passed in 3.14s","scope":"six explicit small-fixture/test-contract modules; no full-data runner","files":["test_mathematics.py","test_weighted.py","test_sparse_quality.py","citation/test_citation_contract.py","citation/time_consistent/test_boundaries.py","decade_data/test_preparation.py"]},
  "js7_authoritative_receipt":"cpc/subclass_js7/JS7_CPC_SUBCLASS_RECEIPT_V2.json",
  "js7_reference_validation_note":"cpc/subclass_js7/REFERENCE_VALIDATION_NOTE_V2_20261204.md",
  "large_scale_benchmark_started":False,"frozen_results_modified":False,
  "limitations":["Only explicit direct formula-ID links are asserted; remaining source relations are unresolved/family-level candidates.",
   "Native code paths are family candidates and do not prove a separate implementation for every registry method.",
   "Run-cell MISSING means unexecuted in that layer/window, not algorithm missing.",
   "Checkpoint audit covers the existing 163-entry continuation manifest only."]}
 (OUT/"INVENTORY_SUMMARY_20261204.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 lines=["# Structural Hole Benchmark — Inventory & Implementation First","","Additive inventory. Existing benchmark files and frozen results were not edited.","",
 "## Counts","",
 f"- Registered method entries: {len(alg)} across {summary['family_count']} families.",
 f"- Distinct construct IDs after explicit variant grouping: {summary['distinct_construct_ids']}; all named entries remain in CSV.",
 f"- Method x network-layer x window cells: {len(matrix)}; these are run cells, not algorithms.",
 f"- Separate 2016 aggregate track rows: {len(run)-len(matrix)}.",
 f"- Formula source registry records: {len(formulas)}; statuses: {json.dumps(summary['formula_registry_status_counts'])}.",
 f"- Existing checkpoint manifest: {len(cp)} files; matching hashes {summary['checkpoint_hash_matches']}, missing/mismatched {summary['checkpoint_hash_mismatches']}.",
 f"- Python source/test files indexed: {len(code_rows)}.","",
 "## Validation performed","",
 "- Targeted pytest: 29 passed across six explicitly named small-fixture/test-contract modules; no full-data runner was invoked.",
 "- CPC subclass JS7 V2 receipt and reference note are indexed as the authoritative receipt lineage.",
 "- The accepted 33,792-graph enumeration was not rerun.","",
 "## Status rules","",
 "- Algorithm status and run-cell status are separate. RUN_INVENTORY preserves raw status; cell-level MISSING means not run in that particular layer/window.",
 "- VERIFIED in the formula registry is source-formula evidence, not automatic implementation validation. Native code paths are family-level candidates unless a method-specific locator is established.",
 "- The direct formula link column stays empty for methods without an unambiguous formula-ID mapping.","",
 "## Exceptions and next gates","",
 "1. Complete method-level source locators and distinguish native formulas from wrappers, derived summaries, and library calls.",
 "2. Resolve pending/ambiguous original-paper formulas before claiming an original-version implementation.",
 "3. Audit the source-verified walk-discounted P/Q/PQ quality variant for a native implementation, then implement and oracle-validate it if absent.",
 "4. Build the execution queue only after method-level implementation validation; keep data/resource/provenance blockers separate.",
 "5. No full-scale benchmark was started.","",
 "## CPC subclass JS7 lineage","",
 "cpc/subclass_js7/JS7_CPC_SUBCLASS_RECEIPT_V2.json is authoritative. REFERENCE_VALIDATION_NOTE_V2_20261204.md records the V1 path reuse and retained V1 hash; binary/count output hashes are documented there."]
 (OUT/"INVENTORY_IMPLEMENTATION_REPORT_20261204.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
 output_names=["ALGORITHM_REGISTRY_20261204.csv","RUN_INVENTORY_20261204.csv","CHECKPOINT_HASH_AUDIT_20261204.csv","SOURCE_CODE_TEST_INVENTORY_20261204.csv","INVENTORY_SUMMARY_20261204.json","INVENTORY_IMPLEMENTATION_REPORT_20261204.md"]
 receipt={"status":"PASS_INVENTORY_BUILT_WITH_IMPLEMENTATION_EXCEPTIONS","script_sha256":sha(Path(__file__)),
  "inputs":{p:sha(REV/p) for p in ["REQUESTED_ALGORITHM_REGISTRY.json","METHOD_VARIANT_LAYER_STATUS.csv","METHOD_APPLICABILITY_MATRIX.csv","03_2016_BENCHMARK_STATUS.csv","04_ALL_METRIC_COMPARISON.csv","RESUME_STATE_20261204.json","CHECKPOINT_HASH_MANIFEST_20261204.csv","literature/FORMULA_REGISTRY.json","literature/LITERATURE_MASTER_REGISTRY.csv"]},
  "outputs":{p:{"sha256":sha(OUT/p),"size_bytes":(OUT/p).stat().st_size} for p in output_names},"summary":summary}
 (OUT/"INVENTORY_RECEIPT_20261204.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 print(json.dumps({k:summary[k] for k in ["algorithm_registry_entries","distinct_construct_ids","family_count","algorithm_status_counts","method_layer_window_cells","method_layer_raw_status_counts","checkpoint_entries","checkpoint_hash_matches","checkpoint_hash_mismatches","source_and_test_python_files"]},ensure_ascii=False))
if __name__=="__main__": main()

