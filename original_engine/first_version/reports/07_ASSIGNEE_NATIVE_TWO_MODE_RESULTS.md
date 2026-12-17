# 2016 Assignee native two-mode results

## 分析單位和公式

原始二模關係是 assignee × patent incidence。Burchard–Cornwell (2018) 的 `Γ_i` 是 ego 原始專利 affiliations 範圍內、可由這些專利接觸到的同類 assignees。`r_ij=|Γ_j∩Γ_i|/|Γ_i|`，`ES_i^native=|Γ_i|−Σ_j r_ij`；這不是從整張共同受讓投影反推的 ES。

## 2016 結果

- 43,414 個 assignee 節點；6,153 個節點有至少一個 same-class contact。
- 原文 Eq. (6)–(7) binary native effective size 已完成，489 個節點做獨立直接集合參考，並有外部 affiliation 排除、isolate 及論文 Figure 3 值的 fixture。
- 與 binary one-mode projection effective size 對齊的 n=6,153；Spearman=0.987855；297 個節點的 ES 數值不等。
- 在數學上近似的整體排序，不表示計算相同。投影可能把「在其他專利上同時出現」的同儕關係帶入；native 的 `Γ_j` 僅在 ego 原始 affiliation boundary 內形成。
- Weighted native Eqs. (9)–(10) 尚未計算。`efficiency_derived` 與 `constraint_sum_derived` 是明確標記的研究者衍生量，不是本文原始 node-level 指標。

## 界線

這一結果支持在研究問題依賴 patent affiliations 時，將 native 二模作為 projection sensitivity；它不證明 native 方法普遍較優。來源為 Burchard & Cornwell (2018), DOI `10.1016/j.socnet.2018.04.001`, Eqs. (6)–(8)，printed pp. 14–15。執行收據 `native_two_mode/NATIVE_TWO_MODE_RECEIPT.json`。
