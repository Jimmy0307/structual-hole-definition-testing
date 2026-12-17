"""Build the Callable Registry (deliverable 2) for the 39-method executor-only lane.

Joins: LANE_METHOD_DECISIONS (registry gate per lane method), the two adapter-decision CSVs (plugin readiness),
the live plugin files (sha256 recomputed now) and S/accepted (accepted production cells per method).
Read-only on every input; writes one new CSV (refuses to overwrite).

Usage: python -B registry/scripts/build_callable_registry.py --out registry/CALLABLE_REGISTRY_<tag>.csv
"""
from __future__ import annotations

import argparse
import csv
import glob
import hashlib
from pathlib import Path

S = Path(__file__).resolve().parents[2]
REG = S / "registry"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    out = Path(ap.parse_args().out)
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    lane = read_csv(Path(sorted(glob.glob(str(REG / "LANE_METHOD_DECISIONS_*.csv")))[-1]))
    adapters = {r["method_id"]: r for f in ("METHOD_ADAPTER_DECISIONS_BRIDGE_COOC.csv", "METHOD_ADAPTER_DECISIONS_BURT.csv")
                for r in read_csv(REG / f)}
    rows = []
    for r in sorted(lane, key=lambda x: x["method_id"]):
        m = r["method_id"]
        a = adapters.get(m, {})
        plugin = S / "methods" / f"{m}.py"
        accepted = sorted(p.parent.name for p in (S / "accepted" / m).glob("*/ACCEPTED_PRODUCTION_RESULT.json"))
        gate_ok = r["registry_gate"] == "PASS"
        if not gate_ok:
            status = "BLOCKED_REQUIRING_METHOD_DECISION"
        elif a.get("decision") == "READY_PLUGIN" and plugin.is_file():
            status = "CALLABLE"
        else:
            status = "BLOCKED_REQUIRING_METHOD_DECISION"
        rows.append({
            "method_id": m,
            "registry_gate": r["registry_gate"],
            "adapter_decision": a.get("decision", "NO_PLUGIN"),
            "callable_status": status,
            "reason": a.get("reason", r.get("round_status", "")),
            "native_function": a.get("native_function", ""),
            "native_sha256": a.get("native_sha256", ""),
            "plugin_path": str(plugin) if plugin.is_file() else "",
            "plugin_sha256_now": sha256(plugin) if plugin.is_file() else "",
            "unit_level": a.get("unit_level", ""),
            "domain_inputs": a.get("domain_requires", a.get("domain_inputs", "")),
            "oracle_method": a.get("oracle_method", ""),
            "accepted_production_windows": len(accepted),
            "accepted_window_ids": ";".join(accepted),
        })
    with out.open("x", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    by = {}
    for r in rows:
        by[r["callable_status"]] = by.get(r["callable_status"], 0) + 1
    print(out, len(rows), by, "accepted cells:", sum(r["accepted_production_windows"] for r in rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
