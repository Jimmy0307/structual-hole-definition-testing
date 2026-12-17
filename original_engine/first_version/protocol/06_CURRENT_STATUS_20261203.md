# Current status — 2026-12-03

## What has been executed

- Protocol and method registry frozen under `SHMB-20261202-v1`.
- Synthetic oracle: 5/5 tests pass, including Johnson–Sasson seven-term sum-to-constraint checks.
- Official-style PatentsView grant inventory completed.
- SHA256 manifest completed for grant, assignee, CPC, abstract, and citation archives; inventor archive is recorded missing.
- Complete 2016 non-withdrawn utility partition processed as a real-data checkpoint.
- 2016 assignee incidence and a bounded one-mode measurement checkpoint completed.
- 2016 CPC incidence/O/E completed; CPC full projection metrics remain pending because the materialized projection exceeded the bounded run's practical resource budget.

The 2016 assignee metrics file contains 1,144 rows (1,000 all-utility eligible-degree egos plus 144 AI×Decision egos). Johnson–Sasson was computed for 1,077 rows; the maximum absolute difference between its seven-term sum and Burt constraint was `8.05e-16`.

## Current counts

| Item | Count/status |
|---|---:|
| Raw utility grants, 2016–2025 | 3,261,532 |
| Primary utility grants excluding withdrawn, 2016–2025 | 3,247,494 |
| Primary utility grants excluding withdrawn, 2016 | 303,049 |
| Strict first-tier AI × Decision grants, 2016 | 216 |
| Assignee projection nodes/edges, 2016 | 43,414 / 7,135 |
| Assignee AI × Decision nodes in incidence, 2016 | 144 |
| Citation rows from 2016 utility grants | 5,624,578 |
| Citation lag known in bounded pilot | 10,580 |
| Citation lag unknown in bounded pilot | 5,613,998 |
| 2026 in local grant snapshot | not present; not interpreted as real-world zero |

## What the patent data already clarify

1. O/E is a co-occurrence/association diagnostic. It is not a Burt score and low O/E is not itself a structural hole.
2. P, Q, and PQ separate open-pair volume from exclusivity. The oracle and patent-network code keep these components separate.
3. Burt constraint is not interchangeable with P/Q/PQ. Its Johnson–Sasson decomposition is a diagnostic of what drives constraint, not a replacement theory.
4. The patent records establish observed network structure. They do not, by themselves, establish that an inventor/assignee used a hole, gained control, exchanged information, or improved innovation. A true hypothesis validation needs a declared outcome and a time-safe design.

## Pending and not-applicable items

- Inventor layer: pending official ODP access; current metadata endpoint and legacy inventor URL returned 403, with no local API key.
- Burchard–Cornwell: eligible native two-mode family, exact original formula still formula-pending; no projected Burt substitute is labelled as it.
- Opsahl native two-mode closure: registry and incidence are ready; computation is a later checkpoint.
- Gould–Fernandez: default not applicable until a predeclared, mutually exclusive directed role partition exists; patent citation direction alone does not supply one.
- CPC full projection metrics and ten-year rolling windows: pending checkpoint, not claimed complete.

