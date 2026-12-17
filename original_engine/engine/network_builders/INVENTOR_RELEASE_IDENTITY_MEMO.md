# Inventor release identity: decision memo (2026-12-08)

**Decision:** `BLOCKED_INPUT:INVENTOR_RELEASE_IDENTITY_UNPROVEN_NO_OFFICIAL_PER_FILE_SHA256_OR_RELEASE_ID`

This status applies to all 25 windows of `inventor_projection` (one_mode_undirected) and `inventor_patent_incidence` (two_mode). The rows are in `NETWORK_MANIFEST_inv_cit_asg.csv`.

- No receipt was written.
- Nothing was copied out of Downloads.
- `networks\staging\` was not created.

Abbreviations used below:
- `S` = offline_supervisor_20261208
- `O` = offline_engineering_20261207
- `R` = revision_20261203

## 1. What the conflicting records say

| # | Record (path under `O`) | Written | Statement about `g_inventor_disambiguated.tsv.zip` |
|---|---|---|---|
| A | `official_data_intake_20261207\OFFICIAL_DATA_PROVENANCE_ADJUDICATION_V2_20261207.json` | 2026-12-07 | `archives.same_release_as_new_inventor = NOT_VERIFIED`. The 12 older ZIPs plus the new inventor ZIP "cannot be bound as one verified release". |
| B | `official_release_adjudication_correction_20261207\OFFICIAL_RELEASE_ADJUDICATION_CORRECTION_20261207.json` | 17:54 | `inventor_archive_presence_gate = PRESENT_CRC_PASS_RELEASE_IDENTITY_UNVERIFIED` (11,022 rows), `archive_to_release_binding_gate = BLOCKED_NO_PER_FILE_OFFICIAL_RELEASE_BINDING`, and the date pair 2026-04-14 / 2025-12-31 is `BLOCKED`. The PDF was read by text-extraction order. |
| C | `...\final_provenance_resolution_20261207\RELEASE_NOTES_VISUAL_ADJUDICATION_20261207.json` | 19:16 | A visual reading of the PDF (sha256 `71a72fc0…a7b9`, p.3) reverses B's date reading: 2026-04-14 → 2025-12-31 and 2025-12-10 → 2025-09-30. |
| D | `...\final_provenance_resolution_20261207\DATA_RELEASE_BINDING_RECEIPT_20261207.json` and `ODP_ARCHIVE_DOWNLOAD_EVIDENCE_13_20261207.csv` | 19:16 | `PASS_FOR_ARCHIVE_SOURCE_AND_DATA_CUTOFF`. See the detail below the table. |
| E | `...\final_provenance_resolution_20261207\finalize_provenance_resolution.py` line 143 → `RUN_QUEUE_SOURCE_GATE_*` | 19:16 | It rewrites every `INVENTOR_ARCHIVE_NOW_PRESENT` gate to `...; INVENTOR_FILE_SOURCE_VERIFIED` (3,375 rows). It does not rewrite B's identity field. |
| F | `R\01_FINAL_MEASUREMENT_CONTRACT.md` §2 (sha256 `88efd290…`) | frozen 2026-12-04 | Inventor projection: "Blocked until a consistent official inventor product and release are available." |
| G | `O\production_execution_recalculation_20261207_v3\FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json` (sha256 `24a74f56…`) `network_layers.inventor` | frozen | "Native patent×disambiguated-inventor incidence and inventor projection are separate domains; no full production network is accepted yet." |
| H | `S\docs\NETWORK_ARTIFACT_CONTRACT_V1.md` §1 | 2026-12-08 | It names "inventor release identity" as an example of an element that is not frozen. |

Detail for record D:
- The ZIP is bound to product PVGPATDIS with URL filter `fileDataToDate=2025-12-31`. The evidence is the Edge download history (completed 2026-12-07T03:41:14Z, 707,503,691 bytes received, equal to the local size) and the Zone.Identifier.
- `official_sha256_published = NOT_FOUND_IN_CAPTURED_METADATA`.
- `shared_opaque_release_id = NOT_PUBLISHED_IN_CAPTURED_METADATA`.

So the conflict is exact: B (identity unverified) is the earlier record. D and E later upgraded the source and cutoff binding to PASS, but the identity field itself was never re-adjudicated. That upgrade rests on browser download metadata. It does not rest on an official file hash.

## 2. SHA-256 facts (re-measured this run)

The re-measurement was a read-only probe run with `python -I`: `networks\builders\inventor_identity_probe.py` → `networks\inventor_identity\INVENTOR_IDENTITY_PROBE.json`.

| Item | Value |
|---|---|
| Path | `C:\Users\user\Downloads\g_inventor_disambiguated.tsv.zip` |
| sha256 (re-hashed now) | `f1148d8c57e2c7d28062b4f572d9a9060eb537c4c62f54d69c63a047b7944385` |
| Bytes | 707,503,691 |
| Equal to the local receipts | A, B, D, `OFFICIAL_ODP_ARCHIVE_INVENTORY_20261207.csv` and `S\registry\RAW_INPUT_SHA256_RECHECK.csv`: **yes**. All of these are locally computed hashes. |
| Official (USPTO/ODP-published) sha256 for release 2026-04-14 / as-of 2025-12-31 | **None exists in any record.** D states explicitly that none is published. |
| Member | `g_inventor_disambiguated.tsv`, timestamp 2026-03-04 18:03:54, CRC `8eeb92ed`, verified by a full read |
| Member timestamps of the 12 other ZIPs | 2026-02-09 to 2026-02-12, downloaded 2026-11-19/20 |
| Header | Matches the PVGPATDIS dictionary (7 columns) |

**Answer to "does the ZIP match the recorded official-release sha256":** it matches every *locally recorded* sha256. No *official-release* sha256 exists to match against. Identity therefore rests on these inferences, not on proof:
- download-URL and cutoff metadata;
- an unversioned URL that was fetched 17 days after the other granted ZIPs;
- a different member build date.

## 3. Content consistency (counts only; no names, gender or location were read)

- 24,037,380 rows; 0 blank `inventor_id`.
- **Every one** of the 3,247,494 ALL_UTILITY cohort patents (2016–2025) has ≥1 inventor row. That includes every 2025 patent, so grants after 2025-09-30 are covered.
- 0 rows have a numeric patent_id above the cohort maximum (12,514,138).
- The content is therefore consistent with a 2025-12-31 cutoff, and not with the 2025-09-30 cutoff or a later one. Consistency is not identity: a rerun of disambiguation under the same cutoff would pass the same test.

The diagnostic counts below are what a build would produce. They are not receipts.

| Window | Dedup incidence rows | Distinct inventor_id | Max team size |
|---|---|---|---|
| year_2016 | 856,101 | 458,712 | 42 |
| pooled | 9,779,795 | 2,090,772 | 133 |

The probe also found 778 duplicate (patent, inventor_id) rows on cohort patents.

## 4. Node unit and projection (for when identity is resolved)

- **Frozen text (F, G):** "disambiguated inventors"; "patent×disambiguated-inventor incidence"; projection weights binary / count / fractional 1/(s−1) are separate variants (01 §2, G `projection`).
- **What the frozen contracts do not state:** the column. The dictionary names `inventor_id` ("unique inventor id generated by the disambiguation algorithm"). It is the only disambiguated-inventor key in the file, but the binding of node unit to `inventor_id` should be written into the contract when identity is resolved.
- **Fractional rule:** stated generically in 01 §2. The artifact contract permits a fractional column only where the layer's rule is frozen.

## 5. What unblocks it (any one of these)

1. An ODP-published per-file sha256, file listing or release/version ID that equals `f1148d8c…4385` for PVGPATDIS 2026-04-14 / 2025-12-31.
2. A human-signed amendment of F/G stating that the URL+cutoff download binding (D) is accepted as the inventor release identity. It must also bind the node unit to `inventor_id`.

After either one: copy the ZIP into a stable data folder, verify the sha256, stage the table under `networks\staging\`, then build both layers.
