"""Complete crosswalk, provenance and implementation-first addenda."""
from pathlib import Path
from collections import Counter, defaultdict
import csv,hashlib,json

REV=Path(__file__).resolve().parents[1]
CANON=REV.parent
OUT=Path(__file__).resolve().parent
CHECK=OUT/"CHECKPOINT_HASH_AUDIT_20261204.csv"
EXACT={
 "F03|RSH_weighted":("weighted_rsh.py","test_confirmed_variants.py","IMPLEMENTED_VALIDATED"),
 "F04|walk_discounted_quality":("walk_discounted_quality.py","test_walk_discounted_quality.py","IMPLEMENTED_VALIDATED"),
 "F08|HAM_kmeans_stage":("ham_kmeans_stage.py","test_confirmed_variants.py","PARTIAL"),
 "F09|SHCE_longer_distance":("shce_geodesic.py","test_confirmed_variants.py","IMPLEMENTED_VALIDATED"),
 "F10|BC_constraint_dyadic":("bc18_constraint_dyadic.py","test_existing_verified_cores.py","IMPLEMENTED_VALIDATED"),
 "F10|BC_redundancy_weighted":("bc18_weighted_two_mode.py","test_confirmed_variants.py","IMPLEMENTED_VALIDATED"),
 "F10|BC_constraint_weighted":("bc18_weighted_two_mode.py","test_confirmed_variants.py","IMPLEMENTED_VALIDATED"),
 "F11|attribute_augmented_ties":("attribute_augmented_ties.py","test_confirmed_variants.py","IMPLEMENTED_VALIDATED"),
}
EXISTING_EXACT={
 "F07|HIS":("diffusion/his_core.py","test_existing_verified_cores.py","IMPLEMENTED_VALIDATED",
  "LOU13_HIS source formula; independent 24-graph/234-step receipt plus this turn's small equation check."),
 "F08|HAM_continuous_objective":("ham/ham_sparse.py","test_existing_verified_cores.py","IMPLEMENTED_VALIDATED",
  "Continuous objective/IRLS core only; HAM_VALIDATION_RECEIPT records small dense-oracle checks and a bounded LCC run. Initialization/default, disconnected-domain, and full F08 gates remain open."),
 "F11|fractional_overlapping_roles":("brokerage_roles/roles_core.py","test_existing_verified_cores.py","IMPLEMENTED_VALIDATED",
  "OVERLAP26 fractional role equation checked by explicit group-product oracle; separate GF hard/partial roles remain distinct."),
}
OVERRIDES={
 "F03|second_type_constraint":("BLOCKED","Original formula/source is not adjudicated in the formula registry."),
 "F06|global_betweenness_approximate":("MISSING","No separate native approximate implementation is located; exact betweenness is not substituted."),
 "F07|MaxD_source_algorithm2":("BLOCKED","Original Algorithm 2 source details remain unresolved; restricted objective is a distinct partial method."),
 "F07|MaxBlock_extension":("BLOCKED","No verified native MaxBlock source formula or implementation contract is available."),
 "F08|SHII":("BLOCKED","Published written SHII ratio conflicts with reported table scale; no formula variant is selected."),
 "F12|assortative_mixing":("BLOCKED","Nominal/attribute mixing definition and directedness are not fixed in the current protocol."),
 "F12|structural_equivalence":("BLOCKED","Similarity definition (profile, correlation, or other) and population boundary are not fixed.")
}
CROSSWALK={
 "oe_two_mode":["O_over_E_independence"],"open_triads_closure":["open_triads","clustering_closure"],
 "burt_effective_size":["effective_size_binary"],"burt_efficiency":["efficiency"],
 "burt_constraint":["constraint_binary","constraint_count","constraint_fractional","constraint_directed_symmetrized"],
 "johnson_sasson_7term":["JS_seven_binary_O1","JS_seven_count_O1","three_term_decomposition","dyadic_component","triadic_quadratic_components","covariance_variance_attribution"],
 "brokerage_P":["P"],"brokerage_Q":["Q"],"brokerage_PQ":["PQ"],
 "brokerage_exclusive_indicator":["exclusive_indicator"],"shortest_bypass":["shortest_bypass_rho","walk_discounted_quality"],
 "opsahl_two_mode_closure":["Opsahl_native_closure"],
 "burchard_cornwell_two_mode":["BC_redundancy_binary","BC_effective_size_binary","BC_efficiency_derived","BC_constraint_dyadic","BC_constraint_sum_derived","BC_redundancy_weighted","BC_constraint_weighted"],
 "gould_fernandez":["coordinator","gatekeeper","representative","consultant","liaison","raw_directed_brokerage","fractional_brokerage","expected_brokerage"],
 "overlapping_groups":["row_stochastic_membership","alter_composition","alter_heterogeneity","fractional_overlapping_roles","attribute_augmented_ties","category_specific_brokerage"],
 "betweenness":["global_betweenness_exact","global_betweenness_approximate","ego_betweenness"],
 "articulation":["articulation","bridges","alternative_shortest_paths","node_removal_connectivity"],
 "degree_strength_controls":["degree","strength","density"],
}
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def write_csv(path,rows):
 with path.open("w",newline="",encoding="utf-8-sig") as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]) if rows else []);w.writeheader();w.writerows(rows)
def main():
 # Method-level exact code locators supersede broad family candidates.
 ap=OUT/"ALGORITHM_REGISTRY_20261204.csv"
 alg=list(csv.DictReader(ap.open(encoding="utf-8-sig",newline="")))
 for x in alg:
  key=x["family"]+"|"+x["method_id"]; x["implementation_status_reason"]=x.get("status_scope_note","")
  x["native_method_code_paths"]="";x["native_method_code_sha256"]="";x["method_test_evidence"]="";x["method_test_file_sha256"]="";x["validation_scope"]=""
  if key in EXACT:
   code,test,status=EXACT[key];cp=OUT/code;code_locator="implementation_inventory_20261204/"+code
   tp=OUT/test;scope_note="Exact source formula + small independent/oracle tests; patent-data run remains governed by RUN_INVENTORY."
  elif key in EXISTING_EXACT:
   code,test,status,scope_note=EXISTING_EXACT[key];cp=REV/code;code_locator=code
   tp=OUT/test
  else:
   x["validation_scope"]="No exact method-specific code/test mapping adjudicated in this addendum."
   continue
  x["native_method_code_paths"]=code_locator
  x["native_method_code_sha256"]=sha(cp)
  x["method_test_evidence"]="implementation_inventory_20261204/"+test
  x["method_test_file_sha256"]=sha(tp)
  x["inventory_status"]=status
  x["implementation_status_reason"]=scope_note
  x["validation_scope"]=(scope_note if key in EXISTING_EXACT else
                         ("Exact source formula + small independent/oracle tests; patent-data run remains governed by RUN_INVENTORY."
                          if status=="IMPLEMENTED_VALIDATED" else
                         "Adapter contract tested; source K-means initialization/solver defaults unresolved, so original stage remains partial.")
                         )
 for x in alg:
  key=x["family"]+"|"+x["method_id"]
  if key in OVERRIDES:
   x["inventory_status"],x["implementation_status_reason"]=OVERRIDES[key]
 write_csv(ap,alg)

 # Frozen baseline method registry is a separate versioned inventory, never added
 # to the 88 revision entries as duplicate algorithms.
 base=json.loads((CANON/"01_METHOD_REGISTRY.json").read_text(encoding="utf-8"))
 base_rows=[];cross=[]
 for x in base:
  layers=x.get("eligible_layers",[])
  base_rows.append({"baseline_method_id":x.get("id",""),"family":x.get("family",""),"construct":x.get("construct",""),
   "formula":x.get("formula",""),"denominator":x.get("denominator",""),"eligible_layers":";".join(layers),
   "status_raw":x.get("status",""),"source":x.get("source",""),"not_applicable":x.get("not_applicable","")})
  ms=CROSSWALK.get(x.get("id",""),[])
  cross.append({"baseline_method_id":x.get("id",""),"revision_method_ids":";".join(ms),
   "relation":"CONCEPTUAL_CROSSWALK_ONLY" if ms else "NO_REVISION_METHOD_LINK",
   "equivalence_claim":"No formula equivalence is inferred; inspect Algorithm Registry direct formula IDs and network variants."})
 write_csv(OUT/"BASELINE_METHOD_REGISTRY_20261204.csv",base_rows)
 write_csv(OUT/"METHOD_REGISTRY_CROSSWALK_20261204.csv",cross)

 # Attach baseline source candidates without asserting formula identity.
 base_by_method=defaultdict(list)
 for item in base:
  for mid in CROSSWALK.get(item.get("id",""),[]):
   base_by_method[mid].append(item)
 fdoc=json.loads((REV/"literature/FORMULA_REGISTRY.json").read_text(encoding="utf-8"))
 fby={z["formula_id"]:z for z in fdoc["formulas"]}
 for row in alg:
  candidates=base_by_method.get(row["method_id"],[])
  row["baseline_source_candidate_ids"]=";".join(z["id"] for z in candidates)
  row["baseline_source_candidate_refs"]=";".join(z.get("source","") for z in candidates)
  fids=list(filter(None,row.get("formula_source_ids_direct_only","").split(";")))
  linked_docs=[fby[z] for z in fids if z in fby]
  if linked_docs and all(z.get("status")=="VERIFIED" and z.get("formula") for z in linked_docs):
   row["source_match_level"]="DIRECT_VERIFIED_FORMULA_RECORD"
  elif linked_docs:
   row["source_match_level"]="SOURCE_RECORD_ONLY_FORMULA_PENDING"
  elif candidates:
   row["source_match_level"]="CONCEPTUAL_BASELINE_CROSSWALK"
  else:
   row["source_match_level"]="NO_ADJUDICATED_SOURCE_LINK"
 write_csv(ap,alg)


 # Source inputs: validate existence/size metadata, do not reread multi-GB ZIPs.
 source=json.loads((CANON/"work/source_manifest.json").read_text(encoding="utf-8"))
 source_rows=[]
 for x in source["records"]:
  p=Path(x["local_path"]);exists=p.is_file()
  size=p.stat().st_size if exists else ""
  size_match=(exists and x.get("bytes") is not None and size==x.get("bytes"))
  source_rows.append({"name":x["name"],"source_url":x.get("source_url",""),"local_path":x.get("local_path",""),
   "manifest_status":x.get("status",""),"manifest_bytes":x.get("bytes",""),"actual_exists":str(exists),
   "actual_bytes":size,"size_match":str(bool(size_match)),"manifest_sha256":x.get("sha256",""),
   "hash_rechecked_this_turn":"False","current_status":"SIZE_MATCH_HASH_NOT_RECHECKED" if size_match else "MISSING_OR_SIZE_MISMATCH"})
 write_csv(OUT/"SOURCE_MANIFEST_AUDIT_20261204.csv",source_rows)

 # The 17k-entry artifact manifest spans multi-GB outputs. Check path/size for
 # every row, rehash small files and those already in the separate checkpoint
 # audit; do not force-read the remaining large outputs.
 checkpoint={x["relative_path"]:x for x in csv.DictReader(CHECK.open(encoding="utf-8-sig",newline=""))}
 manifest=json.loads((REV/"ARTIFACT_MANIFEST.json").read_text(encoding="utf-8"))
 artifact_rows=[];hash_bytes=0;deferred_bytes=0
 for x in manifest["entries"]:
  raw=Path(x["path"])
  p=(REV/raw).resolve()
  safe=p.is_relative_to(REV.resolve())
  exists=safe and p.is_file()
  size=p.stat().st_size if exists else ""
  size_match=bool(exists and size==x.get("bytes"))
  expected=x.get("sha256","");actual="";hash_state="NOT_RECHECKED"
  rel=x["path"].replace("\\","/")
  if rel in checkpoint:
   actual=checkpoint[rel]["actual_sha256"]
   if checkpoint[rel]["hash_match"]!="True": hash_state="MISMATCH"
   elif actual==expected: hash_state="MATCH"
   else: hash_state="STALE_ARTIFACT_MANIFEST_CHECKPOINT_CURRENT"
  elif exists and size<=1024*1024:
   actual=sha(p);hash_bytes+=size;hash_state="MATCH" if actual==expected else "MISMATCH"
  elif exists:
   deferred_bytes+=size;hash_state="LARGE_FILE_HASH_NOT_RECHECKED"
  else:
   hash_state="MISSING_OR_UNSAFE_PATH"
  artifact_rows.append({"relative_path":x["path"],"manifest_bytes":x.get("bytes",""),"manifest_sha256":expected,
   "current_exists":str(bool(exists)),"current_bytes":size,"size_match":str(size_match),
   "actual_sha256_if_checked":actual,"hash_recheck_status":hash_state})
 write_csv(OUT/"ARTIFACT_MANIFEST_AUDIT_20261204.csv",artifact_rows)

 # Formula/source tables keep the bibliography, equation record, and methods separate.
 formula_doc=json.loads((REV/"literature/FORMULA_REGISTRY.json").read_text(encoding="utf-8"))
 literature=list(csv.DictReader((REV/"literature/LITERATURE_MASTER_REGISTRY.csv").open(encoding="utf-8-sig",newline="")))
 linked=defaultdict(list)
 for row in alg:
  for fid in filter(None,row.get("formula_source_ids_direct_only","").split(";")):
   linked[fid].append(row["family"]+"|"+row["method_id"])
 formula_rows=[]
 for z in formula_doc["formulas"]:
  src=z.get("source",{})
  formula_rows.append({"formula_id":z.get("formula_id",""),"paper_id":z.get("paper_id",""),
   "direct_method_ids":";".join(sorted(linked.get(z.get("formula_id",""),[]))),
   "status":z.get("status",""),"origin":z.get("origin",""),"verification_scope":z.get("verification_scope",""),
   "construct":z.get("construct",""),"formula":z.get("formula",""),
   "definitions_json":json.dumps(z.get("definitions",{}),ensure_ascii=False,sort_keys=True),
   "assumptions":";".join(z.get("assumptions",[])),"notes":";".join(z.get("notes",[])),
   "doi":src.get("doi",""),"source_sha256":src.get("sha256",""),
   "equation_or_section":src.get("section_or_equation",""),"pdf_pages_1based":json.dumps(src.get("pdf_pages_1based")),
   "page_locator_status":src.get("page_locator_status",""),"preflight_verdict":src.get("preflight_verdict","")})
 write_csv(OUT/"FORMULA_SOURCE_INVENTORY_20261204.csv",formula_rows)
 literature_rows=[]
 for z in literature:
  literature_rows.append({"paper_id":z.get("paper_id",""),"year":z.get("year",""),"authors":z.get("authors",""),
   "title":z.get("title",""),"venue":z.get("venue",""),"doi":z.get("doi",""),
   "doi_status":z.get("doi_status",""),"bibliography_status":z.get("bibliography_status",""),
   "local_pdf_status":z.get("local_pdf_status",""),"source_sha256":z.get("sha256",""),
   "read_scope":z.get("read_scope",""),"page_integrity_status":z.get("page_integrity_status",""),
   "formula_status":z.get("formula_status",""),"formula_ids":z.get("formula_ids",""),
   "formula_scope":z.get("formula_scope",""),"notes":z.get("notes","")})
 write_csv(OUT/"SOURCE_LITERATURE_INVENTORY_20261204.csv",literature_rows)


 # Small frozen baseline source/test file hashes and fingerprints.
 baseline_files=["00_PROTOCOL_FROZEN.md","01_METHOD_REGISTRY.json","02_DATA_SOURCE_AND_VERSION.md","03_SYNTHETIC_ORACLE.md",
  "04_METHOD_COMPARISON_MATRIX.md","05_REAL_DATA_PILOT_README.md","scripts/sh_measures.py","scripts/run_oracle.py",
  "scripts/pilot_2016.py","scripts/patent_inventory.py","scripts/measure_pilot_networks.py","scripts/hash_sources.py","scripts/check_official_access.py","tests/test_oracle.py","work/source_manifest.json"]
 baseline_rows=[]
 for relpath in baseline_files:
  p=CANON/relpath
  baseline_rows.append({"relative_path":relpath,"exists":str(p.is_file()),"size_bytes":p.stat().st_size if p.is_file() else "",
   "sha256":sha(p) if p.is_file() else ""})
 write_csv(OUT/"FROZEN_BASELINE_CODE_PROTOCOL_HASHES_20261204.csv",baseline_rows)

 # Full gated queue: unresolved 2016 cells, every later temporal window,
 # exact skip/reuse records for the accepted assignee core, and subgroup scopes.
 matrix=list(csv.DictReader((REV/"METHOD_VARIANT_LAYER_STATUS.csv").open(encoding="utf-8-sig",newline="")))
 status_by_key={x["family"]+"|"+x["method_id"]:x["inventory_status"] for x in alg}
 windows=[f"year_{y}" for y in range(2016,2026)]+["pooled_2016_2025"]
 windows += [f"rolling3_{y}_{y+2}" for y in range(2016,2024)]
 windows += [f"rolling5_{y}_{y+4}" for y in range(2016,2022)]
 core_methods={
  "F01|constraint_binary","F01|effective_size_binary","F01|efficiency",
  "F02|JS_seven_binary_O1","F04|P","F04|Q","F04|PQ","F04|exclusive_indicator",
  "F12|degree","F12|open_triads","F12|clustering_closure"}
 resume_policy=("Resume only at the exact method × layer × projection × window key after source SHA, formula/version, parameters, and input fingerprint match; write atomically/idempotently and retain failed-attempt receipts.")
 queue=[]
 def add_queue(task_type,queue_id,priority,family,method,layer,window,status_raw,algorithm_status,evidence,reason,gate,readiness,resource_status,resource_estimate,resource_basis):
  queue.append({"queue_id":queue_id,"task_type":task_type,"priority":priority,"family":family,"method_id":method,
   "network_layer":layer,"window":window,"status_raw":status_raw,"algorithm_status":algorithm_status,
   "evidence":evidence,"reason":reason,"entry_gate":gate,"execution_readiness":readiness,
   "resource_estimate_status":resource_status,"resource_estimate":resource_estimate,"resource_basis":resource_basis,
   "checkpoint_resume_policy":resume_policy,"execution_started_this_turn":"False"})
 for x in matrix:
  if x["status"] in {"PASS_FULL","NOT_APPLICABLE"}:continue
  key=x["family"]+"|"+x["method"]
  astatus=status_by_key.get(key,"UNMAPPED")
  if x["status"]=="DATA_BLOCKED":
   priority="BLOCKED_EXTERNAL_DATA";readiness="BLOCKED_DATA";gate="Restore/release source data and verify official vintage, entity resolution, and input hashes."
  elif astatus in {"BLOCKED","MISSING","IMPLEMENTED_UNVALIDATED","PARTIAL","UNMAPPED"}:
   priority="P1_2016_REMAINING_METHODS";readiness="BLOCKED_METHOD_OR_SOURCE";gate="Resolve formula/source or finish native implementation and validation before patent-scale execution."
  else:
   priority="P1_2016_REMAINING_METHODS";readiness="PRELAUNCH_INPUT_AND_RESOURCE_GATES";gate="Freeze exact 2016 inputs/parameters, validate data contract, then run bounded resource preflight."
  resource_status="NOT_ESTIMABLE_UNTIL_DATA_AVAILABLE" if x["status"]=="DATA_BLOCKED" else "PRELAUNCH_PREFLIGHT_REQUIRED"
  estimate="";basis=""
  if x["family"]=="F02" and x["method"]=="JS_seven_binary_O1" and x["layer"]=="CPC_group_projection":
   resource_status="SAMPLED_ESTIMATE_BLOCKS_CURRENT_REFERENCE_RUN"
   estimate="380892998738 approximate nested membership iterations"
   basis="cpc/JS7_RESOURCE_PREFLIGHT_20261204.json; 3000-edge sample; planning estimate only, no CI, not an exact operation count"
   readiness="BLOCKED_RESOURCE_PREFLIGHT"
  add_queue("2016_UNRESOLVED", "|".join([x["family"],x["method"],x["layer"],"2016"]),priority,
   x["family"],x["method"],x["layer"],"2016",x["status"],astatus,x.get("evidence",""),x.get("reason",""),gate,
   readiness,resource_status,estimate,basis)
 # Exact core outputs already exist for these 11 measures across all 25 declared
 # windows. Record them as reuse/skip rows so a later runner does not recalculate.
 for key in sorted(core_methods):
  family,method=key.split("|",1)
  for window in windows:
   add_queue("VERIFIED_REUSE_SKIP", "REUSE|"+key+"|assignee_projection|"+window,"P0_REUSE_VERIFIED",
    family,method,"assignee_projection",window,"PASS_FULL_TEMPORAL_CORE",status_by_key.get(key,"IMPLEMENTED_VALIDATED"),
    "temporal_assignee/FINAL_REPORT.md; temporal_assignee/windows/"+
     (window if window!="year_2016" else "year_2016")+"/EXECUTION_RECEIPT.json",
    "Accepted observed-assignee binary core already has a finalized receipt for this window.",
    "Recheck exact source/code/parameter fingerprint and receipt hash; skip if unchanged.","REUSE_NO_RERUN",
    "EXISTING_RECEIPT_RESOURCE_COST_RECORDED","", "temporal_assignee per-window receipt")
 # Later 24 windows are expanded per eligible method-layer cell, excluding the
 # exact accepted core cells above. Every row remains gated and not launched.
 later_windows=[w for w in windows if w!="year_2016"]
 for x in matrix:
  if x["status"]=="NOT_APPLICABLE":continue
  key=x["family"]+"|"+x["method"]
  if x["layer"]=="assignee_projection" and key in core_methods and x["status"]=="PASS_FULL":continue
  astatus=status_by_key.get(key,"UNMAPPED")
  if x["status"]=="DATA_BLOCKED":
   readiness="BLOCKED_DATA_DEPENDENCY";resource_status="NOT_ESTIMABLE_UNTIL_DATA_AVAILABLE"
   gate="Resolve the matching 2016 source/data blocker, then validate each temporal partition and historical edge rule."
  elif astatus in {"BLOCKED","MISSING","IMPLEMENTED_UNVALIDATED","PARTIAL","UNMAPPED"}:
   readiness="BLOCKED_ALGORITHM_DEPENDENCY";resource_status="PRELAUNCH_PREFLIGHT_REQUIRED"
   gate="Close method formula/source and validation gates, then freeze the temporal input contract and estimate resources."
  else:
   readiness="TEMPORAL_INPUT_AND_RESOURCE_PREFLIGHT_REQUIRED";resource_status="PRELAUNCH_PREFLIGHT_REQUIRED"
   gate="Validate this exact year/window input, temporal direction/lag and eligibility, then record bounded resource estimate."
  for window in later_windows:
   add_queue("TEMPORAL_WINDOW", "|".join([x["family"],x["method"],x["layer"],window]),
    "P4_2016_2025_WINDOWS",x["family"],x["method"],x["layer"],window,
    "NOT_STARTED_AFTER_2016_CELL="+x["status"],astatus,x.get("evidence",""),
    "New window-specific inputs; no output is inferred from 2016 results.",gate,readiness,
    resource_status,"","2016 preflight is not transferred to later windows")
 # Subgroup and sensitivity scopes remain explicit tasks with their own rules.
 for name,layer,gate in [
  ("AI-only strict subgroup","assignee_projection","Freeze AI tagging and induced-vs-full-network estimand; audit eligibility."),
  ("Decision-only strict subgroup","assignee_projection","Freeze Decision tagging and induced-vs-full-network estimand; audit eligibility."),
  ("AI×Decision subgroup","assignee_projection","Freeze intersection rule and cell counts; preserve all-utility comparator."),
  ("matched/general control groups","assignee_projection","Freeze control construction and selection adjustment before outcome comparison."),
  ("all-category sensitivity universe","CPC_and_assignee_layers","Keep separate from the primary utility-grant universe and record population deltas.")]:
  add_queue("SUBGROUP_OR_SENSITIVITY","FUTURE|"+name,"P5_SUBGROUPS_AND_CONTROLS","","MULTI_METHOD",layer,
   "2016-2025","NOT_STARTED_OR_INCOMPLETE","METHOD_DEPENDENT","","",gate,
   "SUBGROUP_RULES_AND_INPUT_PREPARATION_REQUIRED","PRELAUNCH_PREFLIGHT_REQUIRED","","No subgroup-specific preflight recorded")
 write_csv(OUT/"DRAFT_RUN_QUEUE_20261204.csv",queue)
 # Test receipts record commands and exact scopes without touching research outputs.
 test_receipt={"status":"PASS_TARGETED_TESTS","runtime":"python -B -m pytest; Python/pytest runtime reported by local environment",
  "runs":[
   {"scope":"combined existing formula/data-contract fixtures and source-verified variants","files":["revision_20261203/test_mathematics.py","revision_20261203/test_weighted.py","revision_20261203/test_sparse_quality.py","revision_20261203/citation/test_citation_contract.py","revision_20261203/citation/time_consistent/test_boundaries.py","revision_20261203/decade_data/test_preparation.py","implementation_inventory_20261204/test_confirmed_variants.py","implementation_inventory_20261204/test_walk_discounted_quality.py","implementation_inventory_20261204/test_existing_verified_cores.py"],"result":"45 passed in 2.40s"}
  ],
  "large_scale_benchmark_started":False,"accepted_33792_graph_enumeration_rerun":False,
  "frozen_baseline_modified":False}
 (OUT/"IMPLEMENTATION_TEST_RECEIPT_20261204.json").write_text(json.dumps(test_receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

 summary=json.loads((OUT/"INVENTORY_SUMMARY_20261204.json").read_text(encoding="utf-8"))
 summary.update({"algorithm_status_counts":dict(sorted(Counter(x["inventory_status"] for x in alg).items())),
  "baseline_registry_entries":len(base_rows),"crosswalk_rows":len(cross),"source_manifest_records":len(source_rows),
  "source_manifest_missing":sum(x["actual_exists"]=="False" for x in source_rows),
  "artifact_manifest_entries":len(artifact_rows),"artifact_manifest_expected_bytes":sum(int(x["manifest_bytes"] or 0) for x in artifact_rows),
  "artifact_manifest_missing_or_unsafe":sum(x["current_exists"]=="False" for x in artifact_rows),
  "artifact_manifest_size_mismatch":sum(x["size_match"]=="False" for x in artifact_rows),
  "artifact_hash_match":sum(x["hash_recheck_status"]=="MATCH" for x in artifact_rows),
  "artifact_hash_mismatch":sum(x["hash_recheck_status"]=="MISMATCH" for x in artifact_rows),
  "artifact_manifest_stale_checkpoint_current":sum(x["hash_recheck_status"]=="STALE_ARTIFACT_MANIFEST_CHECKPOINT_CURRENT" for x in artifact_rows),
  "artifact_hash_rechecked_bytes":hash_bytes,"large_artifact_bytes_not_rehashed":deferred_bytes,
  "method_specific_source_test_mappings_validated":sum(bool(x["inventory_status"]=="IMPLEMENTED_VALIDATED" and x.get("native_method_code_paths")) for x in alg),
  "implementation_exception_count":sum(x["inventory_status"] in {"PARTIAL","IMPLEMENTED_UNVALIDATED","BLOCKED","MISSING"} for x in alg),
  "draft_run_queue_rows":len(queue),
  "run_queue_2016_unresolved_rows":sum(x["task_type"]=="2016_UNRESOLVED" for x in queue),
  "run_queue_temporal_rows":sum(x["task_type"]=="TEMPORAL_WINDOW" for x in queue),
  "run_queue_reuse_skip_rows":sum(x["task_type"]=="VERIFIED_REUSE_SKIP" for x in queue),
  "run_queue_subgroup_rows":sum(x["task_type"]=="SUBGROUP_OR_SENSITIVITY" for x in queue),
  "run_queue_window_count":len(windows),"run_queue_later_window_count":len(later_windows),
  "run_queue_execution_ready_rows":sum(x["execution_readiness"]=="READY_TO_RUN" for x in queue),
  "run_queue_resource_preflight_required_rows":sum(x["resource_estimate_status"] in {"PRELAUNCH_PREFLIGHT_REQUIRED","SAMPLED_ESTIMATE_BLOCKS_CURRENT_REFERENCE_RUN"} for x in queue),
  "run_queue_data_blocked_rows":sum(x["execution_readiness"] in {"BLOCKED_DATA","BLOCKED_DATA_DEPENDENCY"} for x in queue),
  "run_queue_method_blocked_rows":sum(x["execution_readiness"] in {"BLOCKED_METHOD_OR_SOURCE","BLOCKED_ALGORITHM_DEPENDENCY"} for x in queue),
  "run_queue_status":"GATED_COMPLETE_PLAN_NOT_EXECUTION_READY"})
 summary["targeted_pytest"]={"status":"PASS","result":"45 passed in 2.40s","scope":"nine explicit lightweight fixture/oracle modules; no full-data runner"}
 (OUT/"INVENTORY_SUMMARY_20261204.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 report=(OUT/"INVENTORY_IMPLEMENTATION_REPORT_20261204.md").read_text(encoding="utf-8")
 # Make report generation idempotent if the addendum builder is rerun.
 marker="\n## Baseline crosswalk and artifact provenance\n"
 if marker in report: report=report.split(marker,1)[0].rstrip()+"\n"
 report=report.replace("Targeted pytest: 29 passed across six explicitly named small-fixture/test-contract modules; no full-data runner was invoked.",
  "Targeted pytest: 45 passed in 2.40s across nine explicitly named small-fixture/oracle modules; no full-data runner was invoked.")
 exc_start=report.find("## Exceptions and next gates")
 exc_end=report.find("## CPC subclass JS7 lineage",exc_start)
 if exc_start>=0 and exc_end>exc_start:
  report=report[:exc_start]+("## Exceptions and next gates\n\n"
   f"1. {summary['algorithm_status_counts'].get('PARTIAL',0)} PARTIAL entries still lack one or more adjudicated method-level source, code, or test links; the registry keeps family candidates separate from proof.\n"
   "2. Fourteen formula records remain PENDING; three methods are IMPLEMENTED_UNVALIDATED, six BLOCKED, and one MISSING. Their exact reasons are in ALGORITHM_REGISTRY_20261204.csv.\n"
   "3. One inventor-disambiguated local archive is missing, and official bulk release identity/as-of vintage is not verified.\n"
   "4. CPC subgroup binary JS7 remains resource-blocked at the sampled reference-loop estimate.\n\n")+report[exc_end:]
 report += "\n## Baseline crosswalk and artifact provenance\n\n"
 report += f"- Frozen baseline registry: {len(base_rows)} named entries, crosswalked separately to the 88 revision entries; links are conceptual and do not assert formula equivalence.\n"
 report += f"- Baseline source manifest: {len(source_rows)} input records; missing local source rows: {summary['source_manifest_missing']}. Multi-GB source files were checked for current existence/size, not reread for hashes.\n"
 report += f"- Existing artifact manifest: {len(artifact_rows)} entries and {summary['artifact_manifest_expected_bytes']:,} expected bytes. All paths and sizes were checked; {summary['artifact_hash_match']:,} matched the old manifest, {summary['artifact_hash_mismatch']:,} mismatched, and {summary['artifact_manifest_stale_checkpoint_current']:,} is a stale manifest row whose current bytes match the separate checkpoint manifest. Large non-checkpoint bytes not rehashed: {summary['large_artifact_bytes_not_rehashed']:,}.\n"
 report += "- Stale row: METHOD_VARIANT_LAYER_STATUS.csv (old manifest 119,438 bytes; current 120,815 bytes). Its current SHA-256 matches the checkpoint audit; all 163 checkpoint entries match.\n"
 report += "- CPC subclass JS7 V2 receipt and reference note are authoritative for the 665-node binary/count/fractional results. The note records that the original V1 receipt bytes are no longer at the reused old path and preserves its prior SHA in the status-update receipt.\n\n"
 report += "## Native implementation additions\n\n"
 report += "- Added exact small-graph cores for weighted RSH, weighted BC18 redundancy/constraint, general-distance SHCE, walk-discounted P/Q/PQ quality, and attribute-augmented tie construction. These have direct formula-ID links and targeted tests; no patent-wide output was generated for them.\n"
 report += "- Added the HAM top-k/K-means adapter. Its selection contract is tested, while paper-specific K-means initialization/solver defaults remain unresolved; it stays PARTIAL.\n"
 report += "- Mapped four additional source-verified existing cores to exact code and test evidence: HIS, HAM continuous objective (limited scope), BC18 dyadic constraint, and fractional overlapping-group roles. HAM K-means/default and broader F08 gates remain open.\n"
 report += f"- Gated run queue: {len(queue):,} rows: {summary['run_queue_2016_unresolved_rows']:,} unresolved 2016 cells, {summary['run_queue_temporal_rows']:,} method-layer-by-window tasks, {summary['run_queue_reuse_skip_rows']:,} exact accepted-core reuse/skip records, and {summary['run_queue_subgroup_rows']:,} subgroup/sensitivity scopes. It covers 25 declared windows (2016-2025 yearly, pooled, 8 rolling-3, 6 rolling-5); no benchmark was started.\n"
 report += "- The queue is complete as a gated task inventory, not execution-ready: most rows need method/data eligibility and a bounded resource preflight. The one existing CPC subgroup binary JS7 preflight estimates about 380,892,998,738 nested membership iterations from a 3,000-edge sample; this is a planning estimate, not a full-run time or exact operation count.\n"
 report += "- See RUN_QUEUE_RESOURCE_AND_RESUME_PLAN_20261204.md for phase order, per-row gates, CPC JS7 resource evidence, and checkpoint/restart keys.\n"
 (OUT/"INVENTORY_IMPLEMENTATION_REPORT_20261204.md").write_text(report,encoding="utf-8")
 plan=["# Run queue: resource and resume plan (2026-12-04)","",
  "## Status", "",f"- Queue rows: {len(queue):,}; execution-ready rows: {summary['run_queue_execution_ready_rows']:,}.",
  "- No full benchmark was launched. The queue is staged behind implementation, source, input-fingerprint, and per-task resource gates.",
  "- Window set: 10 annual (2016-2025), one pooled, eight rolling-3, six rolling-5; 24 windows follow the 2016 base cell.",
  "- Accepted observed-assignee binary core already has 25 finalized windows; exact reuse/skip rows prevent rerunning it when fingerprints match.","",
  "## Order", "", "1. Resolve unfinished 2016 eligible cells and external source blockers.",
  "2. Complete CPC subclass/subgroup method-layer cells; keep CPC symbols as classification nodes.",
  "3. Complete assignee, inventor, citation, and other eligible network layers.",
  "4. Run later annual, pooled, rolling-3, and rolling-5 windows per method-layer after temporal eligibility is validated.",
  "5. Run AI-only, Decision-only, AI×Decision, control, and all-category sensitivity scopes after rules and population counts are frozen.","",
  "## Resource limits", "", "- Every task without a source-backed bound is marked PRELAUNCH_PREFLIGHT_REQUIRED; missing-source tasks are NOT_ESTIMABLE_UNTIL_DATA_AVAILABLE.",
  "- CPC subgroup binary JS7 has a sampled estimate of approximately 380,892,998,738 nested membership iterations, based on 3,000 sampled directed edges. The existing Python reference is blocked for full execution; no approximation is authorized by this inventory.",
  "- Do not transfer the 2016 estimate to other projections or windows. Re-estimate after implementation and exact input fingerprints are fixed.","",
  "## Resume and idempotency", "", "Use the composite key (algorithm ID, formula/version, network layer, projection/weight semantics, temporal window, source release/hash, parameter set, entity-resolution release). Save checkpoints at deterministic method-layer-window boundaries; write to temporary paths then atomically finalize; reuse outputs only when all key fields and recorded hashes match; retain failures and timeouts in receipts.","",
  "## Known external/data gates", "", "- Local source manifest: inventor-disambiguated archive is missing; inventor-layer queue rows remain blocked.",
  "- Official bulk release identity/as-of vintage remains unverified even where local files have recorded hashes.",
  "- 2026 is incomplete and remains outside the 10-year primary window.","",
  "## Machine-readable queue", "", "See DRAFT_RUN_QUEUE_20261204.csv. Each row has a task type, implementation status, readiness gate, resource-estimate status, and resume policy.",""]
 (OUT/"RUN_QUEUE_RESOURCE_AND_RESUME_PLAN_20261204.md").write_text("\n".join(plan),encoding="utf-8")
 output_names=["ALGORITHM_REGISTRY_20261204.csv","RUN_INVENTORY_20261204.csv","CHECKPOINT_HASH_AUDIT_20261204.csv","SOURCE_CODE_TEST_INVENTORY_20261204.csv",
  "INVENTORY_SUMMARY_20261204.json","INVENTORY_IMPLEMENTATION_REPORT_20261204.md","BASELINE_METHOD_REGISTRY_20261204.csv",
  "METHOD_REGISTRY_CROSSWALK_20261204.csv","SOURCE_MANIFEST_AUDIT_20261204.csv","ARTIFACT_MANIFEST_AUDIT_20261204.csv",
  "FROZEN_BASELINE_CODE_PROTOCOL_HASHES_20261204.csv","FORMULA_SOURCE_INVENTORY_20261204.csv","SOURCE_LITERATURE_INVENTORY_20261204.csv","DRAFT_RUN_QUEUE_20261204.csv","RUN_QUEUE_RESOURCE_AND_RESUME_PLAN_20261204.md","IMPLEMENTATION_TEST_RECEIPT_20261204.json"]
 receipt={"status":"PASS_INVENTORY_AND_ADDITIVE_NATIVE_CORE_AUDIT_WITH_EXCEPTIONS","script_sha256":sha(Path(__file__)),
  "inputs":{"baseline_registry":sha(CANON/"01_METHOD_REGISTRY.json"),"baseline_oracle":sha(CANON/"03_SYNTHETIC_ORACLE.md"),
   "baseline_source_manifest":sha(CANON/"work/source_manifest.json"),"revision_artifact_manifest":sha(REV/"ARTIFACT_MANIFEST.json"),
   "formula_registry":sha(REV/"literature/FORMULA_REGISTRY.json"),"revision_registry":sha(REV/"REQUESTED_ALGORITHM_REGISTRY.json"),
   "revision_method_cells":sha(REV/"METHOD_VARIANT_LAYER_STATUS.csv")},
  "outputs":{p:{"sha256":sha(OUT/p),"size_bytes":(OUT/p).stat().st_size} for p in output_names},
  "summary":summary}
 (OUT/"INVENTORY_RECEIPT_20261204.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 print(json.dumps({k:summary[k] for k in ["algorithm_registry_entries","distinct_construct_ids","algorithm_status_counts","method_specific_source_test_mappings_validated",
  "baseline_registry_entries","artifact_manifest_entries","artifact_manifest_missing_or_unsafe","artifact_manifest_size_mismatch",
  "artifact_hash_match","artifact_hash_mismatch","artifact_hash_rechecked_bytes","large_artifact_bytes_not_rehashed",
  "source_manifest_records","source_manifest_missing","checkpoint_hash_matches","checkpoint_hash_mismatches",
  "draft_run_queue_rows","run_queue_status"]},ensure_ascii=False))
if __name__=="__main__":main()








