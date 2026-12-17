# SHB V4 結果解讀補充

日期：2026-12-14  
狀態：`BENCHMARK_PARTIAL_WITH_BLOCKERS`；V4 自動稽核 `PARTIAL`

本補充附加於 `V4_FINAL_RESEARCH_REPORT_ZH.md`，不替換該報告或原始 output manifest。所有數值均由已 Accepted 的原生結果及其雜湊綁定輸出計算；沒有重跑結構洞原生演算法。

## 一致性與反轉

V4 有 7,313 組符合共同 cohort、網絡層、時間窗、共同節點及權重比較規則的 method-window 比較。比較層級的 Spearman 中位數為 0.4613、Kendall tau-b 中位數為 0.3836、中位節點反轉率為 23.25%；7,313 組中有 7,002 組至少出現一對節點排序反轉。這些比較彼此重用方法、節點與時間窗，不是 7,313 個獨立樣本。

年度是主要分析：3,479 組的 Spearman 中位數 0.5189、tau-b 中位數 0.4095、反轉率中位數 23.05%。Rolling3 為 2,274 組（0.4428、0.3589、22.55%）；Rolling5 為 1,406 組（0.4062、0.3227、29.42%）；Pooled 為 154 組（0.3929、0.3113、18.07%）。Rolling3、Rolling5 與年度／彼此重疊；Pooled 與 rolling 都是敏感度描述，不能當成獨立重複驗證。

凍結門檻將 1,078 組標記為經驗上的高排名一致；其中 228 組另有來源明確記錄的定義關係。經驗相關不等於公式或構念等價。年度內，同家族比較的 Spearman 中位數為 0.4812，跨家族為 0.3770；這是描述性家族摘要，沒有顯著性檢定。

## 2017 CPC subclass 的 B27J／G02C

凍結 R12 主分析採 `RSH` raw 欄。664 個共同定義節點中，B27J 的 constraint／raw-RSH 最佳名次是 641／627，G02C 是 267／297；這個 raw-RSH 主比較沒有重現兩節點相對次序反轉。全體 Spearman 為 0.993886、tau-b 為 0.935720。

歷史交接案例採同一 Accepted Parquet 已保存的 `RSH_normalized` 欄。獨立 named-case 收據精確重現：B27J constraint／normalized-RSH 名次 641／117，G02C 為 267／473；Spearman 0.830496、tau-b 0.663595，兩節點次序反轉。該欄不是凍結 R12 的代表欄，故只列為歷史定義敏感度，不取代 raw-RSH 主分析。此例顯示選用哪個已保存的 RSH 輸出變體會改變排名；本分析不裁定哪個構念適合研究問題。

## 網絡層、權重與 Degree

7,313 組比較中，6,740 組為同圖同權重，573 組為投影網絡上已聲明的同邊支持跨權重比較。各層比較中位數如下：

| 網絡層／權重範圍 | 比較數 | Spearman 中位數 | tau-b 中位數 | 反轉率中位數 |
|---|---:|---:|---:|---:|
| CPC group，同圖同權重 | 426 | 0.8486 | 0.6963 | 14.85% |
| CPC group，跨權重 | 107 | 0.9228 | 0.7707 | 11.33% |
| CPC subclass，同圖同權重 | 3,904 | 0.7464 | 0.5943 | 17.12% |
| CPC subclass，跨權重 | 466 | 0.3518 | 0.2440 | 37.66% |
| Assignee projection，同圖同權重 | 1,738 | 0.3357 | 0.2664 | 35.15% |
| Directed citation，同圖同權重 | 672 | 0.1308 | 0.0959 | 44.49% |

這些是方法組成、節點母體與圖層都可能不同的分層描述，不能解讀成網絡層或權重造成了差異。Degree sensitivity 有 1,263 列；方法分數排名與 degree 的 Spearman 中位數 0.7418，四分位距 0.3147–0.9927，其中 1,027 列為正、206 列為負。比較列上的 degree alignment 與反轉率相關約 −0.212，global density 與反轉率相關約 −0.092；重複方法／時間窗下僅作探索性關聯，不作因果或獨立樣本推論。

V4 建立 338 個 network-variant 描述列。Clustering、local density 與 community modularity 沒有可核對的凍結統計量／分群契約，因此未計算；7,313 個網絡依賴列均標記 `NEEDS_RESEARCH_REVIEW`。這部分尚不能回答 clustering 或 community 是否解釋測量差異。

## Blocked selection 與時間範圍

Accepted 與有效 Blocked 的 cell-level 描述分母為 2,632 + 7,781 = 10,413；Accepted 比率為 25.28%。另有 275 Reuse、1,975 raw N/A、850 domain N/A、271 extension 覆蓋與 25 equivalence sidecar，各自分開計數。這是 queue-cell 組成，不是節點分數代表性估計。Blocked cells 沒有相應 Accepted 節點結果，故 outcome-level bias 方向與 missing-at-random 無法辨識；沒有做 selection correction。

研究時間仍為 2016–2025。年度結果為主；Rolling3、Rolling5、Pooled 只作敏感度，沒有將重疊窗當獨立樣本。分析只涵蓋已通過 V4 比較條件的 Accepted 輸出，不外推到 7,781 個 Blocked cells。

## 執行與例外

- Deterministic tests：18/18 PASS；production preflight：2,632 Accepted receipts/results、275 Reuse 對帳、475 個 domain dependency files 與 8,159 個 references 雜湊通過，完整性失敗 0。
- Production pilot：PASS；664 個共同節點；Fenwick inversion count 與 SciPy tau-b 交叉核對通過。Pilot 用時約 0.147 秒、process peak working set 約 180 MiB。
- Background runner：`COMPLETED_PARTIAL`，108 個分析單位中 103 PASS、5 BLOCKED；成功單位涵蓋 1,263 個 Accepted cells，53 個 cells 位於失敗單位。成功單位中位耗時 6.36 秒、最長 88.52 秒；最大記錄 RSS 約 1.62 GiB，未觸及 4 GiB／1,800 秒單位門檻。
- 四個 `BrokenPipeError [WinError 109]` 單位：assignee projection pooled 2016–2025、assignee projection 2019、citation directed Rolling3 2019–2021、citation directed Rolling3 2023–2025。它們以單次失敗收據隔離，未重試。
- 一個 assignee projection 2016 單位遇到 Windows `PermissionError [WinError 5]`，發生於我仍在讀取活躍 checkpoint 的期間，可能是監看與 atomic replace 競爭所致；不把它解讀為算法錯誤，也不隱去這筆可能由監看造成的失敗。runner 結束後停止讀活躍 checkpoint，沒有再重試。
- 570 項 V4 output-manifest entries 全部 size／SHA 相符；原 12/14 Queue SHA 維持 `fc59fa72082433f51a431561b6154e98c13a9ad9b3704a2f32bce61529898e74`，Supervisor 結束時為 IDLE。既有 V4／凍結輸入基線 hash 對照無差異。

## 判決

- **VERIFIED**：輸入收據／SHA 綁定、method score 方向與共同節點篩選規則、rank/tie 計算、獨立 oracle、成功 unit checkpoint 與輸出 manifest 完整性。
- **EXPLORATORY**：方法家族、Degree、網絡層／權重、年度與敏感度窗的描述性差異；B27J/G02C 的 normalized-RSH 歷史案例重現。
- **INCONCLUSIVE / NEEDS_RESEARCH_REVIEW**：哪個 RSH 變體符合目標構念、未映射方向、clustering/community 解釋，以及 blocked-outcome selection bias。
- **BLOCKED**：5 個 V4 分析單位失敗；P4 仍有 7,781 個有效 Blocked cells。沒有把這些狀態改為 Accepted 或 N/A。

本補充不是因果結論，也不判定哪個 Structural Hole 指標「才是正確版本」。
