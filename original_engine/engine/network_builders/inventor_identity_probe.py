"""Read-only identity/content probe of the untrusted inventor ZIP.

Run ONLY as:  python -I -B inventor_identity_probe.py <zip> <cohort_ids_csv_gz> <out_json> <out_missing_ids_gz>

Standard library only (works under -I). Reads the ZIP in place; copies nothing.
Privacy: only patent_id, inventor_sequence and inventor_id columns are touched;
name, gender and location columns are never read into variables, logged or written.
Outputs are counts plus a list of cohort patent_ids (not personal data) with no inventor row.
"""
import csv
import gzip
import hashlib
import io
import json
import os
import sys
import time
import zipfile

EXPECTED_HEADER = ["patent_id", "inventor_sequence", "inventor_id", "disambig_inventor_name_first",
                   "disambig_inventor_name_last", "gender_code", "location_id"]
RECORDED_LOCAL_SHA256 = "f1148d8c57e2c7d28062b4f572d9a9060eb537c4c62f54d69c63a047b7944385"
RECORDED_BYTES = 707503691


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def peak_rss():
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
        return int(pmc.PeakWorkingSetSize) if ok else None
    except Exception:
        return None


def main(argv):
    csv.field_size_limit(2 ** 31 - 1)
    if len(argv) != 5:
        raise SystemExit("usage: inventor_identity_probe.py <zip> <cohort_ids_csv_gz> <out_json> <out_missing_ids_gz>")
    zpath, cohort_gz, out_json, out_missing = argv[1:]
    t0 = time.perf_counter()
    res = {"schema": "shb-inventor-identity-probe/1", "zip_path": zpath, "copied_anything": False,
           "privacy": "only patent_id/inventor_sequence/inventor_id read; no names, gender or location read or written"}
    st = os.stat(zpath)
    res["zip_bytes"] = st.st_size
    res["zip_mtime_epoch"] = int(st.st_mtime)
    res["zip_sha256"] = sha256_file(zpath)
    res["zip_sha256_equals_recorded_local_receipt"] = res["zip_sha256"] == RECORDED_LOCAL_SHA256
    res["zip_bytes_equals_recorded"] = st.st_size == RECORDED_BYTES

    year_of = {}
    with gzip.open(cohort_gz, "rt", encoding="utf-8", newline="") as f:
        r = csv.reader(f)
        if next(r) != ["patent_id", "grant_year"]:
            raise SystemExit("unexpected cohort header")
        for pid, y in r:
            year_of[pid] = int(y)
    digit_ids = [int(p) for p in year_of if p.isdigit()]
    max_cohort_numeric = max(digit_ids)
    res["cohort_patents"] = len(year_of)
    res["cohort_max_numeric_patent_id"] = max_cohort_numeric

    rows = 0
    blank_inventor = 0
    rows_on_cohort = 0
    rows_numeric_above_cohort_max = 0
    distinct_ids_above_max = set()
    per_patent = {}
    pair_hashes = set()
    dup_pairs = 0
    inv_2016 = set()
    inv_pooled = set()
    with zipfile.ZipFile(zpath) as zf:
        names = zf.namelist()
        res["zip_members"] = names
        info = zf.getinfo(names[0])
        res["member_date_time"] = list(info.date_time)
        res["member_crc32_declared"] = format(info.CRC, "08x")
        res["member_uncompressed_bytes"] = info.file_size
        with zf.open(names[0]) as raw:  # zipfile verifies CRC32 at end of stream
            text = io.TextIOWrapper(raw, encoding="utf-8", newline="")
            reader = csv.reader(text, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
            header = next(reader)
            res["header_matches_dictionary"] = header == EXPECTED_HEADER
            for rec in reader:
                rows += 1
                pid = rec[0]
                inv = rec[2]
                if not inv:
                    blank_inventor += 1
                if pid.isdigit() and int(pid) > max_cohort_numeric:
                    rows_numeric_above_cohort_max += 1
                    distinct_ids_above_max.add(pid)
                y = year_of.get(pid)
                if y is None or not inv:
                    continue
                rows_on_cohort += 1
                key = hash((pid, inv))
                if key in pair_hashes:
                    dup_pairs += 1
                    continue
                pair_hashes.add(key)
                per_patent[pid] = per_patent.get(pid, 0) + 1
                inv_pooled.add(inv)
                if y == 2016:
                    inv_2016.add(inv)
    res["crc_verified_by_full_read"] = True
    res["rows"] = rows
    res["blank_inventor_id_rows"] = blank_inventor
    res["rows_on_cohort_patents_nonblank_inventor"] = rows_on_cohort
    res["duplicate_patent_inventor_pairs_on_cohort"] = dup_pairs
    res["dedup_method"] = "python hash of (patent_id, inventor_id) in-process; diagnostic only"
    res["rows_with_numeric_patent_id_above_cohort_max"] = rows_numeric_above_cohort_max
    res["distinct_numeric_patent_ids_above_cohort_max"] = len(distinct_ids_above_max)

    by_year = {}
    missing = []
    for pid, y in year_of.items():
        d = by_year.setdefault(y, {"cohort": 0, "with_inventor": 0, "incidence_rows": 0, "max_team": 0})
        d["cohort"] += 1
        c = per_patent.get(pid, 0)
        if c:
            d["with_inventor"] += 1
            d["incidence_rows"] += c
            d["max_team"] = max(d["max_team"], c)
        else:
            missing.append(pid)
    res["coverage_by_year"] = {str(k): by_year[k] for k in sorted(by_year)}
    res["dedup_incidence_rows_year_2016"] = by_year[2016]["incidence_rows"]
    res["dedup_incidence_rows_pooled"] = sum(v["incidence_rows"] for v in by_year.values())
    res["distinct_inventor_ids_year_2016"] = len(inv_2016)
    res["distinct_inventor_ids_pooled"] = len(inv_pooled)
    res["cohort_patents_without_inventor_row"] = len(missing)
    missing.sort()
    with gzip.open(out_missing, "wt", encoding="utf-8", newline="\n") as f:
        f.write("patent_id\n")
        for pid in missing:
            f.write(pid + "\n")
    res["wall_seconds"] = round(time.perf_counter() - t0, 2)
    res["peak_rss_bytes"] = peak_rss()
    tmp = out_json + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    os.replace(tmp, out_json)
    print(json.dumps({k: res[k] for k in ("zip_sha256", "rows", "cohort_patents_without_inventor_row", "wall_seconds")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
