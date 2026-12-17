# Independent audit: REGISTRY_ADDENDUM_P3 (2026-12-09)


**What was checked.** The four source PDFs are in the Downloads folder, and their sha256 values match the registry. I compared each cited equation with the extracted text. Every sha in the addendum and evidence matches its file. The tests pass (18). My own from-scratch oracle, which does not call native code or compute_chunk, agrees on 80 binary and 60 weighted random graphs (error ≤ 3e-14). The plugin gives 3.5 on the Everett & Borgatti worked example.

**Why blocked.** All four carried the exception BASELINE_METHOD_LEVEL_LINK_GAP: the registry had no exact function, test or oracle mapped to them. The addendum supplies those links, so it resolves the gap rather than sidestepping it.

**Relative tolerance:** justified. Raw ego-betweenness and RSH are unbounded sums, and near 1e7 the float64 spacing alone is about 2e-9. The max(1, ·) floor keeps the absolute rule for small values.

## Verdicts

- **ego_betweenness: CONFIRM_UNLOCK.** The formula is on journal pp. 33–34 (PDF pp. 3–4). Add the paper's 3.5 example to the tests.
- **RSH_binary_sociocentric: CONFIRM_UNLOCK.** RSH = ½ × the sum over ordered pairs, divided by N(N−1)/2, matches pp. 153–154. The whole-network boundary is a declared registry choice.
- **ISH_degree_weighted: CONFIRM_WITH_CONDITIONS.** The ISH registry row hashes only extended_measures.py. The code that runs is weighted_projection.score_weighted, hashed only in other rows, and the plugin rebuilds W = k_i + k_j itself. Conditions: say so in the evidence (its "matches_registry: true" overstates this), and correct "Table 2 (11 nodes)" to 10. Isolate = None is derived; the source does not state it.
- **JS_seven_count_O1: CONFIRM_WITH_CONDITIONS.** The equations match on PDF pp. 5–7, but the registry marks this PDF's page numbers as not trusted. Cite equation anchors instead. Label "population moments" as derived, not quoted. The 50 CPC_group JS7 cells stay KEEP_BLOCKED_RESOURCE: the addendum row and the plugin domain are both assignee_projection only.

## Assignee-lane acceptance: safe only with conditions

Today addendum_grant has these gaps:

- A blank network_layer matches every layer.
- The last matching row wins.
- Only the evidence sha is checked, not the row's plugin, native or test sha or base_registry_sha256.
- The addendum file is not hash-pinned.

Before the ASSIGNEE_P0_GRAPH lane reads the addendum, close those gaps:

1. Pin the addendum sha.
2. Require an exact layer match.
3. Allow only these four methods.
4. Enforce the row's sha columns when cells are prepared, run and accepted.
5. Keep the cells already accepted.
