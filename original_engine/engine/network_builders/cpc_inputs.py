"""Read-only access to verified CPC inputs, the ALL_UTILITY cohort and the frozen contract text.

Every reader verifies sha256/bytes against an upstream receipt before data is used. Nothing in
this module writes anywhere.
"""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv

from cpc_core import sorted_patent_id_sha256, window_years

R = Path(r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203")
OE = R / "implementation_inventory_20261204" / "offline_engineering_20261207"
S = OE / "offline_supervisor_20261208"
DECADE = R / "decade_data"
FP_DIR = OE / "production_cohort_window_fingerprints_20261207"
FINGERPRINT_CSV = FP_DIR / "COHORT_WINDOW_FINGERPRINTS_ALL_POPULATIONS.csv"
FINGERPRINT_RECEIPT = FP_DIR / "COHORT_WINDOW_FINGERPRINT_RECEIPT.json"
COHORT_DIR = OE / "production_cohort_correction_20261207_v3"
MEMBERSHIP = COHORT_DIR / "AI_DECISION_COHORT_MEMBERSHIP_CORRECTED_2016_2025.csv.gz"
CONTRACT_MD = R / "01_FINAL_MEASUREMENT_CONTRACT.md"
FROZEN_JSON = OE / "production_execution_recalculation_20261207_v3" / "FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json"
UNIT_AUDIT = R / "CPC_SUBGROUP_UNIT_AUDIT_20261204.md"
ARTIFACT_CONTRACT = S / "docs" / "NETWORK_ARTIFACT_CONTRACT_V1.md"
VALIDATED_MANIFEST = S / "registry" / "VALIDATED_NETWORK_INPUT_MANIFEST.csv"

LAYERS = {
    "CPC_subclass_projection": "one_mode_undirected",
    "CPC_group_projection": "one_mode_undirected",
    "CPC_patent_incidence": "two_mode",
}


class InputError(RuntimeError):
    """Input integrity failure -> BLOCKED_INPUT."""


class DefinitionNotFrozen(RuntimeError):
    """Contract text missing -> BLOCKED_DEFINITION_NOT_FROZEN."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def file_record(path: Path, **extra) -> dict:
    return {"path": str(path), "sha256": sha256_file(path), "bytes": Path(path).stat().st_size, **extra}


# --------------------------------------------------------------------------- staged CPC_CURRENT

@lru_cache(maxsize=1)
def _partition_manifest() -> dict:
    out = {}
    with (DECADE / "PARTITION_MANIFEST.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                out[row["path"]] = row
    return out


@lru_cache(maxsize=1)
def _yearly_integrity() -> dict:
    with (DECADE / "YEARLY_INTEGRITY.csv").open(encoding="utf-8", newline="") as f:
        return {(r["layer"], int(r["year"])): r for r in csv.DictReader(f)}


@lru_cache(maxsize=16)
def verified_year_files(year: int) -> tuple:
    """Verify the CPC_CURRENT year partition against its year receipt, the partition manifest and
    YEARLY_INTEGRITY.csv. Returns ((path, record), ...) plus the receipt record."""
    receipt_path = DECADE / "year_receipts" / "CPC_CURRENT" / f"{year}.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("status") != "PASS_YEAR_INPUT_INTEGRITY" or receipt.get("layer") != "CPC_CURRENT" or receipt.get("year") != year:
        raise InputError(f"YEAR_RECEIPT_NOT_PASS:{year}")
    integ = _yearly_integrity().get(("CPC_CURRENT", year))
    if not integ or integ["status"] != "PASS_YEAR_INPUT_INTEGRITY":
        raise InputError(f"YEARLY_INTEGRITY_NOT_PASS:{year}")
    listed = [f for f in receipt["files"] if f["path"].startswith(f"incidence/CPC_CURRENT/year={year}/")]
    on_disk = sorted(p.relative_to(DECADE).as_posix() for p in (DECADE / "incidence" / "CPC_CURRENT" / f"year={year}").rglob("*") if p.is_file())
    if sorted(f["path"] for f in listed) != on_disk or not listed:
        raise InputError(f"PARTITION_FILE_SET_MISMATCH:{year}")
    pm = _partition_manifest()
    records = []
    total_rows = 0
    for f in sorted(listed, key=lambda x: x["path"]):
        path = DECADE / f["path"]
        rec = file_record(path, rows=f["rows"])
        other = pm.get(f["path"])
        if rec["sha256"] != f["sha256"] or rec["bytes"] != f["bytes"] or not other or other["sha256"] != f["sha256"] or other["rows"] != f["rows"]:
            raise InputError(f"PARTITION_SHA256_MISMATCH:{f['path']}")
        records.append(rec)
        total_rows += f["rows"]
    if total_rows != receipt["unique_incidence_rows"]:
        raise InputError(f"PARTITION_ROWCOUNT_MISMATCH:{year}")
    return tuple(records), file_record(receipt_path), receipt


# --------------------------------------------------------------------------- cohort

@lru_cache(maxsize=1)
def cohort_sources() -> dict:
    fr = json.loads(FINGERPRINT_RECEIPT.read_text(encoding="utf-8"))
    if fr.get("status") != "PASS":
        raise InputError("COHORT_FINGERPRINT_RECEIPT_NOT_PASS")
    mem = file_record(MEMBERSHIP)
    fcsv = file_record(FINGERPRINT_CSV)
    if mem["sha256"] != fr["input_membership_sha256"]:
        raise InputError("COHORT_MEMBERSHIP_SHA256_MISMATCH")
    if fcsv["sha256"] != fr["output_csv_sha256"]:
        raise InputError("COHORT_FINGERPRINT_CSV_SHA256_MISMATCH")
    return {"membership": mem, "fingerprint_csv": fcsv, "fingerprint_receipt": file_record(FINGERPRINT_RECEIPT)}


@lru_cache(maxsize=1)
def _membership() -> pa.Table:
    cohort_sources()
    opts = pacsv.ConvertOptions(column_types={"patent_id": pa.string(), "grant_year": pa.int32()},
                                include_columns=["patent_id", "grant_year"])
    return pacsv.read_csv(MEMBERSHIP, convert_options=opts)


@lru_cache(maxsize=1)
def _fingerprint_rows() -> dict:
    out: dict = {}
    with FINGERPRINT_CSV.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["cohort_id"] != "ALL_UTILITY":
                continue
            prev = out.get(r["window_id"])
            if prev is not None and prev != r:
                raise InputError(f"CONFLICTING_COHORT_ROWS:{r['window_id']}")
            out[r["window_id"]] = r
    return out


@dataclass(frozen=True)
class WindowCohort:
    window_id: str
    years: tuple
    patent_ids: pa.Array          # lexicographically sorted, unique
    expected_sha256: str
    expected_count: int
    recomputed_sha256: str
    recomputed_count: int


@lru_cache(maxsize=2)
def window_cohort(window_id: str) -> WindowCohort:
    years = window_years(window_id)
    row = _fingerprint_rows().get(window_id)
    if row is None or row["status"] != "PASS":
        raise InputError(f"COHORT_ROW_MISSING:{window_id}")
    t = _membership()
    mask = pc.is_in(t["grant_year"], value_set=pa.array(years, pa.int32()))
    ids = pc.filter(t["patent_id"], mask)
    ids = pc.take(ids, pc.sort_indices(ids)).combine_chunks() if isinstance(ids, pa.ChunkedArray) else pc.take(ids, pc.sort_indices(ids))
    n, digest = sorted_patent_id_sha256(ids.to_pylist())
    return WindowCohort(window_id, tuple(years), ids, row["sorted_patent_id_sha256"], int(row["patent_count"]), digest, n)


# --------------------------------------------------------------------------- frozen contract text

def _require(text: str, needle: str, doc: Path) -> str:
    for line in text.splitlines():
        if line.startswith(needle):
            return line
    raise DefinitionNotFrozen(f"{doc.name}:{needle[:40]}")


def _paragraph_after(text: str, heading: str, doc: Path) -> str:
    if heading not in text:
        raise DefinitionNotFrozen(f"{doc.name}:{heading}")
    body = text.split(heading, 1)[1].strip()
    return body.split("\n\n", 1)[0].strip()


def contract_sources(layer: str) -> list[dict]:
    """Verbatim frozen text for the layer with each document's sha256."""
    md = CONTRACT_MD.read_text(encoding="utf-8")
    cpc_row = _require(md, "| CPC incidence and projection |", CONTRACT_MD)
    weights = _require(md, "For a patent with `s` distinct entities", CONTRACT_MD)
    native = _require(md, "| Native two-mode |", CONTRACT_MD)
    frozen = json.loads(FROZEN_JSON.read_text(encoding="utf-8"))
    try:
        nl = frozen["network_layers"]
        jtext = {"network_layers.CPC": nl["CPC"], "network_layers.projection": nl["projection"],
                 "joins_and_quality.CPC_join": frozen["joins_and_quality"]["CPC_join"],
                 "joins_and_quality.entity_incidence": frozen["joins_and_quality"]["entity_incidence"],
                 "primary_cohort.rule": frozen["primary_cohort"]["rule"],
                 "time_and_leakage.windows": frozen["time_and_leakage"]["windows"],
                 "time_and_leakage.time_selector": frozen["time_and_leakage"]["time_selector"]}
    except KeyError as exc:
        raise DefinitionNotFrozen(f"{FROZEN_JSON.name}:{exc}") from exc
    audit = UNIT_AUDIT.read_text(encoding="utf-8")
    finding = _paragraph_after(audit, "## Finding", UNIT_AUDIT)
    subclass_line = _require(audit, "- The 665-node sensitivity table", UNIT_AUDIT)
    md_excerpt = [cpc_row, weights] + ([native] if layer == "CPC_patent_incidence" else [])
    return [
        {"path": str(CONTRACT_MD), "sha256": sha256_file(CONTRACT_MD), "section": "s2 Network layers and construction rules", "excerpt": md_excerpt},
        {"path": str(FROZEN_JSON), "sha256": sha256_file(FROZEN_JSON), "section": "network_layers.CPC (+projection, joins, cohort, windows)", "excerpt": jtext},
        {"path": str(UNIT_AUDIT), "sha256": sha256_file(UNIT_AUDIT), "section": "Finding; Reconciled 2016 scope", "excerpt": [finding, subclass_line]},
    ]


_WINDOW_RULE = ("A patent is in the window iff it is in the ALL_UTILITY cohort "
                "(AI_DECISION_COHORT_MEMBERSHIP_CORRECTED_2016_2025, every row) and its grant_year is one of the window "
                "years (grant year only). Incidence = staged CPC_CURRENT year partitions of those years restricted to that patent set.")
_FRACTIONAL_NOTE = ("Contract s2 / network_layers.projection make fractional 1/(s-1) a separate graph variant; this layer id is the "
                    "binary/count projection, so fractional_weight is omitted and fractional_rule is null.")


def semantic_contract(layer: str) -> dict:
    if layer not in LAYERS:
        raise DefinitionNotFrozen(f"unknown layer {layer}")
    sources = contract_sources(layer)
    base = {"source_docs": sources, "directed": False, "fractional_rule": None,
            "window_membership_rule": _WINDOW_RULE, "cpc_variant": "current"}
    if layer == "CPC_group_projection":
        return {**base, "hierarchy_level": "subgroup_symbol",
                "node_universe": "Every normalized current-CPC subgroup-form symbol (staged CPC_CURRENT entity_id, e.g. A01B49/06) on >=1 window patent; projection isolates retained. CPC nodes are not actors.",
                "projection_rule": "B^T B minus diagonal over de-duplicated patent x symbol incidence B; shared_patent_count = number of window patents carrying both symbols (count projection adds 1 per patent per pair).",
                "binary_edge_rule": "Undirected binary edge iff shared_patent_count >= 1; no self-loops; no edge filtering.",
                "weights": ["shared_patent_count"], "fractional_note": _FRACTIONAL_NOTE}
    if layer == "CPC_subclass_projection":
        return {**base, "hierarchy_level": "subclass",
                "node_universe": "Every CPC subclass (4-char prefix ^[A-HY][0-9][0-9][A-Z] of a current-CPC subgroup symbol, as cpc/build_cpc.py aggregate_subclasses) on >=1 window patent; isolates retained. Sensitivity layer; never relabelled as the subgroup graph.",
                "projection_rule": "Distinct subclasses per patent (binary incidence before projection), then B^T B minus diagonal; shared_patent_count = number of window patents carrying both subclasses.",
                "binary_edge_rule": "Undirected binary edge iff shared_patent_count >= 1; no self-loops; no edge filtering.",
                "weights": ["shared_patent_count"], "fractional_note": _FRACTIONAL_NOTE}
    return {**base, "hierarchy_level": "subgroup_symbol",
            "node_universe": "Actor side = every current-CPC subgroup-form symbol on >=1 window patent; patents appear only as INCIDENCE.patent_id. Cohort patents with no current CPC row have no incidence rows (reported in cohort block).",
            "projection_rule": "none (native two-mode, kept distinct from any projection)",
            "binary_edge_rule": "Incidence pair (patent_id, node) present iff the patent carries the symbol; exact patent-symbol repeats de-duplicated and counted.",
            "weights": []}


# --------------------------------------------------------------------------- registry estimates

@lru_cache(maxsize=1)
def validated_rows() -> dict:
    out = {}
    with VALIDATED_MANIFEST.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["network_layer"] in LAYERS:
                out[(r["network_layer"], r["canonical_window"])] = r
    return out
