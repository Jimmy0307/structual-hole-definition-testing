"""3 GB guard; imports the existing memory-job helper READ ONLY."""
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime,timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

ROOT=Path(__file__).resolve().parent


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--verify',action='store_true')
    args=parser.parse_args()
    helper_path=ROOT.parent/'cpc'/'run_monitored.py'
    spec=importlib.util.spec_from_file_location('read_only_cpc_memory_helper',helper_path)
    helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
    kernel,job,info=helper.memory_job()
    attempt=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out=ROOT/'attempts'/attempt;out.mkdir(parents=True,exist_ok=False)
    env=os.environ.copy();env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1')
    worker='verify_diffusion.py' if args.verify else 'run_diffusion.py'
    command=[sys.executable,'-X','utf8','-B','-u',str(ROOT/worker)]
    start=time.perf_counter();last=start;peak_rss=peak_private=samples=0;trigger=False
    with (out/'execution.log').open('w',encoding='utf-8') as log,(out/'memory_samples.csv').open('w',encoding='utf-8') as csv:
        csv.write('elapsed_seconds,worker_tree_rss_bytes,worker_tree_private_bytes,supervisor_rss_bytes\n')
        child=subprocess.Popen(command,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        if not kernel.AssignProcessToJobObject(job,wintypes.HANDLE(int(child._handle))):
            child.kill();child.wait();kernel.CloseHandle(job);raise ctypes.WinError(ctypes.get_last_error())
        process=psutil.Process(child.pid);supervisor=psutil.Process()
        print(json.dumps(dict(stage='monitor_started',pid=child.pid,attempt=attempt,hard_job_private_bytes=helper.HARD_WORKER_BYTES)),flush=True)
        while child.poll() is None:
            rss=private=0
            try:
                for p in [process]+process.children(recursive=True):
                    try:
                        m=p.memory_info();rss+=m.rss;private+=getattr(m,'private',0)
                    except psutil.NoSuchProcess:pass
            except psutil.NoSuchProcess:pass
            supervisor_rss=supervisor.memory_info().rss;now=time.perf_counter()
            peak_rss=max(peak_rss,rss+supervisor_rss);peak_private=max(peak_private,private);samples+=1
            csv.write(f'{now-start:.3f},{rss},{private},{supervisor_rss}\n');csv.flush()
            if rss+supervisor_rss>helper.TREE_RSS_LIMIT:trigger=True;child.kill();break
            if now-last>=30:
                print(json.dumps(dict(stage='monitor',elapsed_seconds=round(now-start,1),rss_bytes=rss+supervisor_rss,peak_rss_bytes=peak_rss)),flush=True);last=now
            time.sleep(.25)
        code=child.wait()
    queried=bool(kernel.QueryInformationJobObject(job,9,ctypes.byref(info),ctypes.sizeof(info),None));kernel.CloseHandle(job)
    receipt=dict(status='PASS' if code==0 and not trigger else 'FAIL',exit_code=code,attempt=attempt,phase='verify' if args.verify else 'run',
                 elapsed_seconds=time.perf_counter()-start,requested_max_bytes=3_000_000_000,
                 hard_memory_limit_applied=True,hard_job_private_limit_bytes=helper.HARD_WORKER_BYTES,
                 peak_job_private_bytes=int(info.PeakJobMemoryUsed) if queried else None,
                 peak_sampled_tree_plus_supervisor_rss_bytes=peak_rss,peak_sampled_worker_private_bytes=peak_private,
                 samples=samples,sample_interval_seconds=.25,rss_guard_triggered=trigger,
                 log=str(out/'execution.log'),memory_samples=str(out/'memory_samples.csv'))
    resource_name='VERIFICATION_RESOURCE_RECEIPT.json' if args.verify else 'RESOURCE_RECEIPT.json'
    worker_receipt='VERIFICATION_RECEIPT.json' if args.verify else 'EXECUTION_RECEIPT.json'
    text=json.dumps(receipt,indent=2)+'\n';(out/'RESOURCE_RECEIPT.json').write_text(text,encoding='utf-8');(ROOT/resource_name).write_text(text,encoding='utf-8')
    if code==0:(out/'WORKER_RECEIPT.json').write_bytes((ROOT/worker_receipt).read_bytes())
    print(json.dumps(receipt),flush=True)
    return 0 if receipt['status']=='PASS' else 1


if __name__=='__main__':sys.exit(main())
