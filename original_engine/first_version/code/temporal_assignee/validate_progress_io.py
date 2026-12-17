"""Exercise sharing-error fallback in an isolated owned validation directory."""
import json
from pathlib import Path
from unittest.mock import patch
import run_temporal_core as c

original_root=c.ROOT
validation_root=original_root/'validation'/'progress_io'
validation_root.mkdir(parents=True,exist_ok=True)
c.ROOT=validation_root
payload={'status':'SYNTHETIC_IO_CHECK','no_metric_execution':True}
with patch.object(Path,'replace',side_effect=PermissionError('synthetic Windows sharing violation')) as replace:
    with patch.object(c.time,'sleep',return_value=None):
        c.write_json(validation_root/'PROGRESS.json',payload)
    attempts=replace.call_count
files=list(validation_root.glob('PROGRESS.*.json'))
passed=attempts==20 and bool(files) and json.loads(files[-1].read_text())==payload
if not passed:raise AssertionError('Nonfatal unique progress fallback failed')
c.ROOT=original_root
c.write_json(original_root/'validation'/'PROGRESS_IO_SELFTEST.json',dict(
    status='PASS_SYNTHETIC_PROGRESS_IO_FALLBACK',replace_attempts=attempts,
    sharing_error_nonfatal=True,unique_snapshot_written=True,no_metric_execution=True,
    implementation_sha256=c.sha(original_root/'run_temporal_core.py')))
print('PASS: 20 sharing retries, unique progress snapshot, no metric execution')
