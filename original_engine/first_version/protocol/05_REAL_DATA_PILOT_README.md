# Real-data pilot status

## Completed checkpoint

`pilot_2016.py` runs over the complete 2016 utility-grant partition in the local PatentsView snapshot. It does not claim ten-year coverage.

It records:

- selected utility grant IDs and grant dates;
- title/abstract decision lexicon status;
- strict AI CPC-prefix intersection;
- assignee and CPC-group incidence rows;
- top co-occurrence pairs and the simple independence O/E diagnostic;
- citation rows from 2016 utility grants, with known same-year target dates separated from unknown target dates;
- compressed output paths and elapsed time.

The script's AI×Decision classification is deliberately a frozen first tier, not a claim that the lexicon is the only valid AI taxonomy. Later tiers must be sensitivity partitions, not replacements.

## Current result file

The machine-readable result is written to:

`C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\work\pilot_2016_results.json`

The incidence files are written to:

`C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\`

## Interpretation guard

This pilot establishes that the official-style grant tables can be joined and partitioned reproducibly. It is not yet a full SH benchmark result: inventor is pending, native Burchard–Cornwell is formula-pending, the 2016 citation pilot reports only bounded lag knowledge, and the ten-year rolling-window computation remains a later checkpoint.

