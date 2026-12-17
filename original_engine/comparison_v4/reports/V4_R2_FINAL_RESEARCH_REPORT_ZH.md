# Structural Hole Benchmark V4.1：最終實證報告

**V4 狀態：`V4_ANALYSIS_COMPLETE`（108/108 個凍結 analysis units 通過）。**
**P4 狀態：`BENCHMARK_PARTIAL_WITH_BLOCKERS`；Accepted 2,632、Reuse 275、有效 Blocked 7,781、READY 0。**
本輪僅分析已接受輸出；沒有重新計算 103 個 R1 PASS 單元，也沒有執行 P4 Queue。

## 一致性與排名反轉

最新 R2 彙整含 7,507 組 pairwise method-window 比較、140,084 筆 casebook 節點列。Spearman 中位數 0.455538；Kendall tau-b 中位數 0.382757；節點對反轉比例中位數 0.235617；共同定義節點數中位數 675。

比較只使用同一分析單元內共同定義的 node IDs；undefined/non-finite 值不轉成 0；ties 使用平均排名。反轉比例按可比較節點對計算。跨方法、節點與時間窗的中位數是描述性統計，不代表獨立樣本或顯著性。

## 時間窗

| 範圍 | 比較數 | rho 中位數 | tau-b 中位數 | 反轉比例中位數 |
|---|---:|---:|---:|---:|
| ANNUAL | 3558 | 0.510596 | 0.408340 | 0.233225 |
| ROLLING3 | 2310 | 0.442527 | 0.357634 | 0.227339 |
| ROLLING5 | 1406 | 0.406225 | 0.322733 | 0.294151 |
| POOLED | 233 | 0.361291 | 0.300051 | 0.296491 |

2016–2025 年度窗為主要分析；Rolling3、Rolling5、Pooled 為敏感度。重疊窗彼此相依，沒有當成獨立樣本。

## Weight 與 Network Layer

Weight comparison 分層：

| Weight stratum | n | rho 中位數 | tau-b 中位數 | 反轉中位數 |
|---|---:|---:|---:|---:|
| SAME_EDGE_SUPPORT_CROSS_WEIGHT | 573 | 0.359652 | 0.250572 | 0.371951 |
| SAME_GRAPH_SAME_WEIGHT | 6934 | 0.487974 | 0.397960 | 0.212056 |

Network layer 分層：

| Network layer | n | rho 中位數 | tau-b 中位數 | 反轉中位數 |
|---|---:|---:|---:|---:|
| CPC_group_projection | 533 | 0.863809 | 0.705071 | 0.143529 |
| CPC_subclass_projection | 4370 | 0.523785 | 0.405833 | 0.203316 |
| assignee_projection | 1896 | 0.335022 | 0.265663 | 0.352703 |
| citation_directed | 708 | 0.107202 | 0.078496 | 0.447754 |

Degree sensitivity 有 1,316 列；分數排名與 degree 排名關聯中位數 0.733318。這是關聯，不是 degree 導致方法差異的因果證據。

Clustering/community 未估算：缺少已驗證且凍結的統計量與 partition 契約，維持 NEEDS_RESEARCH_REVIEW。跨節點域與不同圖表示不直接比較。

## B27J／G02C：Raw 與 Normalized RSH 分開

Raw RSH pilot：B27J constraint/RSH 排名 641/627；G02C 267/297；反轉=False。
Normalized RSH historical sensitivity：B27J 641/117；G02C 267/473；反轉=True；rho/tau-b=0.830496/0.663595。兩個 RSH 欄位是不同版本，不合併也不據此選定構念。

## Blocked 選擇與推論界線

Accepted=2,632，effective Blocked=7,781；Accepted/(Accepted+Blocked)=25.2761%。Blocked 沒有節點 outcome，故 outcome-level selection bias 方向與 missing-at-random 無法識別。

總結屬探索性實證：測量一致性不是構念等價，排名反轉不是因果證據；沒有以統計顯著性挑選方法。V4 計算完成不會改變 P4 Benchmark 未完成的判定。

資料來源為 R2 的 agreement、casebook、degree、network dependence、temporal、family、network-variant 與 selection 輸出；所有彙總由本報告產生程序自這些實際檔案重新計算。
