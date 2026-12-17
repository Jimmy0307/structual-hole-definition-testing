# Structural Hole Benchmark V4：量測差異分析報告

執行日期：2026-12-14。研究基準維持 `BENCHMARK_PARTIAL_WITH_BLOCKERS`；V4 為唯讀分析 sidecar，不增加或修改原 Benchmark Accepted cells。

## 輸入與範圍

V3.4.1 Queue snapshot SHA-256 `fc59fa72082433f51a431561b6154e98c13a9ad9b3704a2f32bce61529898e74` 通過；逐筆驗證 2,632 個 Accepted Production receipts 與主要結果檔，275 個歷史 Reuse ID 與 re-audit ledger 完全對上。歷史 Reuse 不併入新 vintage 主分析。
目前 Accepted 結果含 54 個 method IDs；其中 27 個有已綁定輸出欄位、方向且為 node grain，可進入方向性排名比較。其餘方法保留在 `V4_METHOD_BINDING_AUDIT.csv`，不推測方向。

比較只在同一 cohort、網絡層級、窗口、共同 node IDs，以及完全相同 network fingerprint 的同圖同權重結果之間進行。若為投影網絡的已聲明 binary/count/fractional 正共現變體，則另標 `SAME_EDGE_SUPPORT_CROSS_WEIGHT`；不同表徵不混成同一估計量。分數方向沿用凍結的 R12 對照，並列以平均名次處理；undefined/null 不轉成 0。

## RQ1：方法排名一致性

V4 產生 7,507 組比較，其中年度窗口 3,558 組、Rolling/Pooled 敏感度窗口 3,949 組。Spearman、Kendall tau-b、inclusive-tie top-decile Jaccard、排名位移與反轉率均可在 `V4_MEASUREMENT_AGREEMENT.csv` 逐列追查。
依預先凍結門檻（rho≥0.95、tau-b≥0.90、top-decile Jaccard≥0.80）有 1,089 組標記為經驗上的高排名一致；其中 234 組另有來源明確記錄的定義關係。高度相關不代表公式或構念等價。未做顯著性檢定；多重方法配對僅作描述。
這些係數與反轉率是已接受輸出中共同定義節點的描述性全量統計，沒有抽樣標準誤；跨專利母體的推論仍受 Accepted/Blocked 選擇限制。

## RQ2：排名反轉

全體反轉次數以 Kendall tau-b 的 tie-adjusted O(n log n) 演算法計算，並以獨立 Fenwick 小圖 oracle 驗證。Casebook 有 140,084 列；節點數不超過 5,000 時為全體精確反轉暴露，較大網絡採固定 SHA-256 種子與 Degree 五分位及缺失層分層樣本，僅代表樣本內的節點案例。

2017 CPC Subclass 的 Constraint–RSH 目標檢查：Pilot receipt 為 `PASS`；命名節點對照狀態為 `VERIFIED`。只有 B27J/G02C 都在共同定義節點集合時才報告個別名次與相對次序；若與交接報告歷史名次不同，V4 保留重算值，不強制重現舊數字。Casebook target rows：2。

## RQ3：Degree 與網絡依賴

Degree 依賴表有 1,316 列；網絡依賴表有 7,507 列，包含方法自身輸出的 degree、global graph density、isolate share 與同圖不同權重比較。Global density 只由已驗證的 node/edge counts 計算，不稱作 local density。
網絡變體清冊有 338 列。Same Graph/Same Weight 與投影層內符合契約的 Cross Weight 分開標記；不同網絡層、節點母體或表徵保持分層，不直接合併分數。Local density、global clustering 與 community modularity 標記為 `NEEDS_RESEARCH_REVIEW`：凍結輸入沒有可直接核對的統計量公式與 community partition 契約，因此不推測其數值。此處只呈現描述性關聯，不作因果解讀。

## RQ4：時間穩健性與選擇偏差

年度結果為主要分析；Rolling3、Rolling5、Pooled 僅為敏感度。時間穩健性摘要 1,141 列；方法家族摘要 76 列。重疊窗口不可視為獨立觀測。Blocked selection limits 與 blocker 分布見 `V4_BLOCKED_SELECTION_BIAS.md`。
接受結果是具異質 gate 的選擇樣本；沒有已驗證的 inclusion-probability 模型，因此不做未經支持的 selection correction，也不推論到 7,781 個有效 Blocked cells。

## 結果計算與實質解讀

報表中的相關係數、tau-b、反轉數、名次及分層納入率是從已驗收結果實際計算的描述性數值。它們尚未構成經研究者裁定的構念效度或因果研究結論。方法構念解讀、clustering/community 及未映射方向的方法維持 `NEEDS_RESEARCH_REVIEW` 或 `INCONCLUSIVE`。

## 解讀偏誤檢查

`V4_FALLACY_SCAN.json` 記錄 11 類解讀風險與殘餘限制：Simpson、ecological、Berkson/collider、base-rate、regression-to-mean、survivorship/selection、look-elsewhere、多重比較、garden-of-forking-paths、correlation/causation、reverse causality，以及重疊窗口依賴。這是解讀限制清單，不是消除偏誤的證明。

## 品質與執行狀態

Preflight：`PASS`；分析單位 108，完成 108，雜湊一致後續用 108，Blocked 0。自動稽核：`PARTIAL`。
單位失敗和資源限制見 `V4_UNIT_FAILURES.csv`；逐單位 checkpoint 和輸入 SHA 於 `results/units/`。

## 研究判決

- **VERIFIED**：Queue、Accepted/Reuse ledger reconciliation、已納入結果 receipt/result SHA、rank/tie 計算與輸出一致性；只有明確映射的 node-level 分數進入比較。
- **EXPLORATORY**：方法間經驗相關、反轉頻率、Degree/網絡與時間窗差異；只描述已接受且可比的樣本。
- **INCONCLUSIVE**：未具 direction mapping 的新方法、SHCE 參數變體的方向/構念比較，以及 clustering/community 對 disagreement 的完整分析。
- **BLOCKED**：V3.4.1 的有效 Blocked cells 仍為 7,781；V4 不清除任何 blocker。

V4 自動分析完成不改變原 Benchmark 狀態：仍為 `BENCHMARK_PARTIAL_WITH_BLOCKERS`，不是 `BENCHMARK_COMPLETE`。
