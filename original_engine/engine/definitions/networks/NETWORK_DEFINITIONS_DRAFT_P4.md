# P4 數學定義表（網絡 / 權重 / 資料 半部）— 草稿，供研究者逐列核准

日期：2026-12-09｜性質：**草稿與建議，不是決定**。沒有建圖、沒有改 registry/queue/plugin/config、沒有碰 supervisor/schtasks/git/網路。唯一的「計算」是以唯讀方式統計 queue 快照的列數。

機器可讀版：`NETWORK_DEFINITIONS_DRAFT_P4.csv`（22 列 × 19 欄；由 `scripts\build_network_definitions_csv.py` 產生）。CSV 有每列完整的「已凍結 / 未凍結」、依據原文、替代方案與後果；本文是摘要。

縮寫：`S` = `offline_supervisor_20261208`；`R` = `revision_20261203`；`01` = `R\01_FINAL_MEASUREMENT_CONTRACT.md`（sha256 `88efd290…82b3`）；`V2` = `FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json`（`24a74f56…5a85`）；`AC` = `S\docs\NETWORK_ARTIFACT_CONTRACT_V1.md`（`ac0377a3…`）；`QP` = `QUALITY_POLICY_FROZEN_V1.json`（`38507263…fa71`）。

依據類別：
- **FROZEN_TEXT_IMPLIES**：凍結文件的文字推得出。
- **SOURCE_STATED**：原始文獻或官方字典明寫。
- **ANALYST_CONVENTION**：分析者的慣例，直說。
- **NEEDS_OFFICIAL_EVIDENCE**：需要官方證據。本表沒有任何一列的建議依賴此類。

列數來源：`S\evidence\UPDATED_RUN_QUEUE_OFFLINE_20261209T010352114408Z_12997.csv`。12,997 列中 NOT_APPLICABLE 1,975 列，適用 11,022 列；已完成 1,347 列（accepted 1,072 + reuse 275），阻塞 9,675 列。

---

## 0. 一覽表

| id | 主題 | 問題（一句） | 建議 | 依據 | 取捨 | 核准後解鎖 | 工作類型 |
|---|---|---|---|---|---|---|---|
| D-00 | FRAME | 比較單位、主比較窗口與層 | (layer, window) 為單位，同一 ALL_UTILITY cohort；主比較 = 10 個年度窗；其餘 15 窗為敏感度；每層一個主變體 | ANALYST_CONVENTION + FROZEN_TEXT_IMPLIES | 偏 rigor | 主比較 4,357 列（N-04 後 3,907） | CONFIG |
| N-01 | INVENTOR | 是否以修正案接受 inventor 檔為 release 2026-04-14（PROBABLE） | **A 接受 + 並行 B 確認** | FROZEN_TEXT_IMPLIES（V2 release、QP） | **以 rigor 換 coverage** | 3,375 可建圖（N-04 後 2,250） | 建圖 + plugin |
| N-02 | INVENTOR | node unit = inventor_id？ | 是；retrospective；去重 | SOURCE_STATED（官方字典） | 無 | 隨 N-01 | CONFIG |
| N-03 | WEIGHT | inventor fractional = Σ1/(s−1)？ | 是 | FROZEN_TEXT_IMPLIES（01 §2） | 無 | 25 | 建圖欄位 |
| N-04 | DOMAIN | inventor 層的方法適用性是否對齊 assignee/CPC | 1,125 列改 NOT_APPLICABLE | FROZEN_TEXT_IMPLIES（01 §2） | 無 | 0 個計算；阻塞 −1,125 | CONFIG |
| N-05 | CITATION | 主層 R1 還是 R2 | **R1 主**；R2 為命名變體 | FROZEN_TEXT_IMPLIES（弱，pilot 命名） | **以 coverage 換 rigor** | 1,474（連同 N-06..N-09） | 建圖 |
| N-06 | CITATION | 多年窗 R1a 還是 R1b | R1a | FROZEN_TEXT_IMPLIES | 無 | 885 | 建圖參數 |
| N-07 | CITATION | 時間序變體 | exclude_negative_keep_unknown（R1 下 = known≥0） | FROZEN_TEXT_IMPLIES | 無 | 隨 N-05 | CONFIG |
| N-08 | CITATION | 窗口 as-of 日期 | 窗口結束日 | ANALYST_CONVENTION | 無 | 隨 N-05 | CONFIG |
| N-09 | CITATION | arc_count 與自環 | 原始列數；binary = 唯一 ordered pair；無自環 | FROZEN_TEXT_IMPLIES（AC §2） | 無 | 約 100 | CONFIG |
| N-10 | CITATION | R2 變體的 cited 資格 | 只取 grant index 內的 granted 專利 | FROZEN_TEXT_IMPLIES（01 §2） | 無 | 0（變體） | 變體建圖時 |
| N-11 | CITATION | 無向方法在 citation 上怎麼對稱化 | 只宣告一種：S = A + Aᵀ | FROZEN_TEXT_IMPLIES（須宣告）+ ANALYST_CONVENTION | **以 rigor 換 coverage** | ≤1,224 | 新 plugin |
| N-12 | WEIGHT | 加權一模方法的主權重 | count（shared_patent_count）；fractional 只作變體 | FROZEN_TEXT_IMPLIES + ANALYST_CONVENTION | 無 | RSH_weighted@CPC 50（其餘需方法表） | CONFIG |
| N-13 | WEIGHT | tie_concentration 權重（RQ1） | 主列綁 count；assignee 另登 fractional 變體 | ANALYST_CONVENTION | 無 | assignee 24；CPC 49 需 plugin | CONFIG / plugin |
| N-14 | WEIGHT | CPC fractional 規則（RQ3） | Q2-A Σ1/(s_p−1) | FROZEN_TEXT_IMPLIES | 無（變體） | 24（+24 JS7 fractional）；group 25 需資源 | 資料物化 |
| N-15 | AUTHORISATION | ISH/RSH/ego_betw/JS7 是否擴到 CPC（RQ4） | 授權 CPC_subclass，只作拓樸詮釋；group 跟隨資源決定 | SOURCE_STATED（ISH）+ ANALYST_CONVENTION | **以 rigor 換 coverage** | 99 | addendum + plugin |
| N-16 | INCIDENCE | 是否建 BC18/Opsahl two-mode plugin（RQ5） | 兩層都做，assignee 先 | FROZEN_TEXT_IMPLIES（01 §2） | 無 | assignee 97 + CPC 100 | 新 plugin |
| N-17 | INCIDENCE | CPC incidence 的 focal mode（RQ7） | CPC 符號側，只作拓樸詮釋 | SOURCE_STATED（BC18 p.17）+ FROZEN_TEXT_IMPLIES | 輕度以 rigor 換 coverage | 隨 N-16（CPC 100） | — |
| N-18 | INCIDENCE | BC weighted 的 incidence 權重（RQ6） | NOT_APPLICABLE | SOURCE_STATED（BC18 p.17） | 無 | 0；阻塞 −100 | CONFIG |
| N-19 | DOMAIN | Overlap26 系的成員矩陣 B（RQ8） | assignee 兩層用 CPC subclass 份額；CPC 三層 NA | ANALYST_CONVENTION + SOURCE_STATED | **以 rigor 換 coverage** | 194；CPC 325 改 NA | 資料物化 + plugin |
| N-20 | INCIDENCE | 非原生方法在 incidence 上（RQ9） | 450 列 NA；degree 50 列取 NODES.degree | FROZEN_TEXT_IMPLIES（AC §2） | 無 | 50；NA 450 | CONFIG |
| N-21 | DOMAIN | CPC 層用 current 還是 at-issue | 確認 current；at-issue 只作未來變體 | FROZEN_TEXT_IMPLIES（V2） | 無 | 0（確認既有 518 列） | CONFIG |

建議的核准順序：
1. 先核准純 CONFIG、無爭議的項目：D-00、N-04、N-18、N-20、N-21、N-12。
2. 再核准 citation 一組：N-05 → N-06..N-09 → N-11。
3. 再核准權重與授權：N-13、N-14、N-15。
4. 再核准 incidence：N-16、N-17、N-19。
5. 最後核准 N-01/N-02/N-03。這一組需要研究者明確接受「推翻事前停止條件」。

---

## 1. D-00 比較框架

**研究設計**：「每個方法在同一資料上跑一次，再比較輸出」。01 §1 已凍結這個目標：

> "The benchmark asks whether different measures, calculated on the same declared patent-derived network, rank the same nodes and capture the same network feature."

**已凍結的部分**
- 每窗 = ALL_UTILITY 專利集合，並重算指紋（AC §1）。
- 窗口共 25 個（V2 `time_and_leakage.windows`）。
- 各方法的合法網絡域由 registry 決定（V2 `method_contract`）。
- 比較指標包括 validity mask、Pearson/Spearman、top-k、degree 分層（01 §5.1–5.2）。
- 事前主分析必須與探索變體分開（01 §5.4）。但沒有任何文件指定哪些窗口是主比較。

**建議**
1. **比較單位 = (network_layer, window_id)。**
   - 每個方法只在其合法的原生層上跑一次。
   - 方法間比較只在同一 (layer, window) 內、共同 eligible-node 集上進行。各方法的 validity mask 另外報告。
2. **跨層只做兩組同節點集對照**（native vs projection）：
   - `assignee_patent_incidence` ↔ `assignee_projection`：pooled 皆 215,981 節點。
   - `CPC_patent_incidence` ↔ `CPC_group_projection`：pooled 皆 226,433 節點。
   - assignee、CPC、citation、inventor 之間只比較「方法一致性的型態」，不做節點對節點的比較。
3. **主比較 = 10 個年度窗**；rolling3、rolling5、pooled 為時間聚合敏感度。理由：
   - 年度窗互不重疊。
   - 年度窗的圖最小，CPC_group 在資源上可行。
   - citation 的 N-06 在年度窗沒有影響（R1b/R1a = 1.0）。
4. **每層一個主變體。**
   - 主變體：binary core；加權方法用 count；citation 用 R1 + excl-neg。
   - fractional、R2、raw、at-issue 都是命名變體，不進主比較。

**隱含列數**

| 窗口類型 | 適用列 | 已完成 | 角色 |
|---|---:|---:|---|
| year（10 窗，含舊標籤 2016） | 4,357 | 552（assignee 319、CPC_subclass 184、CPC_group 49） | **主比較** |
| rolling3（8 窗） | 3,552 | 424 | 敏感度 |
| rolling5（6 窗） | 2,664 | 318 | 敏感度 |
| pooled（1 窗） | 444 | 53 | 敏感度 |
| FUTURE 子群（2016–2025） | 5 | 0 | 交方法表 |

各層年度主比較列：

| 層 | 列數 |
|---|---:|
| assignee_projection | 651 |
| CPC_subclass_projection | 677 |
| CPC_group_projection | 678 |
| CPC_patent_incidence | 210 |
| assignee_patent_incidence | 202 |
| citation_directed | 589 |
| inventor_projection | 760（N-04 後 690） |
| inventor_patent_incidence | 590（N-04 後 210） |

**替代方案**
- **25 窗全部為主**：rolling 窗彼此重疊（rolling3 相鄰窗共用 2/3 年份），會把重複資料當成穩定性證據。
- **只用 pooled**：每層只有 1 個複本，無法看年度穩定性；而且是最重的圖（CPC_group 40,529,143 邊；citation R1 9,121,968 arcs）。
- **用 rolling5**：6 個窗彼此重疊 4/5 年份。

---

## 2. INVENTOR（N-01 – N-04）

**N-01 release 身分（3,375 列）**

建議：**選項 A（修正案接受，標 PROBABLE + retrospective），並同時進行選項 B（向 USPTO 索取 per-file checksum 與該 release 字典）作事後確認；若 B 的結果不符，整層撤回。**

理由：
- V2 的 `release` 欄已把整個 benchmark 綁在 2026-04-14 / 2025-12-31。
- QP 的 `source_binding` 原文："Per-file product/cutoff URLs and accepted existing SHA/CRC receipts; no shared opaque release ID is assumed." inventor 檔與其他 12 個 granted 檔的綁定等級相同。
- inventor 檔還多一項官方 release 專屬的內容指紋：本機 gender_code NULL 為 0，前一 release 為 44,897。
- 在 D-00 框架下 inventor 自成一層，身分風險不會擴散到其他層。

**明示取捨**：這個建議推翻 ODP handoff 事前登錄的停止條件："The download lacks a product/version identity or release-specific dictionary: keep the data gate BLOCKED." 這是**以 rigor 換 coverage**，必須由研究者親自簽署。

替代方案：
- 只走 B：等待時間未知。
- C：維持 BLOCKED，比較中的行動者層只剩 assignee。

工作量：
- 新建 2 層 × 25 窗的網絡。
- inventor 層的 plugin 登錄。
- 資源 preflight：pooled 有 9,779,795 筆去重 incidence、2,090,772 個 inventor、最大 team size 133。投影規模尚未量測。

**N-02 node unit**

建議 = `inventor_id`。官方字典原文："unique inventor id generated by the disambiguation algorithm"（PVGPATDIS 字典，表 g_inventor_disambiguated）。其餘規定：
- 25 窗全部使用同一檔案。
- 標為 retrospective。
- 精確重複的 (patent, inventor_id) 去重並另計；P3 實測有 778 列重複。

**N-03 inventor fractional**

建議 = Σ_p 1/(s_p−1)，s_p = 該專利上 distinct inventor_id 的數目。依據是 01 §2 對 "s distinct entities" 的通用規則。影響 constraint_fractional@inventor_projection 共 25 列。

**N-04（新發現）方法適用性不一致**

queue 對 inventor 層的設定與 assignee、CPC 不同：
- BC18 的 7 個二模方法被排在 `inventor_projection`（175 列）。
- 38 個一模方法被排在 `inventor_patent_incidence`（950 列）。
- 同樣的方法×層組合在 assignee 與 CPC 的對應層並不在 queue 中。

建議：把這 1,125 列改為 NOT_APPLICABLE。每個方法仍在正確的層各跑一次。依據是 01 §2："native two-mode scores are not substituted with projected scores." 改完後 inventor 適用列由 3,375 降為 2,250。

---

## 3. CITATION（N-05 – N-11）

**N-05 主層：建議 R1 internal-window；R2 historical-targets 另建為命名變體，不進 queue。**

理由：
- R1 的節點集就是窗口 ALL_UTILITY cohort，與其他各層是同一份專利，可以重算指紋。
- R2 會加入非 cohort 的目標節點，這些節點的出弧沒有載入，分數因邊界被截斷。

依據（弱）：pilot README 的原文 "The separate `internal_2016_primary` boundary requires both endpoints in the 2016 universe."，以及 registry 的 unblock_requirement。這些都不是凍結合約本文。

**明示取捨（以 coverage 換 rigor）**：R1 的年度窗極稀疏。year_2016 只有 10,580 arcs，303,049 個節點中有 289,367 個是 isolate（95.5%），多數節點分數為 undefined。

R2 的對照數字：
- year_2016：5,624,467 arcs、2,139,876 節點。
- pooled：62,848,440 arcs。
- P3 量測 peak RSS 9.54 GB，超過 6 GB 上限，必須分區建構。

若 R1、R2 都進 queue，citation 列會由 1,474 變成 2,948，違反「每個方法跑一次」。

**N-06 多年窗：建議 R1a，即兩端都在窗口 cohort。**
- 若改用 R1b（兩端同一 grant year），pooled 只剩 1.35% 的列（122,848 vs 9,125,995），rolling3 剩 8.5%–11.1%，rolling5 剩 3.6%–4.5%。
- 年度窗兩者相同。

**N-07 時間序：建議 exclude_negative_keep_unknown 為主圖，raw 另存。**
- 依據：01 §2 "A later citation cannot be used as a feature known at an earlier as-of date."
- R1 下影響極小：2016 少 1 arc，pooled 少 69 arcs。
- R1 下此選項與 known≥0 相同。

**N-08 as-of：建議用窗口結束日。**
- 這是 ANALYST_CONVENTION，與 V2 "Grant year only." 一致。
- 若改用每節點自身的 grant date，每個 ego 會看到不同的圖，破壞「每窗一張圖」的比較單位。

**N-09：確認以下規定。**
- arc_count = 原始列數；binary 圖 = 唯一 ordered pair；無自環（AC §2）。
- R1 pooled 的重複列為 4,027，占 0.044%。

**N-10（只影響 R2 變體）：cited 端只取 grant index 內的 granted 專利。**
- 依據：01 §2 "Citing grant → cited grant"。
- 若改取所有非空 id，pooled 多 3,020,161 列。

**N-11（新發現）對稱化：建議只宣告一種轉換，S = A + Aᵀ；binary 方法取 S>0。**
- 適用範圍：49 個方法、1,224 列。這些方法的原生公式是無向的，但被排在 citation_directed。
- 01 §4 要求："declare the exact symmetrization, if any. Do not apply an undirected formula without a stated transformation."
- 選 A + Aᵀ，是因為已驗證的 directed constraint native（`native_eb20_directed_constraint`，`5e3020fa…`）用的就是這個轉換。
- 個別方法是否允許此轉換，由方法表逐一確認。
- 這一項**以 rigor 換 coverage**：對稱化會丟失方向。但若不轉換，citation 層只剩 1 個方法加上 Gould–Fernandez 系，層內無從比較。
- Gould–Fernandez 系 9 個方法（225 列）需要角色分組，交方法表處理。

---

## 4. WEIGHT（N-12 – N-14）

**N-12 主權重：建議所有投影層的加權方法一律以 count（shared_patent_count）為主權重；fractional 只作另立 method id 的變體。**

依據：
- AC §2："`strength_count` ... (sum of `shared_patent_count` ...)"
- CPC 的 EDGES 只有 count。
- P3 已接受的 constraint_count 與 JS7 count 都用 count。

影響列數：
- effective_size_weighted 73、RSH_weighted@CPC 50、strength 72，共 195。
- 其中 RSH_weighted@CPC 的 50 列在此項核准後即可推進。
- ES_weighted 與 strength 還需要方法表的項目（Eq.1 或 1b；strength 的錨點）。

已量測的後果：
- assignee 層 tie concentration，count 與 fractional 比較：
  - 2017：10.93% 節點不同，ρ 0.99901。
  - pooled：13.11% 節點不同，ρ 0.99848。

**N-13 tie_concentration_effect（RQ1，73 列）**
- 主列綁 `__count`。
- assignee 另以新的 method id 登錄 `__fractional` 變體。
- binary 版禁用，因為它等於 inverse_degree_effect。
- 依據：此項必須與它所分解的 count 加權 constraint 使用同一個 p_ij（ANALYST_CONVENTION）。EB20 對權重中立。
- 若改用 fractional，CPC_subclass 2017 有 98.95% 節點不同，Spearman 0.964。
- 解鎖：assignee 24 列只需綁定；CPC 49 列需要 layer-aware plugin 與 oracle。

**N-14 CPC fractional（RQ3，49 列）**
- 建議 Q2-A：Σ_p 1/(s_p−1)，s_p = 該層級 distinct current-CPC 符號數。
- 依據：V2 projection 的通用句 "Binary, raw co-occurrence count, and fractional 1/(s−1) edge weights are separate graph variants"。
- 反向文字見 CSV：registry 的 scope 只列 assignee；01 §7、§9 稱此項未完成。
- 已量測（CPC_subclass 2017）：與 count 比 Spearman 0.9657；664 個節點全部不同；top-5% 重疊 26/33。
- 替代方案：
  - D：標 NOT_APPLICABLE。
  - B 或 C：沒有來源。
- 需要每個 CPC 窗物化 hash-bound 的 fractional_weight。

---

## 5. AUTHORISATION（N-15）

**建議：授權 ISH、RSH、ego_betweenness、JS7 count 在 CPC_subclass 上執行（99 列），scope 寫明「分類共現拓樸，不是行動者 brokerage」。**

- CPC_group 的 100 列跟隨 CPC_group 資源上限的決定；JS7 在 CPC_group 上維持 BLOCKED_RESOURCE。
- 理由：讓 CPC 層與 assignee 層有相同的方法集。
- 依據：
  - ISH：Yu17 原文把方法用在電網拓樸上（原文引自 register，本輪未重開 PDF）。
  - 其餘三個方法：原文未禁止也未允許，屬 ANALYST_CONVENTION。這是**以 rigor 換 coverage**。

---

## 6. INCIDENCE 與 DOMAIN（N-16 – N-21）

**N-16（RQ5）：為 BC18 與 Opsahl 建 two-mode plugin，兩個 incidence 層都做，assignee 先行。**
- 這是 D-00 第 (2) 項同節點對照的前提。
- binary native 共 197 列：assignee 97 + CPC 100。
- oracle 已 PASS，最大誤差 ≤ 8.9e-16。
- derived 版本交方法表；weighted 版本見 N-18。

**N-17（RQ7）：CPC incidence 以 CPC 符號側為 focal。**
- BC18 p.17 原文（本輪已於 bc18.txt 核對）："Since any measure on two-mode networks must conceivably work from the perspective of either node class"。
- 這樣 native 分數會與 CPC_group_projection 落在同一節點集。
- 若改以專利為 focal，約 3.25M 個專利與任何其他層都沒有共同節點。

**N-18（RQ6）：BC weighted 版本標 NOT_APPLICABLE（100 列）。**
- BC18 p.17："Our definition of two-mode redundancy and constraint ... assumes the absence of tie weights"。
- incidence receipt 的 weights 為 []。

**N-19（RQ8，519 列）：成員矩陣 B。**
- assignee 兩層的類別 = current CPC subclass，以 row-normalised 份額表示（ANALYST_CONVENTION，**以 rigor 換 coverage**）。
- CPC 三層標 NA，因為類別就是節點本身。
- 結果：解鎖 194 列，325 列改 NA。
- 方法依據：Overlap26 p.81 "equally applicable to ... two-mode networks without any real modifications"。

**N-20（RQ9，500 列）**
- 450 列標 NA，strength 也在其中（AC 定義 incidence 的 strength = 0）。
- degree 的 50 列直接取 NODES.degree（每個節點的專利數），只作控制量。

**N-21（新項）：確認 current CPC 為主版本，at-issue 只作未來變體。**
- 依據：V2 AI 規則與 temporal_scope；所有 CPC receipt 的 cpc_variant = current。
- 已有 518 列以 current 接受。

---

## 7. 無法核實或未量測的項目

1. 以下 PDF 原文**本輪沒有重開**，引文取自 lane C register：EB20 p.51、Yu17 p.321、Burt15、EB05、USPTO release notes。已在本輪親自核對的只有：BC18（bc18.txt）、Overlap26（overlap26.txt）、PVGPATDIS 字典摘錄，以及 01、V2、QP、AC、NETWORK_CONSTRUCTION_PROTOCOL、ODP handoff、citation README。
2. 以下數值**未量測**：
   - R1 中互引弧的數量（N-11 的替代方案 A∨Aᵀ）。
   - inventor 投影的規模與 RSS。
   - 以專利為 focal 的資源需求。
   - at-issue CPC 資料是否可得。
3. N-04 與 N-11 是本輪從 queue 快照與 01 §4 新發現的缺口，兩份 register 都沒有處理；需要研究者或方法表確認原因（可能是 queue 生成時的設定）。
4. N-01 的建議與事前登錄的停止條件衝突，本表**不能**代替研究者決定。
5. 方法側的參數，例如 ES weighted 的 Eq.1 或 1b、RSH 的輸出形式、derived BC、Gould–Fernandez 的角色分組、FUTURE 子群，屬於另一半定義表；本表只列出依賴關係。

## 8. 檔案

| 路徑（`S\p4_definitions\networks\` 下） | 說明 |
|---|---|
| `NETWORK_DEFINITIONS_DRAFT_P4.csv` | 22 列 × 19 欄（UTF-8 BOM） |
| `NETWORK_DEFINITIONS_DRAFT_P4.md` | 本文 |
| `scripts\build_network_definitions_csv.py` | 產生 CSV。不讀任何輸入；所有數字都抄自 register 與 queue 快照 |
