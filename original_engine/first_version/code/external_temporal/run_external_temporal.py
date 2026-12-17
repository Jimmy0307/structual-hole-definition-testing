"""Supervise the fixed temporal evaluation with a strict 2e9-byte RSS ceiling."""
import json, os, subprocess, sys, time
from datetime import datetime,timezone
from pathlib import Path
import psutil

OUT=Path(__file__).resolve().parent
LIMIT=2_000_000_000
def main():
    env=os.environ.copy()
    for k in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:env[k]='1'
    peak=0;samples=[];stopped=False;start=time.perf_counter()
    with (OUT/'EXECUTION_LOG.txt').open('w',encoding='utf-8') as log:
        child=subprocess.Popen([sys.executable,'-B',str(OUT/'temporal_worker.py')],stdout=log,stderr=subprocess.STDOUT,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        while child.poll() is None:
            processes=[psutil.Process(os.getpid())]
            try:processes+=psutil.Process(child.pid).children(recursive=True)+[psutil.Process(child.pid)]
            except psutil.Error:pass
            rss=0
            for proc in processes:
                try:rss+=proc.memory_info().rss
                except psutil.Error:pass
            peak=max(peak,rss)
            samples.append({'elapsed_seconds':round(time.perf_counter()-start,3),'process_tree_rss_bytes':rss})
            if rss>LIMIT:
                stopped=True
                for proc in reversed(processes[1:]):
                    try:proc.kill()
                    except psutil.Error:pass
                child.wait();break
            time.sleep(1)
    result={'checked_utc':datetime.now(timezone.utc).isoformat(),'status':'RESOURCE_STOP_NOT_PASS' if stopped else ('WORKER_EXIT_OK' if child.returncode==0 else 'WORKER_FAILED_NOT_PASS'),'returncode':child.returncode,'peak_process_tree_rss_bytes':peak,'ceiling_bytes':LIMIT,'note':'2,000,000,000 bytes is stricter than protocol 2 GiB ceiling','elapsed_seconds':time.perf_counter()-start,'samples':samples}
    (OUT/'RESOURCE_RECEIPT.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='samples'}),flush=True)
    if child.returncode:sys.exit(child.returncode)
if __name__=='__main__':main()
