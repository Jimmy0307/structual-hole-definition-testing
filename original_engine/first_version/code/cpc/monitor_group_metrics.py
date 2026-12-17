"""Separate monitored attempts; never overwrite original network receipts."""
import argparse
from ctypes import wintypes
import ctypes
from datetime import datetime,timezone
import json
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil
from run_monitored import memory_job,HARD_WORKER_BYTES,TREE_RSS_LIMIT

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'group_metrics'


def prepare_resume(out):
    """Quarantine incomplete/corrupt checkpoints; the worker recomputes them.

    A kill between atomic Parquet rename and ledger append must never make an
    unrecorded batch silently reusable. Files with matching recorded hashes
    are left untouched. Historical ledger records remain for audit.
    """
    ledger=OUT/'batch_timings.jsonl'
    records={}
    valid_lines=[]
    damaged_lines=0
    if ledger.exists():
        for line in ledger.read_text(encoding='utf-8').splitlines():
            try:
                record=json.loads(line)
            except json.JSONDecodeError:
                damaged_lines+=1
                continue
            records[record['start']]=record
            valid_lines.append(line)
        if damaged_lines:
            (out/'ledger_before_recovery.jsonl').write_bytes(ledger.read_bytes())
            temporary=ledger.with_suffix('.jsonl.tmp')
            temporary.write_text('\n'.join(valid_lines)+'\n',encoding='utf-8')
            temporary.replace(ledger)
    checked=quarantined=0
    for path in sorted((OUT/'batches').glob('batch_*.parquet')):
        start=int(path.stem.split('_')[1])
        with path.open('rb') as f:
            digest=hashlib.file_digest(f,'sha256').hexdigest()
        record=records.get(start)
        if record is not None and digest==record['parquet_sha256']:
            checked+=1
            continue
        destination=out/'quarantined_checkpoints'/path.name
        destination.parent.mkdir(exist_ok=True)
        if not path.resolve().is_relative_to(OUT.resolve()) or not destination.resolve().is_relative_to(OUT.resolve()):
            raise RuntimeError('Checkpoint recovery outside CPC metric scope')
        path.replace(destination)
        quarantined+=1
    result=dict(hash_verified_reusable_batches=checked,quarantined_batches_to_recompute=quarantined,
                incomplete_ledger_lines_preserved_and_removed=damaged_lines)
    (out/'RESUME_PREFLIGHT.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--phase',choices=['profile','run','verify'],required=True)
    parser.add_argument('--batch-size',choices=[16,32],type=int,default=32)
    args=parser.parse_args()
    attempt=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'_'+args.phase
    out=OUT/'attempts'/attempt
    out.mkdir(parents=True,exist_ok=False)
    resume=prepare_resume(out) if args.phase=='run' else None
    kernel,job,info=memory_job()
    env=os.environ.copy()
    env.update(PYTHONDONTWRITEBYTECODE='1',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1')
    command=[sys.executable,'-B','-u',str(ROOT/'run_group_metrics.py'),'--phase',args.phase,'--batch-size',str(args.batch_size)]
    started=time.monotonic();peak_rss=peak_private=samples=0;guard=False;last=started
    with (out/'execution.log').open('w',encoding='utf-8') as log,(out/'memory_samples.csv').open('w',encoding='utf-8') as csv:
        csv.write('elapsed_seconds,worker_tree_rss_bytes,worker_tree_private_bytes,supervisor_rss_bytes\n')
        child=subprocess.Popen(command,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        if not kernel.AssignProcessToJobObject(job,wintypes.HANDLE(int(child._handle))):
            child.kill();child.wait();kernel.CloseHandle(job)
            raise ctypes.WinError(ctypes.get_last_error())
        process=psutil.Process(child.pid);supervisor=psutil.Process()
        print(json.dumps(dict(stage='monitor_started',phase=args.phase,pid=child.pid,attempt=attempt,hard_job_bytes=HARD_WORKER_BYTES)),flush=True)
        while child.poll() is None:
            rss=private=0
            try:
                for p in [process]+process.children(recursive=True):
                    try:
                        memory=p.memory_info();rss+=memory.rss;private+=getattr(memory,'private',0)
                    except psutil.NoSuchProcess:
                        pass
            except psutil.NoSuchProcess:
                pass
            supervisor_rss=supervisor.memory_info().rss
            peak_rss=max(peak_rss,rss+supervisor_rss);peak_private=max(peak_private,private);samples+=1
            now=time.monotonic()
            csv.write(f'{now-started:.3f},{rss},{private},{supervisor_rss}\n');csv.flush()
            if rss+supervisor_rss>TREE_RSS_LIMIT:
                guard=True;child.kill();break
            if now-last>=30:
                print(json.dumps(dict(stage='monitor',phase=args.phase,elapsed_seconds=round(now-started,1),rss_bytes=rss+supervisor_rss,peak_rss_bytes=peak_rss)),flush=True)
                last=now
            time.sleep(.25)
        code=child.wait()
    queried=bool(kernel.QueryInformationJobObject(job,9,ctypes.byref(info),ctypes.sizeof(info),None))
    kernel.CloseHandle(job)
    receipt=dict(status='PASS' if code==0 and not guard else 'FAIL',phase=args.phase,exit_code=code,attempt=attempt,
                 resume_preflight=resume,
                 command=command,elapsed_seconds=time.monotonic()-started,requested_max_bytes=3_000_000_000,
                 hard_memory_limit_applied=True,hard_job_private_limit_bytes=HARD_WORKER_BYTES,
                 peak_job_private_bytes=int(info.PeakJobMemoryUsed) if queried else None,
                 peak_sampled_tree_plus_supervisor_rss_bytes=peak_rss,peak_sampled_worker_private_bytes=peak_private,
                 rss_guard_bytes=TREE_RSS_LIMIT,rss_guard_triggered=guard,sample_interval_seconds=.25,samples=samples,
                 log=str(out/'execution.log'),samples_file=str(out/'memory_samples.csv'))
    text=json.dumps(receipt,indent=2)+'\n'
    (out/'RESOURCE_RECEIPT.json').write_text(text,encoding='utf-8')
    worker_name={'profile':'PROFILE_RECEIPT.json','run':'EXECUTION_RECEIPT.json','verify':'VERIFICATION_RECEIPT.json'}[args.phase]
    if code==0 and (OUT/worker_name).exists():
        (out/'WORKER_RECEIPT.json').write_bytes((OUT/worker_name).read_bytes())
    (OUT/f'{args.phase.upper()}_RESOURCE_RECEIPT.json').write_text(text,encoding='utf-8')
    print(json.dumps(receipt),flush=True)
    return 0 if receipt['status']=='PASS' else 1


if __name__=='__main__':
    sys.exit(main())
