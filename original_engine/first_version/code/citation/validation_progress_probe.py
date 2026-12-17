"""Read-only progress probe for this task's long validation process."""
import json
import sys
from pathlib import Path
from datetime import datetime, timezone

progress = {'updated_utc': datetime.now(timezone.utc).isoformat()}
for frame in sys._current_frames().values():
    current = frame
    while current:
        if Path(current.f_code.co_filename).name == 'validate_outputs.py' and current.f_code.co_name == 'main':
            local = current.f_locals
            progress.update(line=current.f_lineno, checked_raw_rows=local.get('cursor'),
                            partition=str(local.get('path')), full_grant_join_sample_targets=len(local.get('full_join_sample', {})))
        current = current.f_back
probe_dir = Path(r'C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203\citation')
(probe_dir/'VALIDATION_CHECKPOINT.json').write_text(json.dumps(progress, indent=2), encoding='utf-8')
