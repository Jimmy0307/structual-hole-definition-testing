"""Launch CPC worker with a Windows job memory cap and sampled tree RSS guard."""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parent
HARD_WORKER_BYTES = 2_850_000_000
TREE_RSS_LIMIT = 2_950_000_000


def memory_job():
    if os.name != 'nt':
        raise RuntimeError('This receipt requires Windows Job Object memory enforcement')
    class BASIC(ctypes.Structure):
        _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                    ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                    ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                    ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]
    class IO(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
    class EXTENDED(ctypes.Structure):
        _fields_ = [('BasicLimitInformation', BASIC), ('IoInfo', IO), ('ProcessMemoryLimit', ctypes.c_size_t),
                    ('JobMemoryLimit', ctypes.c_size_t), ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
    kernel.QueryInformationJobObject.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    info = EXTENDED()
    info.BasicLimitInformation.LimitFlags = 0x100 | 0x200 | 0x2000
    info.ProcessMemoryLimit = info.JobMemoryLimit = HARD_WORKER_BYTES
    if not kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
        kernel.CloseHandle(job)
        raise ctypes.WinError(ctypes.get_last_error())
    return kernel, job, info


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--verify', action='store_true', help='Monitor readback verification instead of construction')
    args = parser.parse_args()
    receipt_name = 'VERIFICATION_RESOURCE_RECEIPT.json' if args.verify else 'RESOURCE_RECEIPT.json'
    log_name = 'verification.log' if args.verify else 'execution.log'
    samples_name = 'verification_memory_samples.csv' if args.verify else 'memory_samples.csv'
    worker = 'verify_saved.py' if args.verify else 'build_cpc.py'
    if (ROOT / receipt_name).exists():
        raise RuntimeError('Preserve existing monitored run; receipt already exists')
    started = time.monotonic()
    kernel, job, info = memory_job()
    env = os.environ.copy()
    env.update(PYTHONDONTWRITEBYTECODE='1', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1')
    command = [sys.executable, '-B', '-u', str(ROOT / worker)]
    peak_rss = peak_private = samples = 0
    guard_triggered = False
    with (ROOT / log_name).open('w', encoding='utf-8') as log, (ROOT / samples_name).open('w', encoding='utf-8') as samples_file:
        samples_file.write('elapsed_seconds,worker_tree_rss_bytes,worker_tree_private_bytes,supervisor_rss_bytes\n')
        child = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        if not kernel.AssignProcessToJobObject(job, wintypes.HANDLE(int(child._handle))):
            child.kill(); child.wait(); kernel.CloseHandle(job)
            raise ctypes.WinError(ctypes.get_last_error())
        process, supervisor = psutil.Process(child.pid), psutil.Process()
        print(json.dumps(dict(stage='monitor_started', pid=child.pid, hard_job_memory_limit_bytes=HARD_WORKER_BYTES, rss_guard_bytes=TREE_RSS_LIMIT)), flush=True)
        last_report = started
        while child.poll() is None:
            rss = private = 0
            try:
                for p in [process] + process.children(recursive=True):
                    try:
                        mi = p.memory_info()
                        rss += mi.rss
                        private += getattr(mi, 'private', 0)
                    except psutil.NoSuchProcess:
                        pass
            except psutil.NoSuchProcess:
                pass
            supervisor_rss = supervisor.memory_info().rss
            peak_rss = max(peak_rss, rss+supervisor_rss)
            peak_private = max(peak_private, private)
            samples += 1
            now = time.monotonic()
            samples_file.write(f'{now-started:.3f},{rss},{private},{supervisor_rss}\n')
            samples_file.flush()
            if rss+supervisor_rss > TREE_RSS_LIMIT:
                guard_triggered = True
                child.kill()
                break
            if now-last_report >= 30:
                print(json.dumps(dict(stage='monitor', elapsed_seconds=round(now-started,1), tree_and_supervisor_rss_bytes=rss+supervisor_rss, peak_rss_bytes=peak_rss)), flush=True)
                last_report = now
            time.sleep(.25)
        code = child.wait()
    queried = bool(kernel.QueryInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info), None))
    kernel.CloseHandle(job)
    receipt = dict(status='PASS' if code == 0 and not guard_triggered else 'FAIL', exit_code=code,
                   command=command, pid=child.pid, elapsed_seconds=time.monotonic()-started,
                   requested_max_bytes=3_000_000_000, hard_job_memory_limit_bytes=HARD_WORKER_BYTES,
                   hard_memory_limit_applied=True, peak_job_private_bytes=int(info.PeakJobMemoryUsed) if queried else None,
                   rss_guard_bytes=TREE_RSS_LIMIT, peak_sampled_tree_plus_supervisor_rss_bytes=peak_rss,
                   peak_sampled_worker_tree_private_bytes=peak_private, sample_interval_seconds=.25, samples=samples,
                   rss_guard_triggered=guard_triggered, threads_per_math_library=1,
                   scope='worker Job Object private committed memory hard cap; tree+supervisor RSS sampled separately')
    (ROOT / receipt_name).write_text(json.dumps(receipt, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(receipt), flush=True)
    return 0 if receipt['status'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
