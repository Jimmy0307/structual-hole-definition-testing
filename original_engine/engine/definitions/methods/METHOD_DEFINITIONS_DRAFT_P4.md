# 方法參數定義草案 P4（數學端）

日期：2026-12-09。狀態：**草案，僅供研究者逐列核可**；本檔不啟用、不變更任何方法或登錄表。

研究設計：同一筆資料上每個方法只跑一次，再比較輸出。所以每個尚未解鎖的方法都需要**一個**基準定義（參數值、慣例、輸入物件）。優先採用原論文自己明載或實驗使用的設定。

- 完整欄位（原文引句 ≤25 字、檔案、PDF 頁碼、替代方案、相依性）見同目錄 `METHOD_DEFINITIONS_DRAFT_P4.csv`（48 列，M-01…M-48）。
- 範圍：`p4_lane_c/methods/METHOD_GAP_REGISTER_P4.csv` 中 closable_now = RESEARCHER_DECISION（32）或 NO（10），另加 6 個已建置但待決的項目（effective_size_binary、exclusive_indicator、RSH_weighted、global_betweenness_exact、Opsahl_native_closure、BC_redundancy_binary）。
- 不在本表範圍（由另一位代理人起草，本表只標注相依）：inventor/citation 網路定義、CPC 分數權重規則、tie_concentration 權重、CPC_patent_incidence 焦點模式。
- 頁碼皆以 PyMuPDF 開啟 PDF 驗證（`python -I`）；「PDF p.」指 PDF 檔頁序，不一定等於期刊印刷頁碼。

## 動作統計

- 採用定義（ADOPT_DEFINITION）：32
- 排除（無來源）（EXCLUDE_NO_SOURCE）：6
- 需補來源（NEEDS_SOURCE）：5
- 此層不適用（NOT_APPLICABLE_ON_LAYER）：5
- 合計 48 列；A 組 7、B 組 25、C 組 16。

## 共用慣例（多列引用，需一併核可）

| 代號 | 內容 | 依據 |
|---|---|---|
| X1 | 共用參考社群分割 C_ref：每個層×視窗一個，`networkx.louvain_communities(weight=None, resolution=1.0, seed=20261203)`，在 LCC 上計算；HIS、MaxD、HAM（m=|C_ref|）共用同一份並記錄雜湊。 | 分析慣例；與 2016 受讓人試跑的主情境 louvain_r1_s20261203 相同（diffusion/run_diffusion.py:154, :235）。Lou13 原文用預先給定的社群（學科、公司），本資料無對應物。 |
| X2 | LCC 規則：HIS、MaxD、HAM 只在最大連通元件上計算，其他節點為 null 並標記。 | 原生 ham/HAM_PROTOCOL.md；分析慣例。 |
| X3 | 未定義值一律輸出 null（不是 0），並附旗標欄；空加總為 0 的計數量（PQ、PQe）除外。 | 分析慣例；與 BCON26 表 1 的 Q（P=0 未定義）一致。 |
| X4 | 所有隨機步驟的種子為 20261203。 | 原生程式預設（ham_sparse.py:23、run_diffusion.py）。 |
| X5 | 成員矩陣 B：受讓人 = 視窗內受讓人×CPC 次類曝光計數列正規化（原生 run_f11_overlap.py）；CPC_subclass 的類別 = CPC 部（section）；CPC_group 的類別 = 所屬 CPC 次類；專利（關聯層對側）= 專利×CPC 次類列正規化。 | Overlap26 PDF p.7 PIRA 例「We row-normalize the category matrix」為來源實驗類比；CPC 層的類別選擇屬分析慣例。 |
| X6 | 加權一模投影的權重 = EDGES.shared_patent_count（計數）。分數權重另由權重代理人處理。 | 分析慣例；與已凍結的受讓人計數權重一致。 |


## A 可直接採用（來源明確）

原文已明載公式與（或）實驗設定；研究者只需確認。

| 編號 | 方法 | 影響列數（依層） | 建議定義（摘要） | 依據類型 | 建議動作 | 執行準備 |
|---|---|---|---|---|---|---|
| M-01 | `degree` (F12) | 98（CPC_group_projection=24;CPC_patent_incidence=25;CPC_subclass_projection=24;assignee_patent_incidence=25） | d(v)=\|N(v)\|；投影層為相異鄰居數，關聯層為相異對側節點數（Latapy PDF p.2, p.9）。 | 來源明載 | 採用定義 | 新外掛（小） |
| M-02 | `cost_gamma_delta_sensitivity` (F09) | 74（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=24） | 改用 GH20 自己的實驗格點：δ=0.9、dmax=10，γ∈{0,.5,.7,1}×η∈{0,.5}×b∈{equal,tri}，共 16 欄；δ 不變動（GH20 p.19–20）。 | 來源實驗設定 | 採用定義 | 新外掛（大） |
| M-03 | `global_betweenness_exact` (F06) | 74（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=24） | Freeman 1977 原始 C_B（未正規化），另附 C'_B=2C_B/(n²−3n+2)；稀疏轉接器屬工程。 | 來源明載 | 採用定義 | 新外掛（中） |
| M-04 | `covariance_variance_attribution` (F02) | 73（CPC_group_projection=25;CPC_subclass_projection=24;assignee_projection=24） | 每層×視窗一列：以 JS7 七項計算 Var(C) 的分解，分組為二元項 T1–3、三元項 T4–5、二次項 T6–7 及其共變異比例（JS26 p.9）。 | 來源實驗設定 | 採用定義 | 新外掛（小） |
| M-05 | `BC_redundancy_binary` (F10) | 49（CPC_patent_incidence=25;assignee_patent_incidence=24） | 登錄單位採配對層級 r_ij（BC18 式 6，Γ(j) 限於 ego 邊界）；ego 加總 = same_class_contacts − ES，資訊重複，不登錄。 | 來源明載 | 採用定義 | 新外掛（小） |
| M-06 | `Opsahl_native_closure` (F10) | 49（CPC_patent_incidence=25;assignee_patent_incidence=24） | 採本地 2011-05-06 草稿 p.10 的局部 4-path 封閉係數；無 4-path 時為 null；附版本差異註記。 | 來源明載 | 採用定義 | 現有程式碼 |
| M-07 | `exclusive_indicator` (F04) | 48（CPC_group_projection=24;CPC_subclass_projection=24） | 同時輸出 PQe（計數）與 Qe=PQe/P（P=0 時為 null），兩者皆為 BCON26 p.19 原文定義。 | 來源明載 | 採用定義 | 現有程式碼（極小修改） |

## B 需研究者核可的分析慣例

公式有來源，但至少一個參數、慣例或輸入物件是分析者選擇的，須逐列核可。

| 編號 | 方法 | 影響列數（依層） | 建議定義（摘要） | 依據類型 | 建議動作 | 執行準備 |
|---|---|---|---|---|---|---|
| M-08 | `attribute_augmented_ties` (F11) | 125（CPC_group_projection=25;CPC_patent_incidence=25;CPC_subclass_projection=25;assignee_patent_incidence=25;assignee_projection=25） | 只在每個 ego 網內，對未相連的 alter 配對加入 β=Σ B(x,j)B(y,j) 的連結，再算 Burt 有效規模與限制度；現有程式碼是全域加邊，會改變 alter 集合，必須改寫。 | 來源明載 + 分析慣例 | 採用定義 | 新外掛（中） |
| M-09 | `fractional_overlapping_roles` (F11) | 125（CPC_group_projection=25;CPC_patent_incidence=25;CPC_subclass_projection=25;assignee_patent_incidence=25;assignee_projection=25） | Overlap26 式 5 的 Gould–Fernandez 五種角色；無向資料雙向計數（PIRA 表 11 守門者=代表者佐證）；僅一模層。 | 來源明載 + 來源實驗設定 + 分析慣例 | 採用定義 | 新外掛（中） |
| M-10 | `knowledge_heterogeneity` (F12) | 124（CPC_group_projection=25;CPC_patent_incidence=25;CPC_subclass_projection=25;assignee_patent_incidence=25;assignee_projection=24） | 受讓人自身 CPC 次類分布的 Blau 指數 1−ΣB²；只適用受讓人層，CPC 層恆為 0 故不適用。 | 來源明載 + 原生程式預設 + 分析慣例 | 採用定義 | 新外掛（小） |
| M-11 | `alter_composition` (F11) | 123（CPC_group_projection=25;CPC_patent_incidence=25;CPC_subclass_projection=25;assignee_patent_incidence=24;assignee_projection=24） | M=AB；關聯層依 Overlap26 p.8 的二模解讀（A=焦點×對側、B=對側×類別）。 | 來源明載 + 原生程式預設 + 分析慣例 | 採用定義 | 新外掛（小） |
| M-12 | `alter_heterogeneity` (F11) | 123（CPC_group_projection=25;CPC_patent_incidence=25;CPC_subclass_projection=25;assignee_patent_incidence=24;assignee_projection=24） | H=1−Σp²，p 為 AB 列正規化；孤立點或鄰居缺 B 列時為 null。 | 來源明載 + 原生程式預設 + 分析慣例 | 採用定義 | 新外掛（小） |
| M-13 | `density` (F12) | 122（CPC_group_projection=24;CPC_patent_incidence=25;CPC_subclass_projection=24;assignee_patent_incidence=25;assignee_projection=24） | 改為整體網路層級：一模 2m/(n(n−1))、二模 m/(n⊤n⊥)；節點層級 ego 密度等同群聚係數，不重複登錄。 | 來源明載 + 分析慣例 | 採用定義 | 新外掛（小） |
| M-14 | `strength` (F12) | 122（CPC_group_projection=24;CPC_patent_incidence=25;CPC_subclass_projection=24;assignee_patent_incidence=25;assignee_projection=24） | s(v)=Σ z_vj，z=共同專利數（計數權重）；本地無原始文獻（Barrat 2004 未在硬碟），屬分析慣例。 | 分析慣例 | 採用定義 | 新外掛（小） |
| M-15 | `clustering_closure` (F12) | 98（CPC_group_projection=24;CPC_patent_incidence=25;CPC_subclass_projection=24;assignee_patent_incidence=25） | 一模局部群聚係數，度數≥2 才有定義；關聯層由 Opsahl_native_closure 涵蓋，不另跑。 | 來源明載 + 分析慣例 | 採用定義 | 新外掛（小） |
| M-16 | `open_triads` (F12) | 98（CPC_group_projection=24;CPC_patent_incidence=25;CPC_subclass_projection=24;assignee_patent_incidence=25） | 一模層 = C(d,2)−\|E_N(v)\|，數值上等同 BCON26 的 P；建議登錄為 P 的別名，不另行計算。 | 來源明載 + 分析慣例 | 採用定義 | 現有程式碼 |
| M-17 | `HAM_continuous_objective` (F08) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | He16 演算法 1：ε=1e-4（原文）、m=參考分割社群數、種子 20261203、高斯+QR 初始化、僅 LCC。 | 來源明載 + 原生程式預設 + 分析慣例 | 採用定義 | 新外掛（中） |
| M-18 | `HAM_kmeans_stage` (F08) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | 移除前 5% spanner 後以 KMeans（k-means++、n_init=10、random_state 固定）分群；輸出為社群標籤而非洞分數，優先度低。 | 來源明載 + 分析慣例 | 採用定義 | 現有程式碼 |
| M-19 | `HIS` (F07) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | α=0.3、β_S=0.5−0.5^\|S\|（Lou13 p.7 原文經驗值）；權威度用 PageRank(0.85)；社群用共用參考分割 C_ref（Louvain r=1.0、seed 20261203、不加權）；僅 LCC。 | 來源實驗設定 + 原生程式預設 + 分析慣例 | 採用定義 | 新外掛（中） |
| M-20 | `MaxD_objective_restricted` (F07) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | Lou13 式 7，在不相交分割與單位邊下 MC=跨社群邊數；節點分數為單點刪除的減少量，另附全候選貪婪順序。 | 來源明載 + 原生程式預設 + 分析慣例 | 採用定義 | 現有程式碼 |
| M-21 | `SHCE_longer_distance` (F09) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | δ=0.9、dmax=10、b=equal、γ=0.5、η=0；指數採推導式 δ^(ℓ−1)。需可擴展的新外掛。 | 來源實驗設定 + 分析慣例 | 採用定義 | 新外掛（大） |
| M-22 | `walk_discounted_quality` (F04) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | β=0.5/λ1(G_w)（整個視窗圖的最大特徵值，保證對每個 ego 收斂）；輸出平均 Q_walk（P=0 為 null）與加總 PQ_walk。 | 來源明載 + 分析慣例 | 採用定義 | 新外掛（大） |
| M-23 | `SHCE_dmax2_scenarios` (F09) | 74（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=24） | 單一格 δ=0.9、dmax=2、b=equal、γ=0.5、η=0；用現有兩步精確化簡式。 | 來源明載 + 來源實驗設定 + 分析慣例 | 採用定義 | 現有程式碼（改參數） |
| M-24 | `bonding_utility_scenario` (F09) | 74（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=24） | γ=1（價值全歸路徑來源），δ=0.9、dmax=10；『bonding→γ=1』的對應屬分析慣例。 | 來源明載 + 來源實驗設定 + 分析慣例 | 採用定義 | 新外掛（大） |
| M-25 | `bridging_utility_scenario` (F09) | 74（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=24） | γ=0（價值全歸中介者），δ=0.9、dmax=10；dmax=2 時等於 deg+1.8·PQ，無新資訊，故用 dmax=10。 | 來源明載 + 來源實驗設定 + 分析慣例 | 採用定義 | 新外掛（大） |
| M-26 | `shortest_bypass_rho` (F04) | 74（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=24） | ρ=0.5：單一長度 2 競爭者時 1−ρ=1/2 與基本 Q 的 1/c_ij 一致；輸出平均與加總。 | 來源明載 + 分析慣例 | 採用定義 | 新外掛（小） |
| M-27 | `effective_size_weighted` (F01) | 73（CPC_group_projection=25;CPC_subclass_projection=24;assignee_projection=24） | Borgatti97 式 1–3，j 只加總 ego 的鄰居 N(i)（原文 p.2）；三層皆用計數權重。 | 來源明載 + 分析慣例 | 採用定義 | 現有程式碼 |
| M-28 | `RSH_weighted` (F03) | 50（CPC_group_projection=25;CPC_subclass_projection=25） | CPC 層用共同專利數為權重；輸出 RSH_raw 與 RSH_raw/(N(N−1)/2)（不乘 100），N<2 為 null。 | 來源明載 + 分析慣例 | 採用定義 | 現有程式碼 |
| M-29 | `BC_constraint_sum_derived` (F10) | 49（CPC_patent_incidence=25;assignee_patent_incidence=24） | C_i=Σ_j c_ij（BC18 式 8 加總），標記為衍生量，非 BC18 方程式；或選擇刪除。 | 分析慣例 | 採用定義 | 現有程式碼 |
| M-30 | `BC_efficiency_derived` (F10) | 49（CPC_patent_incidence=25;assignee_patent_incidence=24） | ES/\|Γ(i)\|，標記為衍生量（一模類比 Borgatti97 p.4）；或選擇刪除。 | 分析慣例 | 採用定義 | 現有程式碼 |
| M-31 | `effective_size_binary` (F01) | 48（CPC_group_projection=24;CPC_subclass_projection=24） | 孤立點改為 null 並加 is_isolate 旗標（原式在 n=0 為 0/0；與 Q、JS7、networkx 一致）；替代方案為原生的 0。 | 來源明載 + 分析慣例 | 採用定義 | 現有程式碼（極小修改） |
| M-32 | `JS_seven_fractional_O1` (NOT_IN_REGISTRY) | 24（CPC_subclass_projection=24） | JS26 式 4 的加權七項分解，權重依另一位代理人負責的 CPC 分數規則；需先在登錄表新增列。 | 來源明載 | 採用定義 | 現有程式碼 |

## C 建議排除或需補來源

沒有可驗證來源、來源本身矛盾，或在本資料層不適用。

| 編號 | 方法 | 影響列數（依層） | 建議定義（摘要） | 依據類型 | 建議動作 | 執行準備 |
|---|---|---|---|---|---|---|
| M-33 | `assortative_mixing` (F12) | 125（CPC_group_projection=25;CPC_patent_incidence=25;CPC_subclass_projection=25;assignee_patent_incidence=25;assignee_projection=25） | 需補 Newman 2002/2003；補來源後建議整體層級度數同配係數，僅一模層。 | 需補來源 | 需補來源 | 新外掛（小） |
| M-34 | `structural_equivalence` (F12) | 125（CPC_group_projection=25;CPC_patent_incidence=25;CPC_subclass_projection=25;assignee_patent_incidence=25;assignee_projection=25） | 結構對等是配對關係，任何本地來源都沒有節點層級統計量，建議排除。 | 無 | 排除（無來源） | — |
| M-35 | `row_stochastic_membership` (F11) | 123（CPC_group_projection=25;CPC_patent_incidence=25;CPC_subclass_projection=25;assignee_patent_incidence=24;assignee_projection=24） | B 的列正規化本身是輸入物件（Overlap26 p.2），不是節點量測；建議以 X5 實體化，不登錄為方法。 | 來源明載 | 此層不適用 | — |
| M-36 | `MaxBlock_extension` (F07) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | 需補 Xu et al. 2019 (Inf. Sci. 505:100–126)；引用已在 Lin 2022 綜述 p.14 確認，原文不在硬碟。 | 需補來源 | 需補來源 | 新外掛（大） |
| M-37 | `MaxD_source_algorithm2` (F07) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | 演算法 2 已在 Lou13 p.6 找到；但在不相交分割下 MC 即跨邊數，AL2 只是較不精確地優化同一目標，且 2^l 次最大流不可行，建議不跑。 | 來源明載 | 此層不適用 | 新外掛（大） |
| M-38 | `SHII` (F08) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | He16 的評估指標（需擴散模擬）；文字定義上限 1，但表 3 出現 5.384，定義矛盾，建議排除。 | 無 (source ambiguous) | 排除（無來源） | — |
| M-39 | `alternative_two_step_brokers` (F04) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | BCON26 只在 Q=平均 1/c_ij 中使用競爭者數，未定義任何 ego 層級統計，建議排除。 | 無 | 排除（無來源） | — |
| M-40 | `community_partition_sensitivity` (F08) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | 這是對其他方法的穩健性分析，不是節點量測；應放到比較階段，而非方法登錄。 | 無 | 排除（無來源） | — |
| M-41 | `global_betweenness_approximate` (F06) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | 僅 CPC_group 需要；需補 Brandes & Pich 2007 或 Riondato & Kornaropoulos 2016；其他層精確值可行，近似無意義。 | 需補來源 | 需補來源 | 新外掛（中） |
| M-42 | `second_type_constraint` (F03) | 75（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=25） | 所有本地來源與程式碼皆找不到定義，建議排除，除非研究者指出出處。 | 無 | 排除（無來源） | — |
| M-43 | `alternative_shortest_paths` (F06) | 74（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=24） | 無來源也無統計量定義，建議排除。 | 無 | 排除（無來源） | — |
| M-44 | `hierarchy` (F01) | 74（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=24） | 主要來源 Burt 1992 p.71 不在硬碟（本地檔為純影像掃描）；Lin 2022 綜述 p.4 式 3 與 metrics_v2 完全一致，可作次要依據；N≤1 或 C=0 為 null。 | 需補來源 (secondary anchor available) | 需補來源 | 現有程式碼 |
| M-45 | `node_removal_connectivity` (F06) | 74（CPC_group_projection=25;CPC_subclass_projection=25;assignee_projection=24） | 原生統計量為『移除後新斷開的存活配對數』，定義清楚但無來源；可補 Borgatti 2006，或直接接受為分析慣例。 | 需補來源 (native candidate exists) | 需補來源 | 現有程式碼 |
| M-46 | `BC_constraint_weighted` (F10) | 50（CPC_patent_incidence=25;assignee_patent_incidence=25） | 關聯層為二元，wt=1，式 10 等於式 8；不適用。 | 來源明載 | 此層不適用 | — |
| M-47 | `BC_redundancy_weighted` (F10) | 50（CPC_patent_incidence=25;assignee_patent_incidence=25） | 關聯層為二元，wt=1，式 9 等於式 6；不適用（除非另定 1/團隊規模 權重，屬權重代理人的議題）。 | 來源明載 | 此層不適用 | — |
| M-48 | `MULTI_METHOD` (NOT_IN_REGISTRY) | 0（—） | 不是方法，是 5 個 FUTURE 子群（AI、決策、AI×決策等）；先定義子群，再套用本表定義。 | 無 | 此層不適用 | — |

## 影響列數前 10 名

| 編號 | 方法 | 列數 | 建議 |
|---|---|---|---|
| M-08 | `attribute_augmented_ties` | 125 | 採用定義：只在每個 ego 網內，對未相連的 alter 配對加入 β=Σ B(x,j)B(y,j) 的連結，再算 Burt 有效規模與限制度；現有程式碼是全域加邊，會改變 alter 集合，必須改寫。 |
| M-09 | `fractional_overlapping_roles` | 125 | 採用定義：Overlap26 式 5 的 Gould–Fernandez 五種角色；無向資料雙向計數（PIRA 表 11 守門者=代表者佐證）；僅一模層。 |
| M-33 | `assortative_mixing` | 125 | 需補來源：需補 Newman 2002/2003；補來源後建議整體層級度數同配係數，僅一模層。 |
| M-34 | `structural_equivalence` | 125 | 排除（無來源）：結構對等是配對關係，任何本地來源都沒有節點層級統計量，建議排除。 |
| M-10 | `knowledge_heterogeneity` | 124 | 採用定義：受讓人自身 CPC 次類分布的 Blau 指數 1−ΣB²；只適用受讓人層，CPC 層恆為 0 故不適用。 |
| M-11 | `alter_composition` | 123 | 採用定義：M=AB；關聯層依 Overlap26 p.8 的二模解讀（A=焦點×對側、B=對側×類別）。 |
| M-12 | `alter_heterogeneity` | 123 | 採用定義：H=1−Σp²，p 為 AB 列正規化；孤立點或鄰居缺 B 列時為 null。 |
| M-35 | `row_stochastic_membership` | 123 | 此層不適用：B 的列正規化本身是輸入物件（Overlap26 p.2），不是節點量測；建議以 X5 實體化，不登錄為方法。 |
| M-13 | `density` | 122 | 採用定義：改為整體網路層級：一模 2m/(n(n−1))、二模 m/(n⊤n⊥)；節點層級 ego 密度等同群聚係數，不重複登錄。 |
| M-14 | `strength` | 122 | 採用定義：s(v)=Σ z_vj，z=共同專利數（計數權重）；本地無原始文獻（Barrat 2004 未在硬碟），屬分析慣例。 |

## 無法驗證頁碼或來源有疑慮的項目

1. **hierarchy**：Burt (1992) 書 p.71 不在硬碟。`Downloads/Burt (1992) - ...pdf`（sha 2d262a8f）是 34 頁純影像掃描，無文字層；`Structural_holes_The_social_structure_of.pdf` 只是 1996 年一頁書訊。只能以 Lin et al. 2022 綜述 PDF p.4 式 (3) 作為次要依據。
2. **Borgatti 1997**：式 (1)–(3) 在 PDF 中是圖片，本次只能驗證周邊文字（p.2「summation over j…」、p.3–4 範例與 p.4 簡化式）；方程式本身依先前 P4 Lane C 的渲染結果。
3. **Opsahl**：本地檔 R07_opsahl_2013.pdf 是 2011-05-06 草稿；登錄表引用的是期刊版（Social Networks 35(2), 2013）頁碼 pp.9–10 / p.7，與草稿頁碼（局部 p.10、全域 p.8）不同，期刊版不在硬碟。
4. **Lou & Tang 2013**：PDF 顯示為 WWW 2013，但 `SOURCE_LITERATURE_INVENTORY_20261204.csv` 記為 KDD 2013（文獻清單錯誤，旁支發現）。
5. **R05_newman_2001.pdf 標錯**：內容是 "Instabilities in Granular Flows"，不是 Newman 2001。因此 assortative_mixing 沒有可用的本地來源。
6. **Latapy**：本地檔是 arXiv cond-mat/0611631v1（2006），不是 2008 期刊版；頁碼以 arXiv 版為準。
7. **無本地原文**（只能以引用驗證或完全無來源）：MaxBlock（Xu et al. 2019，引用已在 Lin 2022 p.14 確認）、Brandes & Pich 2007、Newman 2002/2003、Barrat et al. 2004、Borgatti 2006、second_type_constraint（完全找不到）。

## 研究者核可方式

在 CSV 每列加上 APPROVE / MODIFY（寫明選哪個替代方案）/ REJECT 即可；X1–X6 共用慣例請先核可，因為 B 組多數列依賴它們。
