# 結構洞測量基準（SHB）P4 階段報告 — V3.4 與 V3.4.1 增補

日期：2026-12-13。本文件是 `P4_STAGE_REPORT_V3_3_ZH.md` 的增補，不取代它。V3.3 的報告與收據都原樣保留。
整體判定仍是 `BENCHMARK_PARTIAL_WITH_BLOCKERS`，尚未達到 BENCHMARK_COMPLETE。
本報告的依據是跑後稽核的判定檔 `postrun_v3_4\P4_POSTRUN_VERDICT_V3_4_1.json`。這份稽核由獨立代理執行，該代理沒有參與建置，九項檢查全部 PASS，沒有 CRITICAL 或 HIGH 問題。

## 1. 版本與發布治理

| 版本 | 上線時間（UTC） | 獨立稽核 | 完整測試 | 內容 |
|---|---|---|---|---|
| V3.4 R2 | 2026-12-12 15:08 | `AUDIT_V3_4.json` RELEASE_OK（R1 曾為 RELEASE_BLOCKED，修正後重審） | 783 passed | B2 citation、B3 fractional、B4 Opsahl × assignee、B5 membership 與 tie_concentration、F12 streaming、compact loader |
| V3.4.1 hotfix | 2026-12-12 22:48 | `AUDIT_V3_4_1.json` RELEASE_OK | 792 passed | prepare context cache 的 binding 修正，以及 R2-L-1、R2-L-2、切換器語系問題 |

**V3.4.1 事件經過：**
- **根本原因：** `prepare_cells.ContextCache` 的 cache key 只包含 (lane, input_key, window)，沒有包含各方法自己的 input binding。結果是 citation S_OR 上的 11 個方法都沿用了 HIS 的 binding，共 223 份 manifest。
- **影響：** 執行時 gate 偵測到 binding 不一致，以 `WINDOW_BINDING_CHANGED_SINCE_PREPARE` fail closed。24 個 pilot 被擋下，沒有產生任何錯誤數值，也沒有任何 accepted 結果使用到錯誤的 binding。
- **修正：** cache key 改為包含方法專屬的 binding hash，並加上防護：如果快取內容帶有其他方法的 binding，prepare 直接拒絕。另外新增 8 個回歸測試，在舊程式上全部失敗，在修正後全部通過。
- **切換：** 依第 13 輪 Release Gates 執行。先 graceful stop（210 秒，沒有終止任何程序），再停用排程、檢查已無執行中工作、保存狀態，接著安裝 3 個檔案（另有 111 個檔案 hash pin 不變），再跑完整測試，最後才重啟。
- **處置：** 36 個舊的 v001 job 永久維持 BLOCKED，從未再被執行；223 份 manifest 重新準備為 v002，各自使用自己的 binding。

**切換過程的事件：** V3.4 第一次切換因為 schtasks 輸出被在地化而 fail closed，沒有安裝任何檔案；改從 PowerShell 執行後通過。V3.4.1 已把這項檢查改為與語系無關。

## 2. Accepted 增量流水帳（P0 → V3.4.1，0 筆無法歸屬）

| 階段 | 新增 | 累計（不含 reuse） |
|---|---|---|
| P0 | 25 | 25 |
| P1 | 25 | 50 |
| P2 | 408 | 458 |
| P3 | 614 | 1,072 |
| V3.1 | 160 | 1,232 |
| V3.2 | 531 | 1,763 |
| V3.3 | 327 | 2,090 |
| **V3.4** | **322** | 2,412 |
| **V3.4.1** | **220** | **2,632** |

另有 reuse 275 筆，總計 2,907 筆，與最終 queue snapshot（2026-12-13T07:12:44Z，hash 與收據相符）一致。
計數規則：以實際接受該 cell 的 Supervisor 版本歸屬。有 10 個 accept job 是在 V3.4 期間建立、在 V3.4.1 才完成接受，所以計入 V3.4.1。

**不可變性：** V3.4 之前已 accepted 的 2,365 筆（2,090 accepted 加 275 reuse）全部仍在，重新雜湊 6,170 個輸出檔，0 筆不符。
V3.4 之後建立的 1,197 個 job 中，沒有任何一個落在已 accepted 的 cell 上。C1 規則也仍然成立：新建的 31 個 `_pilot` 目錄，都屬於各自窗口尚未 accepted 時的 pilot。

## 3. V3.4 發布報告（依 R12-RES，三項分開揭露）

### 3a. 新解鎖的執行能力
- **新網絡：** 兩個 citation input layer，各 25 個窗口：R1 有向，以及 R1 二元 OR 對稱化（沒有用 A+Aᵀ 數值加總）。
- **新權重變體：** CPC fractional（權重 1/(s−1)），CPC_subclass 24 窗、CPC_group 10 窗。這是權重變體，不計為新方法。
- **新 membership：** B5 的 M1 membership 矩陣，分析者定義。
- **新程式：** 5 個新 plugin、修改 14 個 plugin，新增 F12 streaming（不改變精確數學）、compact loader、input-layer binding，以及 45 列新的 addendum。
- **V3.4.1：** prepare cache key 改為包含方法專屬的 binding。

### 3b. 實際新增的 accepted cells（542 筆）

| 層 | V3.4 | V3.4.1 | 主要方法 |
|---|---|---|---|
| citation_directed | 34 | 201 | 見下表 |
| CPC_subclass_projection | 122 | 0 | N-15 topology-only（ISH、RSH、ego_betweenness）、constraint_fractional 等 |
| CPC_group_projection | 46 | 19 | F12 streaming、constraint_fractional、tie_concentration |
| assignee_projection | 96 | 0 | alter_composition、alter_heterogeneity、row_stochastic_membership、tie_concentration（各 24） |
| assignee_patent_incidence | 24 | 0 | Opsahl_native_closure |

**Citation 層的 235 筆，依窗口類型**（pooled 窗口全部沒有結果）：

| 方法 | 年度 | rolling3 | rolling5 | 合計 |
|---|---|---|---|---|
| HIS | 10 | 0 | 0 | 10 |
| constraint_directed_symmetrized | 10 | 8 | 6 | 24 |
| efficiency／redundancy | 各 10 | 各 8 | 各 6 | 各 24 |
| RSH_binary_sociocentric | 10 | 8 | 1 | 19 |
| P／PQ／Q／ego_betweenness | 各 10 | 各 8 | 0 | 各 18 |
| ISH_degree_weighted | 10 | 7 | 0 | 17 |
| JS_seven_binary_O1 | 10 | 5 | 0 | 15 |
| covariance／shortest_bypass_rho／walk_discounted_quality | 各 10 | 0 | 0 | 各 10 |

**獨立重算：** 75 個 cell、159 項檢查，0 筆失敗，沒有使用任何 plugin 程式碼。
- 封閉式方法的最大相對誤差為 3.2e-13；迭代法（HIS、PageRank）為 2.2e-7，絕對誤差 ≤ 6e-13。
- F12 在 CPC_group 的兩個窗口上，919 萬組配對全部逐一重算。
- Fractional 權重守恆，誤差在 1e-12 以內。
- null／undefined 政策共 35 項檢查，0 筆失敗。

### 3c. 尚未解除的阻擋

**V3.4 之後的 job 層級阻擋，共 82 個：**
- **RESOURCE_EXCEEDED，19 個**（上限都沒有提高）：
  - 15 個超過 1,800 秒時限，實際 1,804–1,816 秒：citation rolling5 上的 ego_betweenness 6 個、RSH 5 個，ISH 3 個，以及 CPC_subclass pooled 的 ego_betweenness 1 個。
  - 4 個超過記憶體上限：citation rolling3 上的 covariance，實測峰值 4.30–4.45 GB，上限 4.29 GB。
- **ORACLE_FAIL，4 個：** ISH 在 citation rolling5 的 2016–2020 到 2019–2023 四個窗口。數值誤差只有 2.2e-16（容許值 1e-12），失敗原因是 degree 前 25 名的 ego 都超過 oracle 的 degree 上限 1,000，沒有獨立驗證。這是 oracle 覆蓋不足，不是計算錯誤；要解除，需要一個經稽核、能涵蓋高 degree ego 的 oracle 擴充。
- **DEPENDENCY_BLOCKED，23 個：** 這些是 accept job，因為對應的 run job 失敗而無法執行。
- **舊 binding job，36 個：** V3.4.1 事件留下的 v001 job。

**Queue 中仍 BLOCKED 的 8,927 列，依原因分類：**

| 原因 | 列數 |
|---|---|
| Inventor 網絡未放行（B1） | 2,350 |
| 方法層級（其中 addendum 沒有該層 746 列、citation 方法 gate 275 列） | 2,107 |
| Domain | 1,575 |
| Citation 未受理（其中窗口邊界 238 列） | 849 |
| 資源（其中 PREPARE_RSS_UNMEASURED 510 列） | 722 |
| 來源延後 | 598 |
| 已由 extension 列涵蓋 | 271 |
| B5 尚未建置 | 224 |
| 執行期 | 28 |
| 其他 | 203 |

## 4. Queue 狀態與 Coverage

**狀態（Raw 與 Effective 分開揭露）：**
- **Raw：** accepted 2,632、reuse 275、N/A 1,975、BLOCKED 8,927。
- **Effective**（pinned M2 view，hash 已驗證）：在 Raw 之上，另外標出經 extension accepted 的 271 列、domain N/A 850 列、equivalence 25 列；扣除後剩下 BLOCKED 7,781 列。sidecar 與 accepted 之間 0 筆衝突。

**Coverage（三種分母分開揭露，括號內為 V3.3）：**

| 分母 | V3.4.1 | V3.3 |
|---|---|---|
| 所有研究 cell | 2,907 / 13,447 = **21.62%** | 17.59% |
| 適用 cell | 2,907 / 10,597 = **27.43%** | 22.32% |
| 主要年度窗（適用） | 1,327 / 4,187 = **31.69%** | 24.58% |
| 補充：年度窗（含 N/A） | 1,327 / 5,327 = 24.91% | — |

各分母的集合與 V3.3 相同：Raw 13,809 列，扣除 362 列已併入的列為 13,447；5 個 placeholder 列在「other」類；25 列 equivalence 不計入適用分母。

## 5. 方法分類（M1）

這一輪有 6 個方法第一次取得結果：Opsahl_native_closure、alter_composition、alter_heterogeneity、row_stochastic_membership、constraint_directed_symmetrized、tie_concentration_effect。
registry 都把它們登錄為 STRUCTURAL_HOLE_MEASURE_OR_EXTENSION。

- 有結果的方法數由 31／8／5（44 個）增加為 **37／8／5（50 個）**。
- SHCE 的 6 組參數、fractional 權重變體、M2 membership、count／fractional 權重，都不計入方法數。
- **待研究者確認的兩項歸類**（不是規則衝突）：
  1. row_stochastic_membership 的輸出性質比較接近 membership 描述量，但 M1 依 registry 角色把它歸為結構洞方法。
  2. constraint_directed_symmetrized 和其他 constraint 方法屬於同一個 Burt constraint 構念，這裡比照 constraint_count、constraint_fractional 的做法，單獨計為一個方法。

## 6. 限制
- **HIS 在年度 citation 窗口極度稀疏：** 10 個窗口中有 5 個依定義全部為 0，因為沒有任何 component 包含兩個以上的社群；其餘 5 個窗口只有 206–305 個非零節點。解讀時必須註明這點。
- **Citation 網絡是依 grant-date cohort 回溯建構的**（第 12 輪 B2 第 5 點），不代表申請當時能觀察到的網絡。
- **低嚴重度紀錄：** 部分已上線 plugin 的 docstring 仍寫著 CANDIDATE_NOT_AUDITED；36 個舊 v001 job 沒有改標為 SUPERSEDED。這兩點留到下一版處理。

## 7. 下一階段（需要研究者另行授權）
1. **ISH oracle 擴充：** 涵蓋 degree 超過 1,000 的 ego，可解除 4 個 ORACLE_FAIL。
2. **資源阻擋：** 資源上限維持不變，並評估精確的分塊實作，對象是 citation rolling5 上超時的 ego_betweenness、RSH、ISH，以及超過記憶體的 covariance。
3. **PREPARE_RSS_UNMEASURED（510 列）的量測：** 實測後才能重新開放。
4. **B1 inventor：** 研究者需執行 E1（ODP metadata 查詢）與 E2（寄信給 USPTO），完成後再處理 preregistration amendment 的裁定。
5. **B4 CPC focal side、B5 的 Eq.5／Eq.6 等尚未授權的項目：** 維持 BLOCKED。
6. **R2-L-3 證據標籤修正：** 留到下一次本來就會讓所有 manifest 重新版本化的改版時一起處理。
