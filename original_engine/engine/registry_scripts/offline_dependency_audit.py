"""Static, read-only grep audit for network / external-process dependencies.

Usage: python -B offline_dependency_audit.py <out_csv> <dir_or_file> [...]
One CSV row per (file, finding); files with no finding get a single CLEAN row.
"""
from __future__ import annotations

import csv
import hashlib
import os
import re
import sys

PATTERNS = {
    "IMPORT_NETWORK_LIB": re.compile(r"^\s*(?:import|from)\s+(requests|urllib3?|http(?:\.client)?|httpx|aiohttp|socket|ftplib|smtplib|websocket[s]?|paramiko|boto3|botocore)\b"),
    "IMPORT_LLM_SDK": re.compile(r"^\s*(?:import|from)\s+(anthropic|openai|google\.generativeai|ollama|langchain)\b"),
    "URL_LITERAL": re.compile(r"(?i)\b(?:https?|ftp)://[^\s'\"]+"),
    "NETWORK_CALL": re.compile(r"\b(?:requests\.(?:get|post|put|head|Session)|urlopen|urlretrieve|socket\.(?:socket|create_connection)|http\.client\.HTTP)"),
    "SUBPROCESS": re.compile(r"\b(?:subprocess\.(?:run|Popen|call|check_call|check_output)|os\.system|os\.popen|os\.exec\w*|os\.spawn\w*)\b"),
    "EXTERNAL_CLI_TOKEN": re.compile(r"['\"](?:git|gh|curl|wget|ssh|scp|rclone|aws|gsutil|az|pip|npm|ollama)['\"]"),
    "LLM_TOKEN": re.compile(r"\b(?:anthropic|openai|ANTHROPIC_API_KEY|OPENAI_API_KEY|claude-|gpt-)\b"),
}
SUFFIXES = (".py", ".ps1", ".sh", ".bat", ".cmd")


def sha256(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def classify(kind: str, line: str) -> str:
    text = line.strip()
    if kind == "URL_LITERAL" and (text.startswith("#") or '"""' in text or "doi.org" in text or "source" in text.lower()):
        return "INFO_URL_IN_COMMENT_OR_METADATA_NOT_CALLED"
    if kind == "URL_LITERAL":
        return "REVIEW_URL_LITERAL"
    if kind == "SUBPROCESS":
        if "sys.executable" in text or "python" in text.lower():
            return "LOCAL_PYTHON_SUBPROCESS_OFFLINE_OK"
        return "REVIEW_SUBPROCESS_TARGET"
    if kind == "LLM_TOKEN" and text.startswith("#"):
        return "INFO_COMMENT_ONLY"
    return "NETWORK_OR_EXTERNAL_DEPENDENCY"


def iter_files(paths: list[str]):
    for p in paths:
        if os.path.isfile(p):
            yield p
            continue
        for root, dirs, files in os.walk(p):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".pytest_cache", "attempts", "accepted", "cells", "state", "logs")]
            for f in sorted(files):
                if f.endswith(SUFFIXES):
                    yield os.path.join(root, f)


def main(out_csv: str, paths: list[str]) -> None:
    rows = []
    for path in iter_files(paths):
        found = False
        with open(path, encoding="utf-8", errors="replace") as fh:
            for no, line in enumerate(fh, 1):
                for kind, rx in PATTERNS.items():
                    m = rx.search(line)
                    if m:
                        found = True
                        rows.append({"file": path, "file_sha256": sha256(path), "line": no, "finding": kind,
                                     "match": m.group(0)[:120], "context": line.strip()[:200],
                                     "verdict": classify(kind, line)})
        if not found:
            rows.append({"file": path, "file_sha256": sha256(path), "line": "", "finding": "NONE",
                         "match": "", "context": "", "verdict": "CLEAN_NO_NETWORK_OR_EXTERNAL_PROCESS"})
    with open(out_csv, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["file", "file_sha256", "line", "finding", "match", "context", "verdict"])
        w.writeheader()
        w.writerows(rows)
    print(len(rows), "rows;", len({r["file"] for r in rows}), "files")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
