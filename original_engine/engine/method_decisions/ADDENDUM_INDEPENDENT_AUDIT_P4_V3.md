# 獨立稽核：REGISTRY_ADDENDUM_P4_V3_CANDIDATE（2026-12-09）

稽核者沒有參與任何 C1/C1b 的建置。除了本報告以外，沒有修改任何檔案：config、registry、queue、plugin、supervisor、schtasks、git 都沒有動。live queue 只用 `mode=ro` URI 讀取。全程離線。

## 0. 結論

**整體判定：DO_NOT_PIN_AS_IS（候選檔不可原樣 pin）。**

7 個方法中：

- 6 個在數學上忠實於 native，也符合來源公式。
- **BC_redundancy_binary 的輸出單位與 88-method registry 的公式定義不一致**，必須 REJECT。
- 另有 2 列 `formula_source` 的引文錯誤：P 的作者寫錯；BC_effective_size_binary 的節號寫錯。

這些文字會原樣寫進每個 cell 的 `addendum_row` 溯源紀錄，所以不能先 pin 再補。修正方式是重建一個新的 candidate 檔（第 3 節），然後只需做 diff 層級的複核。

| method | 判定 |
|---|---|
| P | ADOPT_WITH_CONDITION（修正 formula_source 作者） |
| Q | ADOPT |
| PQ | ADOPT（建議把頁碼寫明是手稿頁或 PDF 頁，非必要） |
| JS_seven_binary_O1 | ADOPT |
| BC_effective_size_binary | ADOPT_WITH_CONDITION（修正節號） |
| BC_redundancy_binary | **REJECT**（輸出單位與 registry 不符，屬研究者決定） |
| BC_constraint_dyadic | ADOPT |

## 1. 我實際執行的檢查

- **來源 PDF。** 3 份來源 PDF 的 sha256 都與 evidence 記載一致：
  - BCON26 `7067f9c4…`
  - JS26 `79d42a97…`
  - BC18 `568a0a83…`

  我用 PyMuPDF 以 `-I -B` 模式抽出全文，輸出放在 `%TEMP%\p4audit`，不在專案內。JS26 的 Eq.(4)（PDF p.6）和 Eq.(5)（PDF p.8）另外渲染成影像，逐項目視核對。
- **自寫 oracle。** 腳本 `%TEMP%\p4audit\auditor_oracle.py` 依原文定義，用 `Fraction` 精確枚舉。它不呼叫 native，也不呼叫 `_p4_c1b_common` 的 port，只拿 plugin 的 `compute_chunk`/`graph_level` 輸出來比對。
- **閘門乾跑與測試。**
  - `simulate_gate_candidate.py`（只在記憶體中）：`ALL_EXPECTED: true`。
  - 7 個測試檔：`47 passed in 221.05s`。
- **其他核對。**
  - candidate sha 與 P3_V2 前 4 列逐位元組比對。
  - 每個 helper 的 sha 對 evidence 紀錄。
  - 讀取 queue CSV（sha `af04f64e…` 與 pin 一致）。
  - 用唯讀方式查詢 live queue.sqlite。
  - 量測檔與估算比對。

## 2. 稽核清單

### 1. 來源錨點：**FAIL（部分）**

| method | 錨點（我在 PDF 中親自確認的位置） | candidate 列文字 | 結果 |
|---|---|---|---|
| P | BCON26 §5，PDF p.16（手稿 p.13）："Let P be the number of absent alter–alter ties."；Table 1 在 PDF p.30 | 作者寫成 **"Burt, Cornwell et al. (2026)"**。PDF p.1 的引用是 *Everett, M., & Borgatti, S. (2026)*（DOI 10.1287/stsc.2026.0799），registry 的 baseline_source_candidate_refs 也寫 Everett & Borgatti 2026 | **FAIL（引文作者錯誤）**；公式錨點本身 PASS |
| Q | PDF p.16 有 c_ij 為全網共同鄰居、ego 也算在內、c_ij ≥ 1；PDF p.17 有 "Let Q be the mean of 1/cij over all brokered pairs"；Table 1 的 k=7 列印 "undefined" | 正確 | PASS |
| PQ | PDF p.17 有 PQ=Σ1/c_ij，並說它等於 Freeman 2-betweenness（手稿 p.14 = PDF p.17） | "p. 14" 是手稿頁碼，與同列的 "PDF pp.16-17" 混用 | PASS（LOW：建議改寫為「手稿 p.14 / PDF p.17」） |
| JS_seven_binary_O1 | JS26 Eq.(4) 在 PDF p.6（期刊 p.5），Eq.(5) 在 PDF p.8（期刊 p.7）。O_j=1 且為二元時，T2 = Var(p_ij)·ΣO_j = 0，T3 = \|N\|·Cov(O_j, p²) = 0。Eq.(5) 的第三項是 \|N_ij\|/\|N_j\|²，與 Eq.(4) 的 T5 一致 | 正確，以方程式為錨點 | PASS |
| BC_effective_size_binary | BC18 Eq.(6) 在 **§3.1**（PDF p.4），Eq.(7) 在 **§3.2**（PDF p.5）。p.5 原文有 "ranges from 0 (in the event of no same-class contacts)" | 寫成 **"Sec. 3.3 Eqs. (6)-(7)"**。registry 是 "section 3.2, Equation (7)" | **FAIL（節號錯誤）**；方程式錨點 PASS |
| BC_redundancy_binary | Eq.(6) 在 §3.1（PDF p.4）：r_ij = \|Γ(j)∩Γ(i)\|/\|Γ(i)\|，這是**雙元量** | 寫成 "Sec. 3.3 Eq. (6) … reported per ego as sum_j r_ij" | **FAIL**：節號錯；**輸出單位也與 registry 不符**，見下文 |
| BC_constraint_dyadic | Eq.(8) 在 §3.3（PDF p.5）：c_ij = (\|Υ(i)∩Υ(j)\|/\|Υ\*(i)\|)²，pendant 排除在外。native docstring 寫的 "Eq. 7" 只是標籤錯誤 | 正確 | PASS |

**BC_redundancy_binary 的單位（依要求 FAIL）。**

- 88-method registry 這一列的 `formula_source_ids_direct_only` 是 `BC18_redundancy_unweighted`，`formula_locators` 是 "section 3.1, Equation (6), Figures 3–4"。
- FORMULA_SOURCE_AUDIT_39 和 literature/FORMULA_REGISTRY.json 把這個公式記為 **`r_ij = |Gamma(j) ∩ Gamma(i)| / |Gamma(i)|`**，是雙元量。registry 沒有任何欄位把 BC_redundancy_binary 定義成 ego 層級的 Σ_j r_ij。
- plugin 輸出的是 `redundancy_sum = Σ_j r_ij`，每個 ego 一列，所以與 registry 的定義不同。

我也考慮了反方論點：2016 年的 native 收據只保存了節點層級的 `redundancy_sum`，RUN_INVENTORY 仍把它記為 PASS_FULL。但同一份 inventory 對 BC_constraint_dyadic 的處理是：因為「只保存了節點總和」，所以只給 PASS_PARTIAL，而 Σc_ij 另外登記為 RESEARCHER_DECISION 的 `BC_constraint_sum_derived`。可見 baseline 自身的標準並不一致，不能拿來替這一列的單位背書。

另外，Σ_j r_ij 恰好等於 `same_class_contacts − ES`，而 BC_effective_size_binary 的 plugin 已經同時輸出這兩欄。照現狀執行，這個方法不會提供任何新的量測。

結論：單位是研究者的決定，不是 decision-free。

### 2. 精確性：**PASS**

**Port 與 native 一致。**

- `port_P`、`port_PQ`、`port_Q`、`port_js` 我逐句比對過 `metrics_v2.score`（sha `a427f96c…`）。
- 運算式、運算元型別（set）、迭代順序（`for j in alters`、`combinations(sorted(alters),2)`）、累加順序都相同。唯一差別是省略了 C/local 累加器，它們不會影響 js4..js7。
- 二模態的 plugin 直接**呼叫** `native_two_mode.optimized` 和 `bc18_constraint_dyadic.dyadic_constraint`。
- 所有 native 檔都在使用前驗證 sha，用 `dont_write_bytecode` 以唯讀方式載入。

**我自己重新推導的結果。**

- **BCON26 Table 1，k=0..7。** P、Q、PQ 全部吻合：28/21/15/10/6/3/1/0；1.000/.500/.333/.250/.200/.167/.143/undefined；28/10.5/5/2.5/1.2/.5/.143/0。Burt constraint = JS7 的 terms_sum，也與 Table 1 吻合：.125/.455/.452/.441/.436/.436/.438/.439。七項以 Fraction 精確加總後等於 Burt constraint，恆等式成立。
- **一模態。** 1,349 個圖（含 n ≤ 5 的全部有標記圖），7,235 個 ego。P、Q、PQ、JS 的失敗數都是 0。最大誤差：Q 2.2e-16，PQ 2.2e-16，JS 5.6e-17。孤立點的慣例 0 失敗。
- **二模態。** 285 個 incidence（含 BC18 Fig.3 和 Fig.2/4），903 個 ego，2,510 個 dyad。ES、Σr、same_class_contacts、dyad 值、dyad 支撐集的失敗數都是 0。
  - Fig.3：ES(i) = 7/3 = 3 − 2/3。
  - Fig.2/4：r_ki = r_kj = 1/3，r_km = 0，所以 ES(k) = 7/3、ES(m) = 3。這也證實 native 採用的「ego 邊界內的 Γ(j)」讀法與原文 Fig.4 的數值一致；若不限制 ego 邊界，r_ki 會是 2/3。

**未定義與空集合的慣例。** 每一項都出自原文，或與 native 完全相同，沒有自行發明：

- **Q 在 P=0：** Table 1 k=7 原文印 "undefined"。
- **JS7 孤立點：** T1 = 1/\|N\| 無定義，native 回傳 None。
- **P 與 PQ 在 P=0：** 0，Table 1 k=7 原文印 P=0、PQ=0。
- **BC 的 ES 在無同類聯繫時：** 0，原文 p.5 明說。
- **dyadic：** 沒有 eligible 的聯繫就沒有 dyad，Eq.(8) 只對聯繫 j 定義。

**Oracle 的獨立性。**

- 一模態用 scipy 稀疏代數（A[N]A[N]ᵀ、nnz、X 矩陣），JS 另外以 `_layer_sidecar_p3.SparseBurt` 核對總和。這條路徑與 set-port 獨立。另外在種子子集上與 `metrics_v2.score` 做**完全相等**的 parity 檢查。
- 二模態用 B[Γ,U]·B[Γ,U]ᵀ，再加 native 的 `reference()`。`reference()` 是另一個函式，以顯式集合枚舉計算。
- dyadic 用 G = BBᵀ 與 B·[colsum ≥ 2]，**每一個 dyad 都核對**，並要求支撐集完全相等。

**容差 1e-10（Q/PQ）。**

- 原生程式是由左至右朴素累加，最壞情況的相對誤差約 (P−1)·2⁻⁵³。
- CPC_subclass 的 P 最大約 2e5，最壞情況約 2e-11 < 1e-10，**合理**。
- CPC_group 上 P 最大約 4e7，最壞界約 4e-9，可能造成偽 FAIL。偽 FAIL 是 fail-closed 方向，不是偽 PASS。而且 CPC_group 的 Q/PQ 估計約 1.3e5 s，本來就會被資源閘門擋下，所以目前無實際影響。若日後放寬上限，應重新評估。
- 這個容差不會掩蓋公式錯誤，因為 port 與 native 在程式碼層級相同，並且有完全相等的 parity 檢查。

### 3. 定義域與 lane：**PASS**

- 用 harness 的 `shb_plugin.load_plugin` 實測宣告層：
  - P、Q、PQ、JS7 是 `['CPC_subclass_projection','CPC_group_projection']`，`one_mode_undirected`，`node`。
  - BC_effective_size_binary 與 BC_redundancy_binary 是 `['assignee_patent_incidence']`，`two_mode`，`node`。
  - BC_constraint_dyadic 是 `['assignee_patent_incidence']`，`two_mode`，`pair`。

  這與 addendum 各列一一對應，CPC_patent_incidence 沒有被宣告。
- **registry 適用性**，以 RUN_INVENTORY 為依據（registry 的 run_status_counts 來自它）：
  - P、Q、PQ 在 CPC_subclass 和 CPC_group（2016）都是 PASS_FULL。
  - JS7 在 CPC_subclass 是 PASS_FULL；在 CPC_group 是 NOT_STARTED（可適用，不是 NOT_APPLICABLE）。
  - 3 個 BC 方法在 assignee_patent_incidence 是 PASS_FULL 或 PASS_PARTIAL；在所有投影層都是 NOT_APPLICABLE。
- **assignee_patent_incidence 的 NODES 是 assignee 實體**（2017 年 receipt：node_count 46,260，INCIDENCE 是 entity × patent），也就是 BC18 的 actor（primary class）。
- **queue 路由。** queue CSV 中，這 11 個 (method, layer) 組合的列全部是：
  - `status_after_p1 = BLOCKED`
  - `current_blocking_gates = NETWORK;RESOURCE;EXECUTOR`
  - `method_validation_gate = PASS`
  - 沒有 `p1_accepted_result_path`

  依 `shb_bindings.lane_of`，這些列由 **SIDECAR_NETWORK_P3** 接收。這條 lane 的 network_layers 是 None，它已經列在 `addendum_lanes` 裡。ASSIGNEE_P0_GRAPH 只接 assignee_projection。所以**不需要改 lane 或其他 config**；提案的 3 個鍵已經足夠，不構成未授權的擴張。
- 三個層在 `networks\` 下都有 NETWORK_PASS 視窗。
- 列數：
  - P、Q、PQ：CPC_subclass 24 列 + CPC_group 24 列。
  - JS7：CPC_subclass 24 列 + CPC_group 25 列。
  - BC_effective_size_binary 與 BC_redundancy_binary：各 24 列。
  - BC_constraint_dyadic：25 列。
  - 合計 266 列；去掉 BC_redundancy_binary 後是 242 列。
- **規則遵守。**
  - BC 方法沒有自動延伸到 CPC_patent_incidence。
  - 一模態方法沒有放到 incidence 層。
  - 全部是二元方法，沒有任何「fractional 沿用 assignee team-size 權重」。

### 4. Addendum 完整性：**PASS（加註）**

- 重算的 sha 是 `42a944a1e25b0bf84a86f87a7aa4227b0ed09d80936ebc34f8167760c1269000`，與宣稱值一致。
- 表頭與 P3_V2 的 4 列和原檔**逐位元組相同**（LF 換行）。
- 閘門乾跑：11 個新組合加上 4 個舊組合都是 PASS；超出範圍的層都被拒；live config 不授權新方法。這證明每列的 plugin、evidence、test、native、base_registry 的 sha 與現有檔案相符。
- 測試 47/47 通過。
- 4 個 helper（`_p4_c1b_common.py` `c42bf3a7…`、`_p4_c1b_estimate.py` `5ddfa728…`、`_burt_eb20_common.py` `796b9270…`、`_layer_sidecar_p3.py` `886dda66…`）的 sha 與 7 份 evidence 的記錄相符。
- 加註：
  - (MEDIUM) addendum 的閘門**沒有釘住 helper**。真正的計算 port 在 `_p4_c1b_common.py` 裡，它只在 cell manifest 層級被綁定，而且是在 prepare 時才綁。pin 之前和之後都應確認 helper 的 sha 仍等於 evidence 的記錄值；從現在到 pin 之前不得修改 helper。
  - (LOW) P4 的列沿用了 `PASS_METHOD_SPECIFIC_P3_ADDENDUM` 狀態，gate_source 標籤也是 `P3_REGISTRY_ADDENDUM`。這只是命名問題。
  - (OPERATIONAL) `verify_method_gate` 在 exec 和 accept 時會用 addendum 的 path 和 sha 重新推導閘門。換 pin 之後，任何還沒結束、由 P3 addendum 授權的 cell 都會被拒。唯讀查詢的結果是：P3 這 4 個方法的 jobs 全部是 DONE（accept 100、run 96、pilot 8），所以目前可以安全換 pin。換 pin 時這個數字仍須是 0。

### 5. 資源估算：**PASS**

year_2017 的 8 個全量量測都落在估算以內（估算 → 實測）：

| method / 層 | wall 秒數 | 峰值 RSS |
|---|---|---|
| P, subclass | 53 → 4.3 | 0.52 GiB → 0.13 GB |
| Q, subclass | 176 → 74 | 0.52 GiB → 0.14 GB |
| PQ, subclass | 174 → 66 | 0.52 GiB → 0.14 GB |
| JS7, subclass | 540 → 301（有競爭；CPU 192） | 0.52 GiB → 0.14 GB |
| BC ES, assignee incidence | 61 → 6.2 | 0.78 GiB → 0.30 GB |
| BC red, assignee incidence | 61 → 5.8 | 0.78 GiB → 0.31 GB |
| BC dyadic, assignee incidence | 12 → 3.1 | 0.75 GiB → 0.29 GB |
| P, CPC_group | 700 → 359 | 4.24 GiB → 2.81 GB；超過 4 GiB，需走 12 GiB tier pilot |

- 沒有為了擠進上限而低估的跡象。JS7 的係數 1.2e-7 s/F_js 正是在競爭下量到的 wall 速率，再乘上 SAFETY 1.5。
- 估算帶來的實際後果，都是保守方向：
  - Q、PQ、JS7 在 CPC_group 上的估計約 1.3e5 s 以上，JS7 依其係數約為 3.5e5 s，都會被 1800 s 上限擋成 BLOCKED_RESOURCE。
  - JS7 在 CPC_subclass 的 pooled 和 6 個 rolling5 視窗估計 1,858–2,901 s，也會被擋。
  - P 在 CPC_group 要靠 12 GiB tier。
- pooled 和 rolling 視窗都沒有實測，是外推結果。pooled 的 BC_constraint_dyadic 估計 3.55 GiB，約為上限的 83%。若外推失準，harness 會殺掉程序（fail-safe）。

### 6. 是否 decision-free：**FAIL（只有 BC_redundancy_binary）**

- P、Q、PQ、JS_seven_binary_O1、BC_effective_size_binary、BC_constraint_dyadic 都沒有未經授權的參數或慣例：
  - 二元規則是 shared ≥ 1。
  - O_j = 1。
  - c_ij 取全網共同鄰居。
  - 排除 pendant。
  - 焦點是 assignee 一側。

  以上全部出自原文或 registry。
- BC_redundancy_binary 的「ego 總和、或雙元 r_ij」屬於研究者的決定，見第 1 項。

## 3. Pin 之前必須做的修改

1. **從 candidate 移除 `BC_redundancy_binary` 那一列，也從提案的 `addendum_method_allowlist` 移除。** 之後要恢復，只能走以下兩條路之一：
   - (a) 把 plugin 重建為雙元的 r_ij（`UNIT_LEVEL="pair"`，Eq.(6)，使用 ego 邊界內的 Γ(j)），配上專屬的 oracle，再做獨立稽核。
   - (b) 由研究者書面決定 BC_redundancy_binary 等於 Σ_j r_ij，並在 registry 或決定檔中明記。即使如此，也要說明它與 ES 在資訊上完全重複。
2. **P 列的 formula_source** 改成 "Everett & Borgatti (2026) 'Beyond Constraint' (BCON26), Sec. 5 …"。
3. **BC_effective_size_binary 列**改成 "Sec. 3.1 Eq. (6) (PDF p. 4) and Sec. 3.2 Eq. (7) (PDF p. 5)"。
4. （LOW）PQ 列的 "(p. 14)" 改成 "(manuscript p. 14 / PDF p. 17)"。
5. builder 是 write-once，所以要輸出一個**新檔名**的 candidate，例如 `REGISTRY_ADDENDUM_P4_V4_CANDIDATE.csv`，並更新 CONFIG_CHANGE_PROPOSAL 的 sha 和 allowlist。接著重跑 `simulate_gate_candidate.py` 與 6 個測試檔。
6. **複核範圍：** 只需 diff 核對三件事：
   - 前 4 列與 P3_V2 逐位元組相同。
   - 6 個新列與本稽核看過的列相比，只有 `formula_source`（和 `created_utc`）有差異。
   - plugin、evidence、test、native、helper 的 sha 都沒變。

   數學部分不必重審。
7. **Pin 的條件：**
   - pin 的時候，P3 addendum 方法沒有任何未結束的 job。
   - helper 的 sha 仍等於 evidence 的記錄值。

## 4. 機器可讀判定

```json
{
  "schema": "shb-addendum-independent-audit/1",
  "audit_id": "ADDENDUM_INDEPENDENT_AUDIT_P4_V3",
  "audited_file": "methods_decisions/REGISTRY_ADDENDUM_P4_V3_CANDIDATE.csv",
  "audited_sha256": "42a944a1e25b0bf84a86f87a7aa4227b0ed09d80936ebc34f8167760c1269000",
  "base_registry_sha256": "0581ec541f97a0fe84f52fcbd018fa68b4bedbcd102b44164856bea524c5eb83",
  "overall_verdict": "DO_NOT_PIN_AS_IS",
  "checklist": {
    "1_source_anchors": "FAIL_PARTIAL",
    "2_exactness": "PASS",
    "3_domain_and_lane": "PASS",
    "4_addendum_integrity": "PASS_WITH_NOTES",
    "5_resource_estimates": "PASS",
    "6_decision_free": "FAIL_BC_redundancy_binary_only"
  },
  "methods": {
    "P": {"verdict": "ADOPT_WITH_CONDITION", "condition": "formula_source author: Everett & Borgatti (2026), not 'Burt, Cornwell et al.'", "layers": ["CPC_subclass_projection", "CPC_group_projection"]},
    "Q": {"verdict": "ADOPT", "layers": ["CPC_subclass_projection", "CPC_group_projection"], "note": "CPC_group cells resource-blocked by estimate; 1e-10 rel tol worst-case bound not valid for CPC_group P~4e7 (fail-closed)"},
    "PQ": {"verdict": "ADOPT", "layers": ["CPC_subclass_projection", "CPC_group_projection"], "note": "LOW: write 'manuscript p. 14 / PDF p. 17'"},
    "JS_seven_binary_O1": {"verdict": "ADOPT", "layers": ["CPC_subclass_projection", "CPC_group_projection"]},
    "BC_effective_size_binary": {"verdict": "ADOPT_WITH_CONDITION", "condition": "formula_source locator: Sec. 3.1 Eq. (6) / Sec. 3.2 Eq. (7), not Sec. 3.3", "layers": ["assignee_patent_incidence"]},
    "BC_redundancy_binary": {"verdict": "REJECT", "reason": "registry formula BC18_redundancy_unweighted defines dyadic r_ij (Eq. 6); plugin outputs ego sum sum_j r_ij (= same_class_contacts - ES); unit choice is a researcher decision; also wrong section locator", "layers": ["assignee_patent_incidence"]},
    "BC_constraint_dyadic": {"verdict": "ADOPT", "layers": ["assignee_patent_incidence"]}
  },
  "required_changes": [
    "remove BC_redundancy_binary row and allowlist entry",
    "fix P formula_source author",
    "fix BC_effective_size_binary section locator",
    "rebuild as new candidate file; update proposal sha/allowlist; rerun gate simulation + 6 test files",
    "pin only with zero non-terminal P3-addendum jobs and helper shas equal to evidence-recorded values"
  ],
  "lane_or_config_change_beyond_proposal_needed": false,
  "evidence": {
    "gate_simulation": "ALL_EXPECTED true",
    "tests": "47 passed (7 files)",
    "auditor_oracle": {"one_mode_graphs": 1349, "one_mode_egos": 7235, "two_mode_incidences": 285, "two_mode_egos": 903, "dyads": 2510, "failures": 0, "bcon26_table1_k0_7": "reproduced"},
    "live_queue_p3_addendum_jobs_non_terminal": 0
  }
}
```
