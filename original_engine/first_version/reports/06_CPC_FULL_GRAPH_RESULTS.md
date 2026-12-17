# CPC 全圖結果與尚缺變體

## 分類單位

`cpc/group/` 實際含 163,939 個 subgroup-form CPC symbols（例如 `A01B49/06`），不是公司、發明人或 subclass 節點。`cpc/subclass/` 是 665 個 subclass nodes 的獨立敏感度圖。以每件 2016 非撤回 utility grant 的 CPC incidence 建構；全圖 2,578,742 條 patent-symbol incidence、8,339,697 條無向 binary projection edges，244 isolates，最大 component 163,382 nodes。

## 已有全圖計算

- Binary core: degree、open/closed alter pairs、P、closure、effective size、efficiency、Burt constraint，全 163,939 symbols；保存輸出恒等式及 33 個實際 ego 直接參考核對。
- P/Q/PQ: 全 163,939 symbols；P>0 / Q defined 為 125,736；全圖 unordered distance-2 pair sum 669,533,972，節點 PQ 總和與全域恒等式差約 `1.19×10⁻⁷`；另對 30 個 ego、degree 2–200 做獨立精確 pair oracle。
- Subclass binary core: 665 symbols；保存 parent parity 與全節點 sparse output。
- 新增方法比較：21 組全圖 pairwise correlation、63 組 exact-k top overlap、1,096 個有足夠 P 變異的 degree strata。`ES=1+2P/k` 最大誤差 `4.55×10⁻¹³`；PQ=P×Q 的浮點最大差 `1.87×10⁻⁹`。

## 尚未完成

- CPC subgroup JS seven-term：未計算。用固定 seed 從 16,679,394 個 directed CSR edges 抽 3,000 條做資源預估；平均每 edge 的 common-neighbor induced subgraph 約有 11,418 條 undirected edges。對整圖 reference nested loop 的預估量約 3,809 億次 membership iterations。這是成本估算，不是數值結果；在不改公式的前提下，目前 Python reference 不適合啟動全圖任務。完整 preflight 記錄在 `cpc/JS7_RESOURCE_PREFLIGHT_20261204.json`。
- CPC subgroup weighted/count/fractional structural metrics、native two-mode BC18、CPC ISH/RSH 和十年 CPC windows 未完成。Subclass 層只完成 binary 與本報告後述的 count/fractional weighted Burt core。
- CPC subgroup 代碼是 taxonomy nodes，不能套用公司行為或發明人 brokerage 詮釋。

## CPC subclass 加權敏感度（2016；新增）

獨立的 665-node CPC subclass 圖另完成 co-assignment count 與每件專利 fractional `1/(subclass_count−1)` 兩種加權投影的 Burt constraint、effective size 與 derived efficiency。兩個加權圖各有 42,309 條支援邊、1 個 isolate；可比較的非孤立節點 n=664。這是分類層級的投影敏感度，不是受讓人／發明人 brokerage。

| 加權投影 vs. binary | Constraint Spearman | Effective size Spearman | Efficiency Spearman |
|---|---:|---:|---:|
| Co-assignment count | 0.4296 | 0.9922 | 0.5246 |
| Fractional `1/(s−1)` per patent | 0.4240 | 0.9919 | 0.4948 |

上述相關只描述 2016 這張 CPC subclass 圖；高 ES 排名相關不能推出其餘指標等價。五個不同度數層級節點的 SciPy 稀疏矩陣獨立參考，Constraint 最大誤差分別為 `2.78×10⁻¹⁷` 與 `8.33×10⁻¹⁷`，ES 最大誤差均為 0。逐節點輸出、比較表及輸入／輸出 SHA256 見 `cpc/subclass_weighted/CPC_SUBCLASS_WEIGHTED_CORE_RECEIPT.json`。

另外對 constraint（反向）、effective size 與 efficiency 算 binary-vs-weighted 的 Top 1%/5%/10% 精確 k overlap，共 18 列；排序使用 CPC symbol 作同分決勝。見 `cpc/subclass_weighted/CPC_SUBCLASS_WEIGHTED_TOP_K_OVERLAP.csv`，並已併入 `04_ALL_METRIC_COMPARISON.csv`。

前一小節只完成 CPC subclass Burt weighted core；CPC subclass JS7 在下節另有完整 binary/count/fractional 結果。CPC subgroup 的全圖 JS7 與 CPC native two-mode 均未完成；不得將本節結果外推到 subgroup-code graph 或專利團隊中的行動者。

## CPC subclass Johnson–Sasson 七項分解（2016；新增）

按 Johnson 與 Sasson（2026）Eq. 4、`O_j=1`，已對 665 個 CPC subclass symbols 完成 binary、co-assignment count-weighted 與 fractional-weighted 七項分解。每個 variant 有 14 個 50-node checkpoint；全節點各項加總到既有 Constraint 的最大誤差依序為 `1.11×10⁻¹⁶`、`2.22×10⁻¹⁶`、`3.33×10⁻¹⁶`。三種 variant 的獨立 cubic oracle 都在 5 個低度節點（degree 1、1、2、2、2）逐項誤差為 0。來源公式頁碼與完整來源限制見 `FORMULA_SOURCE_AUDIT_20261204.md`；論文 DOI：[10.1287/stsc.2024.0297](https://doi.org/10.1287/stsc.2024.0297)。

跨節點 covariance attribution 以 population covariance (`ddof=0`) 分解 Constraint variance，並保留負值；它不是因果或「單項獨立解釋率」：

| variant / population | n | T1 inverse-degree | T2 tie heterogeneity | T4 triadic | T5 indirect | T6 shadow | T7 quadriad |
|---|---:|---:|---:|---:|---:|---:|---:|
| Binary / nonisolates | 664 | 99.35% | 0.00% | 0.98% | 0.02% | −0.19% | −0.16% |
| Count / nonisolates | 664 | 62.76% | 17.02% | 16.81% | 2.11% | −0.28% | 1.59% |
| Fractional / nonisolates | 664 | 42.53% | 33.12% | 19.20% | 3.57% | −0.26% | 1.84% |
| Binary / degree≥2 | 662 | 97.97% | 0.00% | 2.53% | 0.05% | −0.31% | −0.24% |
| Count / degree≥2 | 662 | 44.76% | 25.23% | 24.77% | 3.00% | −0.35% | 2.60% |
| Fractional / degree≥2 | 662 | 27.49% | 41.62% | 24.29% | 4.42% | −0.29% | 2.48% |

`T3=0` under the declared `O_j=1` convention. In the binary graph `T2=0` because every alter share is equal. These values show that the decomposition's covariance attribution changes with projection weights and eligible population; they do not establish that degree or any term causes constraint or patent outcomes. Full node scores and all 7×7 covariance matrices are in `cpc/subclass_js7/`.

The corrected resource preflight `JS7_SUBCLASS_RESOURCE_PREFLIGHT_20261204_V2.json` supersedes the earlier V1 file only for its mislabeled brute-force loop estimate. It estimated 4,338,268,710 iterations for an independent cubic oracle over all egos, while the optimized common-set scan estimate was 281,089; all three CPC subclass variants then completed with checkpoints and oracle verification. No CPC subgroup JS7 score was computed.

詳細全節點比較與收據見 `cpc_pair_quality/CPC_GROUP_COMPARISON_RECEIPT_20261204.json`。既有網絡原始驗證收據仍在 `cpc/VERIFICATION_RECEIPT.json`；本報告不覆寫舊結果。
