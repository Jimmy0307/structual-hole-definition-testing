# Six-cycle closure erratum

**Erratum ID:** SHMB-ERRATUM-20261204-01  
**Status:** Corrected computation verified for the 2016 assignee incidence layer; legacy fixture output is superseded.  
**Scope:** Native two-mode closure only. This erratum does not change projected one-mode triangle closure, Burt scores, or any frozen baseline file.

## What was wrong

The legacy function `scripts/sh_measures.py:native_two_mode_four_paths` loops over a focal left-side node `x`, two of its right-side neighbors `r` and `s`, and another left-side node `y` shared by `r` and `s`. The sequence it counts is therefore `x-r-y-s-x`. It returns to `x`: this is a four-cycle with only three distinct nodes, not a simple length-four path on five distinct nodes. Its numerator then searches for another right-side neighbor of `x` and `y`; that test does not turn the counted object into the required closure of a five-node path.

The intended Opsahl coefficient counts a simple four-path whose sequence is `x-r-y-s-z`, with `x`, `y`, and `z` distinct and `r` and `s` distinct. Such a path is closed when some third opposite-side node `t`, different from `r` and `s`, is adjacent to both endpoints `x` and `z`. The resulting cycle `x-r-y-s-z-t-x` has six distinct ties and six distinct nodes. The coefficient is closed eligible four-paths divided by eligible four-paths. If the denominator is zero, the local coefficient is undefined, not zero.

This is the measure described in Opsahl, “Triadic closure in two-mode networks: Redefining the global and local clustering coefficients,” *Social Networks* 35(2), 159–167, DOI [10.1016/j.socnet.2011.07.001](https://doi.org/10.1016/j.socnet.2011.07.001). Opsahl’s technical explanation states that the path has five nodes and is closed when it belongs to at least one six-cycle ([author’s explanation](https://toreopsahl.com/tnet/two-mode-networks/clustering/)). This is a two-mode closure statistic, not a Burt structural-hole score or a substitute for Burchard–Cornwell effective size.

## Minimal counterexamples

The saved legacy oracle fixture produced `four_paths=4`, `closed_by_six_cycle=0`, `closure=0`. The independent corrected path enumerator finds `four_paths=5`, `closed_four_paths=3`, `closure=0.6` on the same incidence list. The old and corrected values therefore do not describe the same denominator.

On complete bipartite `K2,3`, the legacy function returns `6/6=1.0` by counting repeated-start four-cycles. There are no eligible simple four-paths with five distinct nodes in `K2,3`; the corrected coefficient is undefined. This falsifies the legacy implementation directly.

## Affected and unaffected artifacts

| Artifact | Disposition | Evidence |
|---|---|---|
| `scripts/sh_measures.py:native_two_mode_four_paths` | Legacy code preserved; invalid for the stated simple-four-path/six-cycle estimand | SHA256 `b9e5f963fb06cc35a09c53fbd5942228dabcfa1b19906a68b4d59a3d556ab5c2` |
| `scripts/run_oracle.py` | Its `bipartite` output is based on the invalid legacy function; script preserved | SHA256 `72cd01cb7a831d8bdb3ae2d3c96201ca8a8f68a1ae6fbf2433f3e4bbb156ddbb` |
| `tests/test_oracle.py` and its legacy bipartite assertion | Not an independent oracle for the path definition; retain as historical test only | SHA256 `bf046fe787353522a7b72b1e83d4e21887d5ee9db7c3dbbe87f16530feba92e2` |
| `work/oracle_results.json:bipartite` | **`SUPERSEDED_INVALID_MEASUREMENT`**; preserved byte-for-byte and must not support a methods claim | SHA256 `914047626d2fb0130e0f29ad6a39ce25197bad28c37f0004203dd036e2a568ce` |
| `work/pilot_2016_results.json` | Unaffected: it contains no native two-mode closure output | SHA256 `eefad0b376fdadd9251565b681117e8a3345b5cb881eb868cbc9dc29022df3ee` |
| `work/pilot_2016_assignee_metrics.csv.gz` | Unaffected for this erratum: its closure is the one-mode projected alter-pair/triangle measure, a different estimand | Legacy pilot receipt and report labels it as projected assignee metrics |
| `revision_20261203/opsahl/ASSIGNEE_NATIVE_CLOSURE.parquet` | Corrected real-data result; remains valid | SHA256 `32a92e1b566cefbd80f64d8d1b9b189d826255525a69cebb1e9133b75cab5447` |

Search of the benchmark tree found the legacy function called only by `run_oracle.py` and its historical test. No native-closure field is present in the frozen 2016 pilot results. Thus the evidence supports superseding the legacy oracle record, not recalculating the Burt/projected-metric tables.

## Corrected implementation and independent validation

The sidecar implementation is `revision_20261203/opsahl_native.py` (SHA256 `01a8f19a8976d48b808456cd566263a48a2145ac3636cb5f23ee7817160abadb`). It counts unordered endpoint pairs and compresses repeated incidence assignments without allocating a dense matrix. Its reference implementation explicitly enumerates paths on five distinct vertices. The independent exhaustive incidence audit covers all 512 binary `3 x 3` incidence matrices and passes.

The real 2016 assignee run uses the preserved incidence file with SHA256 `414b1544957527c3ddd64fe2cd434b8a071662de48052f712465aea5363a4bb2`. It reports 706,697 eligible simple four-paths, of which 116,267 are closed, for global closure `0.16452171156804118`; 1,492 of 43,414 observed assignees have a nonempty local denominator. The all-node table and execution receipt are retained under `revision_20261203/opsahl/`. This result is binary, assignee-primary-mode only; it does not establish weighted, CPC, inventor, or economic-brokerage findings.

The previously accepted exhaustive simple-graph enumeration of 1,024 five-node and 32,768 six-node graphs was not rerun. The closure-specific 512-matrix oracle and the retained actual-data receipt are the relevant evidence for this correction.

## Interpretation after correction

Do not compare `0.16452` with projected one-mode triangle closure as if the denominators were interchangeable. The native statistic uses simple two-mode four-path opportunities; projected closure uses alter pairs and projected ties. The correction does not prove one construction is biased upward or that either score is the uniquely correct structural-hole measure. It establishes only which computation matches the named two-mode closure definition.
