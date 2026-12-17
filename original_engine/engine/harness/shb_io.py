"""Shared I/O, hashing, exit-code and offline-guard primitives for the offline plugin harness.

Write primitives are only ever called with paths that ``shb_config.ensure_under_root`` has approved,
so nothing outside the sidecar root can be written. The P0 checkpoint primitives (atomic write,
append-only JSON, orphan preservation) are imported from P0's original, hash-recorded path.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

# Exit codes shared by every harness script and the supervisor.
EXIT_PASS = 0
EXIT_UNEXPECTED = 1
EXIT_ORACLE_FAIL = 2
EXIT_GATE_FAIL = 3
EXIT_RESOURCE_EXCEEDED = 4
EXIT_TRANSIENT_IO = 5
EXIT_DISK_RESERVE_PAUSE = 6  # free disk below the reserve: the supervisor pauses and retries (never a permanent block)
EXIT_ALREADY_RUNNING = 10

STATUS_BY_EXIT = {
    EXIT_PASS: "PASS",
    EXIT_UNEXPECTED: "UNEXPECTED_ERROR",
    EXIT_ORACLE_FAIL: "ORACLE_FAIL",
    EXIT_GATE_FAIL: "GATE_FAIL",
    EXIT_RESOURCE_EXCEEDED: "RESOURCE_EXCEEDED",
    EXIT_TRANSIENT_IO: "TRANSIENT_IO",
    EXIT_DISK_RESERVE_PAUSE: "DISK_RESERVE_PAUSE",
}

SHA256_LEN = 64


class HarnessError(Exception):
    """Base class: carries a machine-readable code."""

    exit_code = EXIT_UNEXPECTED

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}{': ' + detail if detail else ''}")
        self.code = code
        self.detail = detail


class GateFail(HarnessError):
    exit_code = EXIT_GATE_FAIL


class OracleFail(HarnessError):
    exit_code = EXIT_ORACLE_FAIL


class ResourceExceeded(HarnessError):
    exit_code = EXIT_RESOURCE_EXCEEDED


class TransientIO(HarnessError):
    exit_code = EXIT_TRANSIENT_IO


class DiskReservePause(HarnessError):
    exit_code = EXIT_DISK_RESERVE_PAUSE


def require_free_disk(path: str | Path, need_bytes: int, reserve_bytes: int, what: str) -> int:
    """Raise DiskReservePause unless free space at ``path`` minus ``need_bytes`` stays >= ``reserve_bytes``."""
    import shutil  # noqa: PLC0415

    free = shutil.disk_usage(str(path)).free
    if free - int(need_bytes) < int(reserve_bytes):
        raise DiskReservePause("DISK_RESERVE_PAUSE", f"{what}: free={free},need={int(need_bytes)},reserve={int(reserve_bytes)}")
    return free


class OfflineViolation(RuntimeError):
    """Raised if anything tries to open a network socket while the offline guard is active."""


_NON_TRANSIENT_OS = (FileNotFoundError, IsADirectoryError, NotADirectoryError)
_TRANSIENT_WINERRORS = {32, 33}  # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
_TRANSIENT_ERRNOS = {errno.EACCES, errno.EAGAIN, errno.EBUSY}


def classify_exception(exc: BaseException) -> tuple[int, str, str]:
    """Map an exception to (exit_code, status, code). Never masks: unknown errors are UNEXPECTED."""
    if isinstance(exc, HarnessError):
        return exc.exit_code, STATUS_BY_EXIT[exc.exit_code], exc.code
    if isinstance(exc, OfflineViolation):
        return EXIT_GATE_FAIL, "GATE_FAIL", "OFFLINE_VIOLATION_NETWORK_ATTEMPT"
    if isinstance(exc, MemoryError):
        return EXIT_RESOURCE_EXCEEDED, "RESOURCE_EXCEEDED", "PYTHON_MEMORY_ERROR"
    if isinstance(exc, _NON_TRANSIENT_OS):
        return EXIT_GATE_FAIL, "GATE_FAIL", f"MISSING_PATH:{type(exc).__name__}"
    if isinstance(exc, FileExistsError):  # two writers raced on an exclusive-create checkpoint/receipt
        return EXIT_TRANSIENT_IO, "TRANSIENT_IO", "OS_FILE_EXISTS_RACE"
    if isinstance(exc, OSError):
        # Only lock/sharing conflicts are retried (PermissionError = EACCES: on Windows a file held open by another
        # process, e.g. an indexer or antivirus, during replace). Every other OSError -- from harness, plugin or
        # oracle code -- is a GATE_FAIL with the reason recorded, never retried.
        if (isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in _TRANSIENT_WINERRORS
                or exc.errno in _TRANSIENT_ERRNOS):
            return EXIT_TRANSIENT_IO, "TRANSIENT_IO", f"OS_LOCK_OR_SHARING:{type(exc).__name__}"
        return EXIT_GATE_FAIL, "GATE_FAIL", f"OS_ERROR_NOT_TRANSIENT:{type(exc).__name__}:{errno.errorcode.get(exc.errno, exc.errno)}"
    if isinstance(exc, (ValueError, KeyError)):
        return EXIT_GATE_FAIL, "GATE_FAIL", f"VALIDATION:{type(exc).__name__}"
    return EXIT_UNEXPECTED, "UNEXPECTED_ERROR", f"UNEXPECTED:{type(exc).__name__}"


# ---------------------------------------------------------------------------------------------------------------
# Hashing and canonical JSON
# ---------------------------------------------------------------------------------------------------------------

def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def file_record(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    return {"path": str(p), "bytes": p.stat().st_size, "sha256": sha256_file(p)}


def verify_records(records: Iterable[dict[str, Any]], code_prefix: str) -> list[dict[str, Any]]:
    """Re-hash every recorded file. Missing or changed files are a GATE_FAIL."""
    verified = []
    for record in records:
        path = Path(record["path"])
        if not path.is_file():
            raise GateFail(f"{code_prefix}_MISSING", str(path))
        actual = sha256_file(path)
        if actual != str(record["sha256"]).lower():
            raise GateFail(f"{code_prefix}_SHA256_MISMATCH", str(path))
        verified.append({"path": str(path), "bytes": path.stat().st_size, "sha256": actual})
    return verified


def read_json(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def read_recorded_json(path: str | Path, expected_sha256: str, code: str) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise GateFail(f"{code}_MISSING", str(p))
    payload = p.read_bytes()
    if sha256_bytes(payload) != expected_sha256:
        raise GateFail(f"{code}_SHA256_MISMATCH", str(p))
    return json.loads(payload.decode("utf-8-sig"))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


# ---------------------------------------------------------------------------------------------------------------
# Write primitives (callers must pass root-approved paths)
# ---------------------------------------------------------------------------------------------------------------

def atomic_write_bytes(path: Path, payload: bytes) -> None:
    """Temp file + fsync + os.replace. Used only for mutable state files (heartbeat, progress)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f".tmp-{uuid.uuid4().hex}")
    with temp.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.replace(temp, path)
    except OSError:
        try:
            temp.unlink()
        except OSError:
            pass
        raise


def _publish_exclusive(temp: Path, path: Path) -> None:
    """Make the fully written ``temp`` visible as ``path``; FileExistsError if ``path`` exists. Removes ``temp``.

    os.link is atomic and refuses an existing target, so the final name never holds a partial file. Where hard links
    are unsupported (FAT/exFAT), fall back to an exists-check followed by os.replace.
    """
    try:
        try:
            os.link(temp, path)
        except FileExistsError:
            raise
        except (OSError, NotImplementedError) as exc:
            if path.exists():
                raise FileExistsError(str(path)) from exc
            os.replace(temp, path)
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass


def write_once_bytes(path: Path, payload: bytes) -> bool:
    """Create ``path`` atomically and exclusively. Identical existing bytes -> False; different -> refuse.

    The payload is written to a temp file in the same directory, flushed and fsynced, then linked into place, so a
    crash can leave only an ignorable ``*.tmp-*`` file, never a truncated file under the final name.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f".tmp-{uuid.uuid4().hex}")
    with temp.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        _publish_exclusive(temp, path)
        return True
    except FileExistsError:
        if path.read_bytes() != payload:
            raise GateFail("IMMUTABLE_FILE_CONFLICT", str(path))
        return False


def write_once_json(path: Path, value: dict[str, Any], *, pretty: bool = True) -> bool:
    if pretty:
        payload = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    else:
        payload = canonical_json(value) + b"\n"
    return write_once_bytes(path, payload)


def copy_once(source: Path, target: Path) -> str:
    """Copy ``source`` to ``target`` unless target already holds identical bytes. Never overwrites."""
    source_sha = sha256_file(source)
    if target.exists():
        if sha256_file(target) != source_sha:
            raise GateFail("IMMUTABLE_COPY_CONFLICT", str(target))
        return source_sha
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + f".tmp-{uuid.uuid4().hex}")
    with source.open("rb") as src, temp.open("xb") as dst:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            dst.write(block)
        dst.flush()
        os.fsync(dst.fileno())
    if sha256_file(temp) != source_sha:
        temp.unlink()
        raise TransientIO("COPY_HASH_MISMATCH", str(target))
    try:
        _publish_exclusive(temp, target)
    except FileExistsError:
        if sha256_file(target) != source_sha:
            raise GateFail("IMMUTABLE_COPY_CONFLICT", str(target))
    return source_sha


def append_jsonl(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str) + "\n"
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(line)
        stream.flush()


# ---------------------------------------------------------------------------------------------------------------
# Offline guard
# ---------------------------------------------------------------------------------------------------------------

def install_offline_guard() -> None:
    """Make every socket creation / DNS lookup raise. Idempotent. Nothing in the harness needs the network."""
    import socket

    if getattr(socket, "_shb_offline_guard", False):
        return

    def _blocked(*_args: Any, **_kwargs: Any) -> Any:
        raise OfflineViolation("NETWORK_DISABLED_BY_OFFLINE_SUPERVISOR")

    class _BlockedSocket(socket.socket):  # type: ignore[misc]
        def __init__(self, *_args: Any, **_kwargs: Any) -> None:  # noqa: D401
            raise OfflineViolation("NETWORK_DISABLED_BY_OFFLINE_SUPERVISOR")

    socket.socket = _BlockedSocket  # type: ignore[misc]
    socket.create_connection = _blocked  # type: ignore[assignment]
    socket.getaddrinfo = _blocked  # type: ignore[assignment]
    socket.gethostbyname = _blocked  # type: ignore[assignment]
    socket._shb_offline_guard = True  # type: ignore[attr-defined]


def limit_native_threads() -> None:
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "ARROW_NUM_THREADS"):
        os.environ[name] = "1"


def emit(value: dict[str, Any]) -> None:
    """One machine-readable JSON line on stdout (no-op under pythonw where stdout is None)."""
    if sys.stdout is not None:
        sys.stdout.write(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str) + "\n")
        sys.stdout.flush()
