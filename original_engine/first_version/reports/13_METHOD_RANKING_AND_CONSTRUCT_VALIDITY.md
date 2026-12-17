# 方法排序與構念效度：2016 專利網絡可支持的結論

## 不能用一張排行榜回答「哪個結構洞最正確」

指標先量不同東西，排行榜只顯示它們對指定母體的相對排序。統計相關和 Top-k 重疊是測量關係，不是效度的金標準，也不會證明某個構念真的帶來專利產出或競爭優勢。原始文獻有不同理論機制時，要依研究問題選擇並保留替代定義。

## 2016 受讓人 binary graph

圖有 43,414 個 observed assignee 節點、7,135 邊；37,261 個 isolates、6,153 個 nonisolates、1,284 個 P>0 節點。下表只用 pairwise-valid 節點，n 因分數未定義而不同。

| 比較 | n | Pearson | Spearman | 能說明什麼 |
|---|---:|---:|---:|---|
| degree vs. effective size | 6,153 | 0.975 | 0.739 | ES 具有明顯規模關係；degree 並不能單獨決定所有全網排序。 |
| degree vs. constraint | 6,153 | −0.522 | −0.747 | constraint 與 degree 有關，且方向相反；相關不等同公式。 |
| degree vs. P | 43,414 | 0.734 | 0.478 | 開放組合總量與可連對象數量有關。 |
| degree vs. Q | 1,284 | −0.032 | −0.482 | 只在存在 open gap 的節點比較；Q 是稀缺程度平均，不是機會總量。 |
| P vs. ES | 6,153 | 0.814 | 0.9998 | binary 固定 degree 恆等式使同 degree 內同序；全網高 Spearman 不等於獨立證據。 |
| P vs. Q | 1,284 | 0.014 | −0.382 | open-gap 數與每個 gap 的替代者稀缺度可分離。 |
| P vs. PQ | 43,414 | 0.9993 | 0.99999 | 本 assignee graph 的排序極接近；Q 在此樣本排序差異小，仍不代表定義相同。 |
| constraint vs. Q | 1,284 | −0.012 | 0.371 | 在 Q 有定義的樣本裡，兩者並非同一排序。 |

count-weighted / fractional-weighted 指標與 binary 的 Spearman：constraint 分別 0.950 / 0.923；effective size 0.886 / 0.861；efficiency 0.994 / 0.993。權重規則改變分數，尤其 constraint 與 ES 的排序，不應只報 binary 版本後將權重當作小細節。

## 2016 CPC subgroup-code co-classification projection

這張圖有 163,939 個 CPC subgroup-form symbols、8,339,697 條邊；它描述同一專利上代碼共同出現。所有 CPC 相關結果只能支持分類碼拓撲的測量比較，不能說某個分類碼是策略仲介者。

| 比較 | n | Pearson | Spearman | 前 1% exact-k Jaccard |
|---|---:|---:|---:|---:|
| ES vs. P | 163,695 | 0.728 | 0.997 | 0.901 |
| degree vs. P | 163,939 | 0.676 | 0.952 | 0.878 |
| degree vs. constraint | 163,695 | −0.259 | −0.991 | 0.708（constraint 反向排名） |
| ES vs. PQ | 163,695 | 0.386 | 0.977 | 0.541 |
| P vs. PQ | 163,939 | 0.803 | 0.965 | 0.490 |

所有 1%/5%/10% exact-k 比較有確定的符號次序 tie-break。Q 僅在 `P>0` 的 125,736 個代碼定義。詳細 21 組 pairwise statistics、63 個 top-k 比較與 1,096 個 degree strata 位於 `cpc_pair_quality/`。

### CPC subclass 加權敏感度

665 個 subclass symbols 的 count-weighted 與 fractional-weighted Burt core 已完成，binary 對照只在 664 個非孤立 symbols 計算。兩種權重下 ES 排序與 binary 很接近（Spearman 0.9922 與 0.9919），Constraint 排序則約 0.43，Efficiency 約 0.52 與 0.49。精確 Top-k Jaccard 也顯示方法差異：

| 指標與權重 | Top 1% | Top 5% | Top 10% |
|---|---:|---:|---:|
| Constraint, count | 0.077 | 0.115 | 0.186 |
| Constraint, fractional | 0.077 | 0.133 | 0.207 |
| Effective size, count | 1.000 | 0.838 | 0.914 |
| Effective size, fractional | 1.000 | 0.889 | 0.914 |
| Efficiency, count | 0.273 | 0.236 | 0.229 |
| Efficiency, fractional | 0.273 | 0.172 | 0.207 |

Top-k 使用 664 個非孤立 symbols、精確 k、constraint 反向排序、同分時 CPC symbol 字典序。這些結果說明在這張 CPC subclass 分類拓撲內，權重對不同指標的影響不同；它不提供 actor-level 預測或策略 brokerage 效度證據。完整資料在 `cpc/subclass_weighted/CPC_SUBCLASS_WEIGHTED_VS_BINARY.csv`、`CPC_SUBCLASS_WEIGHTED_TOP_K_OVERLAP.csv` 及 execution receipt。

### CPC subclass Johnson–Sasson 分解

binary、count-weighted、fractional-weighted JS7 都已在 665 個 symbols 上完成，七項和既有 Constraint 的最大重建誤差小於 `3.4×10⁻¹⁶`，五個低度 ego 的獨立 cubic oracle 各項誤差為 0。非孤立節點的 signed covariance attribution 中，T1 inverse-degree 對 binary / count / fractional Constraint variance 的 attribution 分別為 99.35% / 62.76% / 42.53%；限制 degree≥2 後為 97.97% / 44.76% / 27.49%。這是 T1 與總 Constraint 的 covariance share，不是因果比例或純單項 variance share；其餘項含正負 covariance 和交互作用。分類代碼層結果不代表公司或發明人的行為。完整矩陣和分母見 `cpc/subclass_js7/JS7_COVARIANCE_AUDIT_V2.csv`。

## 構念對照

| 若研究問題是… | 量測的主要部分 | 需要配套呈現 |
|---|---|---|
| ego 有幾組未連線的聯繫對象？ | P | degree；P 是量，不含替代者稀缺。 |
| 這些組合有多少其他共同仲介者？ | Q | 同時列 P；P=0 時 Q 缺值。 |
| 機會數乘上每個機會的稀缺程度是多少？ | PQ | 與 P、Q 分開，不把 Q 單獨當總機會。 |
| ego 有多少非冗餘直接聯繫？ | effective size | binary/weighted 定義、degree 與 affiliation boundary。 |
| 沿用 Burt constraint 的結果代表什麼？ | constraint + JS decomposition/covariance | degree、tie concentration、結構 terms、樣本分母、負交互項。 |
| 原始 affiliation 二模網絡中非冗餘聯繫多少？ | Burchard–Cornwell native ES | 與投影分開，說清楚 ego 的原始 affiliations。 |
| ego 是否是全網路徑的必經點？ | betweenness / articulation / removal impact | 說明 shortest-path 邊界、component、被移除後的替代路徑。 |
| 角色型 brokerage 是否存在？ | Gould–Fernandez | 需要事先定義互斥角色群與有向邊。 |

## 排名和驗證的界線

`assignee_2016/CROSS_METHOD_CORRELATIONS.csv`、`TOP_K_OVERLAP_MATRIX.csv`、`DEGREE_CONDITIONAL_CORRELATIONS.csv` 與 CPC 的新比較檔是指定資料版本的比較結果。不能以「相關最高」選方法；應看其數學定義是否對應研究問題、網絡建構是否匹配、時間與結果量測是否可信，以及假設在對應 outcome 設計中是否成立。

目前沒有足夠證據宣稱任一 SH score 對所有假說最好。若論文焦點是替代者，應把 P 和 Q 分開報告，PQ 作為總量；若焦點是既有 Burt 文獻，保留 constraint 但加上分解及 degree/sampling 的診斷；若理論依賴原始 affiliations，加入 native two-mode 敏感度。這是構念對齊建議，不是結果顯著後才選擇主指標。
