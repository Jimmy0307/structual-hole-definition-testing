# P4 研究者決策紀錄（逐字，append-only）

來源：研究者於 2026-12-09 在對話中的問答回覆（不是代理推論）。每一輪以時間標記分節；後續只追加、不修改。
實作前提：每項決定在建 addendum／plugin 時，須建立 hash-bound 參數收據，並通過 oracle、domain、resource preflight 後才交由 Offline Supervisor 執行。

## 第 1 輪（2026-12-09，純參數題）

### R1-Q1 SHCE 家族（SHCE_longer_distance、SHCE_dmax2_scenarios、bonding/bridging utility、cost_gamma_delta；約 371 列）
> 採用選項 1 作為 GH20 文獻基準，但保留原 Registry 的 dmax=2 情境為獨立 sensitivity lane，不覆寫原方法 ID。六組參數需分別保存 parameter hash、適用 Queue cell 與執行收據；不得將多組設定混算為同一格。所有 dmax=10 計算須先通過 bounded resource pilot，才允許全量執行。

（選項 1 = GH20 實證設定：dmax=10、δ=0.9、η∈{0,0.5}、b=equal，γ 取 0/0.5/1。）

### R1-Q2 社群分割方法（HIS、MaxD_objective_restricted、HAM；約 225 列）
> 採用 method-specific community policy，不強制三個方法共享同一種分割機制。1. HIS：採 Louvain resolution=1.0、固定 seed，作為 analyst-defined primary benchmark partition。保存 partition、seed、algorithm version、community membership 與 SHA-256。原論文社群定義與本研究 Louvain 基準要明確區分。2. MaxD_objective_restricted：可以使用上述 Louvain 的 non-overlapping partition，但維持既有 restricted Eq.7 evaluator 的合法範圍與指定 deletion set。不得將此結果宣告為完整 MaxD、top-k optimizer 或 Algorithm 2 reproduction。缺少必要 deletion set 時保持 BLOCKED。3. HAM：必須保留原生 Harmonic Modularity optimization、SH spanner detection，以及其後的 K-means clustering。使用固定 random seed、k-means++；m=2 僅作合法情境的基準或 sensitivity setting，不強迫所有網絡固定兩個社群。m、top-k、初始化與收斂條件須有明確、可追溯的契約。HAM 原生流程未完成驗證前保持 BLOCKED。4. Disconnected graphs：記錄 component、isolates、可用社群數與方法定義域。必要時逐 component 執行，但不得改變原生數學語意。5. 原 assignee pilot 的 9 種 partition scenarios 全部保留為獨立 sensitivity lane，不覆寫，也不將多情境結果合併計為單一 Queue cell。6. 所有新增參數與 partition 必須分別建立 hash-bound receipts，通過 oracle、domain 和 resource preflight 後才允許 Offline Supervisor 自動執行。目標是最大化合法可執行範圍，同時保留原始方法忠實度。不可為了清除約 225 個 blocker 而改動 native algorithm。

### R1-Q3 walk_discounted_quality（75 列）
> 選擇 Option 1。將 β = 0.5 / ρ(A_full) 凍結為每個 network × window 的 primary analyst-defined setting，而非原論文固定參數。原文的收斂條件以 ego-deleted adjacency matrix 為準，執行前必須驗證 β × ρ(A_minus_ego) < 1。保存 spectral radius 的計算方法、誤差界限、β 值、graph fingerprint 與 parameter hash。ρ(A_full)=0 時不得除以零；不具合法 brokered pairs 的網絡或節點依原生定義處理。不得把不同網絡的 β 正規化視為分數已具備跨網絡直接可比性。0.9 / ρ(A_full) 保留為未來 sensitivity analysis，不計入本次 primary benchmark。75 個 cells 通過數值及資源預檢後，即可交由 Offline Supervisor 執行。

### R1-Q4 shortest_bypass_rho（74 列）
> 選擇 Option 1，固定 rho=0.5 作為 shortest_bypass_rho 的 Primary Benchmark。要求：1. 保持原文 shortest ego-avoiding bypass 公式及 0<rho<1 的定義。2. 所有 network × window 使用相同 rho=0.5，保存 parameter hash。3. 沒有 bypass 時，依原文設定 quality=1。4. 使用 independent shortest-path oracle 驗證數值。5. 保留 rho={0.25,0.5,0.75} 為未來 Sensitivity Analysis，但不擴張本輪 74 個 Queue cells。6. 不將 rho=0.5 宣稱為原論文固定參數；資源及方法 Gate PASS 後交由 Supervisor 執行。不得覆寫歷史 Registry 或改變 Native 公式。

## 第 2 輪（2026-12-09，描述性指標／無來源方法／近似 betweenness／變異歸因）

### R2-Q1 描述性指標（degree、density、strength、clustering_closure、open_triads；約 538 列）
> 選擇 Option 1，採用標準 Ego-level descriptive metrics，作為 Benchmark 的描述性控制變數，不視為獨立 Structural Hole 理論方法。額外限制：1. Degree、Ego density、Strength、Local clustering、Open triads 必須記錄完整數學定義與適用網絡類型。2. 在 simple undirected binary graph 上，Ego density 與 Local clustering 為數學等價的兩個 Registry 欄位；驗算時要求 parity，不可在後續研究中視為兩個獨立構念。3. Degree < 2 時保留 density denominator undefined；clustering 可以另記 NetworkX convention=0，不得混淆 null 與實際零值。4. Strength 僅使用已凍結的原生 edge weight。沒有合法權重的網絡，不得自行使用 shared_patent_count 或將二元權重冒充原生 weighted strength。5. Open triads 明確定義為 ego-centered open wedges，即未相連的鄰居配對數，不與其他 triad census 定義混用。6. Directed、weighted、bipartite 網絡須另行核對適用公式；不能直接複製 undirected binary 的驗證結果。7. 建立 NetworkX independent oracle、邊界情況測試、input fingerprint 與 parameter hash，通過後交由 Offline Supervisor 執行。8. 保留這些 descriptive metrics 在 Registry 的識別，但分析階段需標記為 control variables，不與原生 Structural Hole Measures 混算方法多樣性。不要覆寫既有 Native 公式、Registry 舊收據或歷史 Accepted Results。

### R2-Q2 九個來源不明方法（約 670 列）
> 本輪採取 Source-Aware Deferred Execution Policy，不將全部 9 個方法一律標記為 EXCLUDED_NO_TRACEABLE_SOURCE。1. 目前約 670 個相關 Queue cells 暫不執行，維持 BLOCKED，讓其他已通過 Gate 的合法任務繼續全量運算。2. 對 hierarchy：原始來源為 Burt (1992), Structural Holes, pp. 70–71, Eq. 2.8–2.9。請補齊公式來源、分母與邊界條件，再用獨立 oracle 驗證，不得直接宣告 VALIDATED。3. 對 MaxD_source_algorithm2：原始來源為 Lou & Tang (2013), Mining Structural Hole Spanners Through Information Diffusion in Social Networks, Algorithm 2 (MaxD-AL2)。必須獨立重現原始流程，不得以已驗證的 MaxD_objective_restricted Eq.7 evaluator 冒充完整 Algorithm 2。4. 對其餘 7 個方法，逐一查核既有官方論文、方法登錄表與實作證據。區分 SOURCE_MISSING、FORMULA_AMBIGUOUS、PARAMETER_UNFROZEN、IMPLEMENTATION_INCOMPLETE 和 ORACLE_MISSING，不得混成單一無來源狀態。5. community_partition_sensitivity 若屬於本研究自行設計的敏感度分析，應標記 ANALYST_DEFINED_SENSITIVITY，而不是冒稱原始文獻方法。6. 真正找不到可核實定義的項目，可標記 DEFERRED_NO_VERIFIED_SOURCE，但不得刪除 Registry、歷史證據或 Queue cells。7. 對具有可核實原文的項目，可自主完成公式核對、最小實作、獨立 oracle、domain 和 resource preflight。所有 Gate 通過後才准入 Offline Supervisor。8. 不因這 9 個方法阻塞其餘合法任務。本輪仍以完成全部可執行 Native Benchmark 為優先。9. 最終另外交付 9-method Source Resolution Matrix，逐項列出來源、公式、實作、驗證、剩餘缺口及受影響 Queue cells。不覆寫 Native 公式及歷史收據，不虛增已完成方法數。

### R2-Q3 global_betweenness_approximate（75 列）
> 選擇 Option 1，使用 Brandes–Pich pivot sampling，設定 k=min(1000, n)、固定 seed=42，作為 global_betweenness_approximate 的 Primary Benchmark。附加要求：1. 保留 Exact Betweenness 與 Approximate Betweenness 為不同 method IDs，不得混用或覆寫。2. 固定 canonical node ordering、sampling seed、NetworkX version、graph fingerprint 與 parameter hash。3. Binary graph 採原生 unweighted shortest paths；weighted graph 只有在距離權重語意明確凍結後才允許計算，不能把連結強度直接當成距離。4. 在 exact feasible 的代表性正式網絡上，以相同節點母體與 normalization 比較 MAE、Spearman、Top-k overlap，並記錄各種誤差；驗收標準須事先凍結。5. 對大型 CPC group 先進行 k=100/250/500/1000 的 bounded resource pilot，確認時間與 RAM。1000 是目標設定，不代表可以無條件突破資源 Gate。6. 保存每次抽中的 pivot IDs、sample hash 與執行收據。7. 網絡若有大量 isolates 或 disconnected components，記錄有效 pivot coverage；不得將抽樣造成的零分數直接解釋為無 brokerage opportunity。8. 如抽樣精度不達預先凍結的研究標準，標記 APPROXIMATION_INCONCLUSIVE，不得宣告與 Exact 等價。9. 通過 numerical、accuracy、domain 與 resource gates 後，由 Offline Supervisor 自動執行合法的 Queue cells。本輪不需要進行完整的 k sensitivity sweep，也不改變原始 Freeman/Brandes Exact Betweenness 定義。

### R2-Q4 covariance_variance_attribution（73 列）
> 選擇 Option 1，採用 degree≥2 的 ego、逐 network × window 計算 covariance_variance_attribution。補充以下契約：1. Primary population：degree≥2 且 T1–T7 全部具有有效原生數值的 ego。2. 按 frozen JS7 decomposition 確認 T1–T3、T4–T7 分組及總分加總恆等式，不自行重新定義。3. 分別計算 Var(Dyadic)、Var(Structural)、2Cov(Dyadic, Structural) 與 Total Variance。4. 驗證三項合計等於總變異，允許有明確依據的浮點誤差。5. 若總變異為零，variance share 保留 null，不得除以零。6. 每個 window 記錄全部 ego、degree≥2 ego、有效分析樣本、排除原因與 coverage。7. 不把 covariance 強制分配到其中一組，也不把兩組的變異直接解釋為獨立因果貢獻。8. 本輪採 population variance（ddof=0），統一各 window 的描述性計算契約。9. 保存七個原始 term、兩個 group sum、variance components、graph fingerprint 與 parameter hash。10. 通過 JS7 algebraic identity、independent numerical oracle、resource preflight 後才執行 73 個 cells。本階段是描述性 variance decomposition，不是 causal attribution，也不代表不同 Structural Hole 方法已經數學等價。

## 與代理草稿的衝突處理
- 方法草稿 X1 建議三個社群方法共用同一 Louvain 分割、HAM m=社群數 → 以 R1-Q2 為準（method-specific policy；HAM 保留原生流程，m=2 僅為合法情境基準）。
- 方法草稿 M-13 建議不另登錄 ego density → 以 R2-Q1 為準（兩欄並存、要求 parity、分析時不視為獨立構念）。
- 方法草稿 M-14 建議 strength = shared_patent_count（analyst convention）→ 以 R2-Q1 第 4 點為準（只用已凍結原生權重；無合法權重的網絡不計算 strength）。

## 第 3 輪（2026-12-09，輸出慣例／加權方法／衍生與無源／Opsahl 來源）

### R3-Q1 四個已建方法的輸出慣例（effective_size_binary、exclusive_indicator、global_betweenness_exact、BC_redundancy_binary）
> 選擇 Option 1，採用四項建議輸出慣例。附加要求：1. effective_size_binary：isolates 輸出 null 與 is_isolate=true，保留全部原始節點；如既有 native implementation 對空集合回傳 0，保存原始計算值及另設 analysis_value，不得靜默覆寫。2. exclusive_indicator：保留原始 PQe=count，另輸出 Qe=PQe/P。先核對原始 P、PQe 及其分母母體，P=0 時 Qe=null。兩欄不算兩個方法。3. global_betweenness_exact：同時輸出 raw C_B、normalized C'_B；依 graph direction、完整 node universe、endpoints policy 計算。n<3 的正規化情況需明確定義；不得以 component size 偷換全圖分母。4. BC_redundancy_binary：先與 BC18 Eq.6 原始公式逐項核對，保留 pair-level r_ij 與 ego/alter IDs，不自行建立未獲來源支持的 ego-sum。若來源仍有歧義，僅該方法保持 BLOCKED。5. 所有衍生輸出保留 source_formula_id、native_value、derived_value、undefined_reason、graph_hash 與 code_hash。6. 通過 independent oracle、邊界案例與既有 baseline parity 後，才允許 Offline Supervisor 執行。7. 不因新增輸出欄位而增加 distinct method count，不覆寫已接受的 production results。目標：保留數學原生性，同時讓後續跨方法比較可以區分絕對數量、正規化分數及有效樣本。

### R3-Q2 加權方法（effective_size_weighted 73 列、RSH_weighted on CPC 50 列）
> 選擇 Option 1，但採取 conditional network-weight gate。1. effective_size_weighted：嚴格採用 Borgatti (1997) Eq. 1–3。j 僅對 ego 的直接鄰居求和；p_iq 依 ego 的完整連結強度正規化；m_jq 使用 j 在完整網絡中的最大連結強度，不得改成 ego-induced subgraph 的 row max。2. RSH_weighted：使用 Burt (2015) valued formulation，同時輸出 RSH_raw 與 RSH_normalized = RSH_raw / C(degree,2)。degree<2 時 normalized=null，保留 undefined reason。3. 僅在網絡原生契約明確定義 shared_patent_count 為合法 edge weight 時，才使用 Count 權重。Assignee 的 count 定義不能直接移植到 CPC；CPC 必須有自己的 co-occurrence 與權重來源驗證。4. 不得將 binary graph 的 RSH_weighted 執行收據直接沿用為真正 weighted CPC graph 的驗證結果。5. 完成 weighted edge fingerprint、row-max boundary cases、independent oracle、binary-limit parity、parameter/code hashes 與 bounded resource preflight 後，才允許正式執行。6. 若部分 CPC 權重定義尚未凍結，只阻塞相關 cell，不阻塞其他合法的 weighted methods。7. 保存原始 73 + 50 個 Queue cells 的狀態與識別碼，不因選定公式便全部改為 READY。不覆寫 Native 公式、既有 Accepted Results 或歷史收據。

### R3-Q3 衍生與無源項目（BC_constraint_sum_derived、BC_efficiency_derived、structural_equivalence、assortative_mixing）
> 未取得明確回覆（回傳內容為選單畫面文字，不是選擇）。狀態：PENDING_RESEARCHER，維持 BLOCKED，待再次確認。

### R3-Q4 Opsahl_native_closure 來源
> 選擇 Option 1。接受 2011 preprint 作為 Opsahl_native_closure 的公式來源，保存 PDF SHA-256、版本及公式頁碼。不得宣稱已逐頁核對 2013 正式期刊版。維持原生 two-mode 4-path／6-cycle closure 定義，不得使用 one-mode projection triangle 替代。沿用先前已通過的 exhaustive oracle 驗證；正式網絡、方法與資源 Gate 全部通過後，可交由 Offline Supervisor 執行。日後取得正式期刊 PDF 時再補充來源對照，不覆寫既有收據。

## 第 4 輪（2026-12-09）

### R3-Q3（重問）衍生與無源項目
> 衍生不登錄；SE 延後；assortativity 待補來源 (Recommended)
（= BC_constraint_sum_derived、BC_efficiency_derived 不登錄為方法；structural_equivalence → DEFERRED_NO_VERIFIED_SOURCE；assortative_mixing → BLOCKED 待補 Newman 2002/2003。）

### R4-Q1 比較框架（D-00）
> Option 1.採用 2016–2025 十個年度窗口作為 Primary Comparison；rolling3、rolling5 與 pooled 作為 Sensitivity Analysis，資源及方法 Gate 通過後仍全部執行。比較單位固定為相同 cohort × native network layer × graph variant × window，並使用共同有效節點集合進行配對比較。不同網絡層、不同權重或方向的結果不得直接混算。保留各方法完整原生結果、undefined policy 與 coverage，不強制正規化成同一個 Structural Hole 構念。年度結果作為主要證據；rolling 與 pooled 用於穩健性分析，不把高度重疊的窗口當成獨立年度樣本。不得因 Primary/Sensitivity 分類改變原有 Queue cell ID、方法公式或已接受結果。

### R4-Q2 結構性不適用列（N-04、N-18、N-20）
> 採取 Domain-Aware NOT_APPLICABLE Policy，不直接將全部 1,675 列一律轉為 NOT_APPLICABLE。1. N-04：175 個 inventor projection 上的 BC cells，先核對實際 graph type、direction、weight 和原始公式。Inventor one-mode projection 若符合 BC 的合法輸入條件，應保留可執行資格，不得因來源是二模投影就排除。2. 950 個 inventor incidence 上的 one-mode-only methods：若原始方法明確要求 one-mode graph，且沒有合法 native bipartite formulation，標記 NOT_APPLICABLE_DOMAIN；保留逐列理由與來源證據。3. N-18：100 個 binary incidence 上的 BC-weighted cells，區分 DOMAIN_INCOMPATIBLE 與 EXACT_EQUIVALENCE。權重全部為 1 不構成不適用的充分理由；若方法本身不支援原生二模圖，依 domain 標記 N/A；若合法但與 binary 結果等價，保留等價證明及對應結果，不重複計算。4. N-20：450 個 incidence cells 按 method_id 逐一審核。原生 one-mode 限定的方法可標記 N/A；degree、strength 等若有合法 bipartite 定義，可作為描述性輸出，不能直接排除。已存在的 node-table 指標須保留 provenance 與 derivation mapping。5. 對真正不適用者，使用 NOT_APPLICABLE_DOMAIN；對等價或可衍生結果，使用獨立的 equivalence/derived sidecar，不冒充新的 accepted native execution。6. 保留全部 12,997 個 Queue IDs，不刪除列、不修改公式、不覆寫已接受結果。7. 請輸出逐列 adjudication matrix，包含 method_id、network_layer、graph_domain、decision、reason_code、source_evidence，以及原本和更新後的 Queue 狀態。8. 只有具備明確 domain evidence 的列才解除 BLOCKED；尚有歧義者維持 BLOCKED。完成裁定後，合法 READY 任務可由 Offline Supervisor 自動續跑，不需逐批詢問。

### R4-Q3 CPC 版本（N-21）
> Option 1.確認 `g_cpc_current` 為 Structural Hole Benchmark 的 Primary CPC Classification Definition。1. 沿用目前 518 筆已接受的 CPC 結果，不重算、不覆寫。2. 將 Current CPC 固定為本研究的 retrospective harmonized classification snapshot，記錄官方 release、data cutoff、source SHA、taxonomy version 與 graph fingerprints。3. 年度網絡仍按 2016–2025 grant year 分窗，但 CPC 分類是 Current Snapshot，不得宣稱是各核准年度當時的分類。4. `g_cpc_at_issue` 保留為獨立的 Historical Classification Sensitivity Lane，日後以不同 network variant ID 建構與驗證，不覆蓋 Current CPC。5. 若研究後續分析涉及時間上的技術演化、早期預測或因果推論，必須明確評估 Current CPC 回溯重分類造成的 temporal leakage。6. 26 件缺少 Current CPC 的 utility grants 維持 explicit missingness，不自行改用 At-issue 補標。7. 不更動既有 Queue IDs、Native Methods、Accepted Receipts 或 Frozen Baselines。選定後繼續執行所有合法 READY 任務。

## 第 5 輪（2026-12-09，A 組正式裁定；B 組暫不授權）

> A 組正式裁定如下，授權納入 V3.2：
> - A1：照建議。GH20 六組參數建立獨立 execution IDs，歸屬同一 SHCE family。原五個 ID 與 Queue rows 不覆寫；新任務用 additive extension。dmax=2 的 45 組保留 sensitivity lane。
> - A2：照建議。接受 deletion_set={v}、k=1，標記 ANALYST_DEFINED_DELETION_SET_K1；只承認 restricted Eq.7，不稱為完整 MaxD。
> - A3：照建議。HAM 維持 BLOCKED，不以其他社群算法取代原生流程。
> - A4：照建議。以 Burt 2015 p.152 為可核實 formula anchor，1992 pp.70–71 標記 UNVERIFIED_LOCAL；degree≤1 設 null，不任意 clamp 合法浮點誤差。通過 oracle 後放行符合資源 Gate 的任務。
> - A5：照建議。近似 betweenness 標記 APPROXIMATION_INCONCLUSIVE，75 列維持 BLOCKED，不自行更換抽樣估計量。
> - A6：照建議。先從官方原始 CPC–Patent incidence 獨立重建 shared_patent_count，確認與現有 EDGES 數值及 fingerprint 一致後才解鎖。
> - A7-H1：接受全圖 Louvain partition，不只取 LCC，保存 isolates、components、partition hash。
> - A7-H2：有條件接受單社群 component 的 HIS=0.0。須依 Definition 2、Eq.2–3、初始化及 component independence 建立獨立測試，證明不存在跨社群橋接分數；通過後輸出 0.0 加 degeneracy status，不將 null 全面改成 0。
>
> B1–B5 本輪暫不授權修改網絡契約或解鎖相應 cells，留待獨立決策。特別注意 B2 的 binary symmetrization 不得直接以 A+Aᵀ 的數值加總代替。
>
> 目前已有代理及 Supervisor 在工作，因此：
> 1. 所有改動先進 staging sidecar。
> 2. 完成獨立數學、數值、資源與回歸稽核。
> 3. 只有安全切換點才發布 V3.2。
> 4. 不重算、不覆寫任何已接受的正式結果。
> 5. 不把參數變體、Pilot 或新增 callable 當成新完成的獨立方法。
>
> A 組完成後直接繼續所有合法 READY 任務，不必逐批重新確認。最終提供 distinct method 數、accepted result 數、Queue 狀態、方法例外及版本切換收據。

## 第 6 輪（2026-12-09，V3.2 Release Gates）

> 目前 V3.2 工作方向維持不變，請繼續完成六條代理工作線。
> 正式上線前額外執行以下 Release Gates：
> 1. 確認已提前放入 methods/ 的 Plugins 不會繞過 Registry、Allowlist 或影響 P3/V3.1 的既有結果。
> 2. SHCE 使用 Base Queue + Additive Extension Queue，不覆寫 canonical 12,997 rows。六組 GH20 參數均屬同一 SHCE family。
> 3. V3.2 所有新增方法須完成獨立公式、數值、參數、domain 與 resource audit；API timeout 的稽核不可視為 PASS。
> 4. 發布前固定完整 code、plugin、allowlist、parameters、graph inputs、queue manifest 的 SHA-256。
> 5. Supervisor 保持 IDLE 至正式切換完成，不允許準備階段自動執行尚未驗收的 Plugins。
> 6. 版本切換後先執行完整 contract/regression tests，再執行 bounded production pilot；全部通過才啟用正式 Batch。
> 7. 因 RAM 不足被擋下的任務，必須重新通過整機可用記憶體與單任務 resource gate；不得單純重新排隊無限重試。
> 8. 維持既有 Accepted Results、Reuse Receipts、Frozen Baselines 的完整性；不修改 B1–B5。
> 9. 最終分別報告 distinct method families、parameter variants、accepted cells、Base Queue 與 Extension Queue 的統計，並提供 V3.2 Release Receipt。
> 完成安全切換後，直接交給既有 Offline Supervisor 執行所有合法 READY 任務，不必逐批再詢問。
> 本輪不執行跨方法 Formal Generalization。

## 第 7 輪（2026-12-11，V3.2 結案要求）

> V3.2 已執行完成，請維持現有跑後獨立稽核與 V3.3 staging 工作。
> 額外補上以下結案要求：
> 1. 對帳 P4 起始 1,072 Accepted、V3.2 結束 1,763 Accepted 與報告宣稱新增 531 筆之間的差異。依 immutable accepted receipts、run ID、release ID 與 Queue snapshots 建立 ledger reconciliation，不得自行假設 160 筆的歸屬。
> 2. 確認 Base 12,997 + Extension 812 = 13,809，並逐列核對 1,763 Accepted、275 Reuse、1,975 N/A、9,796 Blocked。
> 3. 驗證 44 個 distinct methods 的 method_id 與 family；39 個結構洞方法、5 個描述性控制變數須分開統計。SHCE 參數情境不得重複計為獨立方法。
> 4. 跑後完整性稽核未通過前，不允許 V3.3 發布或修改 V3.2 pinned execution state。
> 5. SHCE 與 CPC strength 只有在獨立公式、來源、數值、資源、Queue extension 驗收全部 PASS 後才能進入 V3.3。
> 6. 10 個超過 12 GiB 的 Pilot 維持 BLOCKED_RESOURCE，不自行提高記憶體上限。
> 7. V3.3 依完整 Release Gates：staging audit → hash pin → regression tests → scoped pilot → supervisor batch。
> 8. 最終提供一份從 P0、P1、P2、P3、P4 到 V3.2 的 accepted-result 增量流水帳，避免以後版本間的計數再發生歧義。
> 完成後再切換 V3.3，其他尚未授權的 B1–B5 不動。

## 第 8 輪（2026-12-11，跑後稽核 C1：已接受 pilot 窗重跑）

> 選擇 Option 1，修正 Supervisor Pilot Selection，但補上嚴格的 fail-closed 規則。正式決策：1. 任何已 ACCEPTED 的 Queue cell，一律禁止重新執行，包括 Binding 或 Run Version 改變的情況。2. Pilot 優先選擇同一 method × network × binding 下，第一個尚未 Accepted、符合全部 Gate 的年度窗口；若無年度候選，可選合法的 rolling/pooled 窗口。3. Pilot 成功後，同一份計算輸出直接經完整驗收升格為 ACCEPTED_PRODUCTION_RESULT，不得再次計算相同 cell。4. 若沒有尚未 Accepted 的合法候選：   - 沒有新增工作：標記 NO_NEW_WORK，跳過 Pilot。   - 有新增工作但無法完成必要驗證：維持 BLOCKED_BINDING_VALIDATION，不允許直接放行。5. Pilot 的必要性應由 method code hash、parameter hash、network input hash、binding contract hash 決定，不應只因 Release Version 字串改變就無條件重跑。6. 已發生的 10 次重複 Pilot 保留為 C1 historical audit incident，不修改、不刪除、不重新歸類為正式結果。修補後的稽核 PASS 代表防止再次發生，不代表歷史事件從未發生。7. 在 staging 修改 Supervisor，補齊回歸測試，包括：   - 已 Accepted 的 2016 不再重跑。   - Binding Version 變化。   - 所有年度已接受。   - 完全沒有合法新窗口。   - Pilot 成功後直接接受。   - Crash / Resume 不造成重複計算。   - Hash mismatch 必須阻塞。   - 既有 accepted receipts 保持不變。8. 經獨立審查並確認 C1 不再重現後，重新執行 Release Gates，通過才允許 V3.3 切換。不修改 Native 公式、不覆寫已接受結果、不重新跑 V3.2。最終交付 C1 Root Cause、修正程式 Hash、Regression Receipt、獨立稽核與 V3.3 Release Decision。

## 第 9 輪（2026-12-11，M1 方法分類、M2 Queue 狀態對帳、C1 發布門檻）

> 目前 C1 修補工作繼續進行，既定 V3.3 發布流程不變。
> 另外補充兩項正式研究治理要求：
> M1 — Method Taxonomy
> - 正式報告將 44 個已產出結果的指標分成 31 個 Structural Hole / Spanner Measures、8 個 Comparators、5 個 Descriptive Controls。
> - 39 是核心方法加比較指標的寬鬆數量，不得全部宣稱為狹義結構洞演算法。
> - SHCE 六組參數只算同一家族的 parameter variants。
> - 請輸出 Method ID → Family → Category 對照表，確保所有方法恰好歸屬一個正式類別。
> M2 — Queue Status Reconciliation
> - 900 筆 N/A adjudication 不得僅保留在 Ledger 卻在正式報告中當作已更新的 Queue Snapshot。
> - 先以 Queue Cell ID 做完整集合比對，確認沒有 Accepted、Reuse、N/A 重複覆蓋或裁定衝突。
> - 若全部驗證通過，在 V3.3 建立不可變的 Adjudication Sidecar 與版本化 Effective Queue View。
> - 保留原始 Base / Extension Queue 及歷史 Snapshot，不覆寫既有結果與執行收據。
> - 分別報告 Raw Queue Status 和 Effective Research Status。
> - 不可未經逐列查核便直接將 900 筆由 BLOCKED 改成 NOT_APPLICABLE。
> - 新版 Supervisor 必須使用明確的狀態優先序，不允許 N/A cells 意外進入 READY。
> C1 — Release Gate
> - 修補後須證明已 Accepted cells 不再被 Pilot 重算。
> - 已發生的 10 次 historical re-pilot 保留為事件紀錄，不刪除、不掩蓋。
> - 獨立審查與回歸測試全部通過後，才能關閉 C1 remediation。
> - 確認 M2 的有效狀態視圖與 Supervisor 一致後，再發布 V3.3。
> V3.3 R2 的 52 筆設定維持不變；SHCE 與 CPC strength 的可執行 cells 必須按實際 Queue 與資源 Gate 判定，不把候選數當成 Accepted 數。
> 最後交付 C1 Remediation Receipt、M2 Reconciliation Receipt、V3.3 Release Receipt 和更新後的 Coverage Matrix。

## 第 10 輪（2026-12-11，C1 + M2 最終驗收條件）

> 同意目前 C1 staging 修正方向，繼續完成 C1 + M2 整合與獨立審查，不需要重新開啟其他工作線。
> 最終驗收額外確認：
> 1. Pilot Selection 必須同時檢查 Queue Row 存在、Effective Status 合法、未 Accepted、未 Reuse、Domain 合法及 Resource Gate，而非只檢查 row existence。
> 2. Harness Prepare、Supervisor Planning、Dispatch、Result Commit 四個階段均須維持 Accepted Immutability。
> 3. 若 Pilot 已完成計算但尚未提交正式 Accepted Receipt 即中斷，Resume 不得無條件重新運算；須先進行結果與 Hash Reconciliation。
> 4. 確認 shb_config.py 的 Code Hash 變更確實會觸發需要的 Contract Validation，不得為了消除重跑而忽略真正影響結果的設定變更。
> 5. M2 Effective Queue View 須在 Prepare 和 Dispatch 使用相同的裁定版本與 Hash，避免狀態不同步。
> 6. Dry-run 中唯一新增的 Prepare Job，請確認其對應的 Queue Cell 與目的，且不會重新準備已 Accepted 的 Cell。
> 7. 原先 C1 歷史事件維持記錄，修補成功後應標記 REMEDIATED，而非將原本 Audit Failure 改寫為從未發生。
> 完成整合測試、獨立審查、C1 再驗證及 Release Gates 後，才正式發布 V3.3。不重算既有 Accepted Results。

## 第 11 輪（2026-12-12，接受 V3.3；B 組網絡分階段授權與資源工程）

> V3.3 的發布、C1 Remediation 與獨立稽核結果予以接受，維持 immutable historical receipts，不重算已 Accepted Results。
> 下一輪開始 B 組網絡定義與資源工程，但採分階段授權：
> B1：Inventor 維持 BLOCKED。先建立官方資料版本、來源與 Inventor ID 的完整 provenance validation，不以本機檔名推定版本正確。
> B2：原則同意 R1 Primary、R2 Sensitivity。必須先列出既有 R1/R2 的精確定義及引用來源，凍結 directed arc、unique pair、self-loop、時間邊界與二元無向對稱化規則。只授權 staging 建網與 bounded pilot，正式 Production 仍需獨立 Gate。
> B3：CPC fractional Σ1/(s−1) 為獨立 Analyst-defined Variant，先驗證 s 的定義、s≤1 的處理與權重守恆。CPC_subclass 的 N-15 擴充先限 topology-only，不自行產生新原生加權公式。
> B4：授權 Opsahl native two-mode implementation，先 Assignee focal side，再評估 CPC Symbol focal side。BC 的二模原生定義必須有可追溯來源與 oracle，不能由 one-mode formula 直接代替。
> B5：Overlap26 使用 Assignee × CPC-subclass membership proportion 作為 analyst-defined membership contract；tie_concentration 的 count/fractional 權重必須獨立核對原始公式，不可直接默認等價。
> 資源政策：12 GiB cap 暫不提高。先評估 F12 與 rolling/pooled 圖的精確 Chunked / Out-of-core 可行性；必須做 numerical parity 與 peak-RSS pilot。SHCE CPC_group 150 cells 另建候選 Addendum，不自動放行。
> 額外要求：
> 1. 建立 Coverage Denominator Manifest，逐列解釋 Raw 13,809 和 Research 13,447 的 362 列差異。
> 2. 分別揭露 All Research Cells Coverage、Applicable Cells Coverage 及 Primary Annual Coverage，不混用分母。
> 3. 以 V3.3 已凍結的 31 個核心結構洞／Spanner 方法先建立唯讀的 exploratory comparison matrix，依相同 layer × window × graph variant × 共同有效節點集合比較；不提前宣稱方法普遍優劣。
> 4. 先產出 V3.3 繁中 P4 階段報告，不必等 B1–B5 全部完成。
> 5. 所有新增網絡與方法進 staging，經獨立稽核及 Release Gates 後再執行，不修改 V3.3 pinned state。

## 第 12 輪（2026-12-12，R11 工作線結果裁定，批次 1）

### R12-B1 Inventor（問：provenance 為 PROVENANCE_PARTIAL，如何處理）
> Option 1.B1 Inventor 維持 PROVENANCE_PARTIAL / BLOCKED，不修改預註冊停止條件，不解鎖 Production。但採分階段來源驗證：1. 執行 E1 官方 ODP Metadata 查證，保存 API response、查詢日期、官方檔名、大小及發布資訊。API key 由本機安全管理，不寫入日誌或研究產物。2. 執行 E2，向 USPTO 詢問官方 Checksum、Release-specific Data Dictionary 及歷史檔案可取得性。3. 優先確認能否從官方取得相同 Release 的原始檔案；若可取得，重新下載並自行計算 SHA-256，比對本機檔案。4. 執行獨立內容驗證，包括 schema、row counts、ID uniqueness、Patent–Inventor mappings 與資料截止日期。5. Inventor ID 在分析輸出中使用穩定、一對一且無碰撞的 opaque integer mapping；原始資料只保留於受控來源區，不輸出含姓名片段的 Raw ID。6. 本輪只使用單一固定 Release。2025-09-30 的資料品質指標僅可作參考，不得直接代表 2026-04-14。7. 若官方確實無法提供直接位元級證據，整理替代證據與剩餘不確定性，另提正式 Preregistration Amendment 供研究者裁定；不可自行把 probable 升為 verified。8. 所有驗證結果保留 staging，不修改 V3.3 frozen results、Queue 或現有 Accepted Receipts。

### R12-B2 Citation 規則包
> 選 Option 4：基本採納 B2 Candidate Rule Package，但修改 Citation Lag Policy。1. 接受 citing→cited、unique directed arcs、排除 self-loops、grant-year cohort、R1 Primary、R2 Sensitivity，以及 R1a multi-year variant。2. 保留同一 Assignee 引用。Cross-Assignee-only 可作為未來獨立 Sensitivity，不修改 Primary Network。3. 接受 binary undirected symmetrization：任一方向存在引用即建立一條值為 1 的無向邊。不得使用 A+Aᵀ 的數值加總代替此網絡規則。但原生方法 EB20 若其來源公式要求 A+Aᵀ，則保留方法內部公式，不與網絡建構規則混淆。4. Citation Lag 分開處理：   - Positive / Zero Lag：符合 Grant-date ordering。   - Negative Lag：保留原始 citation evidence 與 reason code；可從 grant-ordered primary variant 排除，但不得標記為無效引用。   - Unknown Lag：不得直接視為通過 temporal validation。須單獨統計並進行 include/exclude sensitivity，或在時間資格未確認時維持阻塞。   - 逐窗報告三類的 arc count、比例與對節點/邊數的影響。5. R1/R2 屬於基於 grant-date cohort 的回溯網絡定義，不得直接宣稱具備申請當時或核准當時的完整資訊可觀測性。若未來需要 as-of network，必須另外定義 publication/application date 與資訊可用時間。6. R1 的高 isolate rate 保留，報告 full-node、active-node、undefined coverage，不因稀疏而刪除孤立節點。7. 完成上述 temporal audit 與 pilot parity 後，25 個 T0 和 400 個 T1 candidate cells 可送獨立方法與網絡稽核及 Release Gates；不得直接當成 Accepted。8. 保留 V3.3 pinned state、Queue IDs、Accepted Receipts，不覆寫任何結果。其他 Citation weighted、role partition 與尚無原生契約的方法繼續 BLOCKED。

### R12-B2-OQ03 constraint_directed_symmetrized 的 A+Aᵀ
> Option 1.允許 constraint_directed_symmetrized 保留 Everett & Borgatti (2020) 的原生 A+Aᵀ 公式。先前禁止數值加總的規則僅適用於 Citation Network 的 Binary Symmetrization，不適用於方法內部的原生計算。25 個候選 Cells 可進入獨立稽核及 Release Gates。另外要求：1. 保留原始 Directed ARCS 作為方法輸入。2. 加入包含 Reciprocal Pairs 的獨立 Oracle 測試，驗證雙向邊權重為 2。3. 2017 年的數值一致僅視為該網絡的實證結果，不宣稱普遍等價。4. 不修改既有 Network Contract、Queue IDs 或 Accepted Results。

### R12-B3 CPC fractional 與 N-15
> Option 1.正式接受 B3 CPC Fractional Variant 與 N-15 CPC_subclass topology-only 擴充，授權進入獨立稽核，不代表直接接受正式結果。執行要求：1. Fractional weight 固定為 1/(s−1)，s 為單件專利在對應 CPC 層級去重後的 distinct symbols 數。s≤1 不產生邊。2. 明確記錄每件專利的總邊權重為 s/2，不得宣稱 total weight=1。3. 建立獨立、Hash-bound 的 fractional network variant，不覆寫 pinned binary/count EDGES。4. 34 個 constraint_fractional cells 進入獨立公式、權重、數值及資源稽核。5. 75 個 ISH、RSH、ego_betweenness 候選 cells 限 CPC_subclass topology-only；逐一確認原生公式確實允許純拓樸輸入。若特定 RSH 實作要求 valued ties，不得強制改成 binary 版本。6. JS7 count/fractional、CPC_group N-15 以及超出資源 Gate 的 cells 繼續 BLOCKED。7. 逐窗保存原始 EDGES、Fractional Variant、Source Manifest、Parameter Hash 與 Independent Oracle Receipt。8. 經獨立 Audit PASS 和 Release Gates 後，才允許正式執行；既有 V3.3 Results 與 Queue IDs 不變。研究比較時，Fractional 和 Count/Binary 是不同的 Network Weight Variants，不得未標示權重差異就直接混合統計。

## 第 12 輪（批次 2）

### R12-B5-M Overlap26 membership
> Option 3：M1 Primary + M2 Sensitivity。1. M1 使用既有 2016 precedent，作為 Primary Membership Contract，維持不分攤共同專利擁有權的既定規則。2. M2 採 per-patent fractional membership，作為獨立 Sensitivity Variant。3. 兩者分別建立 hash-bound membership matrix、parameter manifest、source lineage 與 execution receipts，不覆寫既有 2016 結果。4. 原有 72 個 assignee_projection cells 先以 M1 進入獨立稽核；M2 建立獨立 sensitivity extension，經 oracle、domain、resource 與 Release Gates 通過後才執行。5. Eq.5/Eq.6、knowledge_heterogeneity、incidence 及 CPC-layer 未獲授權部分維持 BLOCKED。6. 後續以相同 Assignee、相同年度、共同有效節點，比較 M1/M2 的分數相關、排名反轉、Top-k overlap、degree-stratified sensitivity。7. M1/M2 是 Membership Variants，不算兩種不同的 Native Structural Hole Methods。研究報告中明確標記 M1、M2 均為 Analyst-defined Membership Policies，不宣稱原論文指定了其中一種。

### R12-B5-T tie_concentration
> Option 1.正式採用 Count 為 tie_concentration Primary Weight Contract，依 EB20 Eq.2 及已驗證的原生公式。Fractional 作為獨立、hash-bound 的 Sensitivity Variant，不覆寫 Count 結果，也不增加 distinct native method count。1. Assignee Base 24 cells 使用 Count，通過 independent oracle、source、domain 與 resource audit 後才執行。2. Fractional 使用獨立 variant ID、parameter hash、network input hash 與 execution receipts。3. CPC 34 cells 等待 layer-aware plugin 與獨立稽核，不直接解鎖。4. Resource-blocked 15 cells 繼續 BLOCKED。5. 保留 Count 與 Fractional 不等價的反例及逐節點比較證據。6. 後續只在相同 Network、Window 及共同有效節點上比較兩者的分數與排名差異。7. 不修改 V3.3 pinned results、原始 Queue IDs 或既有 Accepted Receipts。

### R12-B4 two-mode
> Option 1.授權 24 個 Opsahl × Assignee Cells 進入獨立稽核與 Release Gates。CPC_patent_incidence 的 75 個 Cells 暫時維持 BLOCKED_FOCAL_SIDE_DECISION / BLOCKED_RESOURCE，不標記為永久 NOT_APPLICABLE。後續可以獨立評估 CPC Symbol 作為技術分類分析焦點的研究設計，但不得把它描述為社會行動者，也不得直接套用 Assignee 的研究解釋。CPC 後續若要執行，必須先完成 focal-side contract、Sparse Algorithm、Independent Oracle、Numerical Parity 及 Resource Pilot。維持既有 12 GiB 與 1,800 秒上限。2016 Parity 僅保存為證據；Global Coefficient 作為 Derived Graph-level Sidecar，不增加 distinct method count。不修改 V3.3 pinned state、Queue IDs 或 Accepted Receipts。

### R12-RES 資源工程
> Option 1.正式授權 F12 Streaming、Compact Loader 及必要的 Harness Resource Gate 修正進入 V3.4 獨立稽核。具體要求：1. 保留完整原生數學公式，不允許以近似演算法替代。2. 以現有 125 個 Accepted Cells、1,840 萬個數值、零誤差的 parity 結果作為回歸基準，並補測不同圖規模、孤立點、權重及空值情境。3. Streaming 輸出應維持 canonical row order、資料型別、Null Policy 與結果內容一致性。以解壓後 canonical content hash 和 Parquet 內容／檔案 hash 分別驗證；不得以 gzip 壓縮位元組差異直接認定數值不一致。4. GRAPH_LOAD Gate 可移至 Tier Evaluation 後，但必須保留載入前的輕量資源預檢，避免大型圖在資源驗證前被完整載入。5. 重新校準 Plugin Resource Estimates，並實測 Peak RSS、Wall Time 與磁碟 I/O。6. 213 個候選 Cells 僅可在 independent audit、numerical oracle、resource gate 與 V3.4 Release Gates 全部通過後放行。7. Rolling／Pooled 仍屬 Sensitivity Analysis，不改變既有 Primary Annual Comparison。8. SHCE × CPC_group 150 Cells 維持 BLOCKED_WALL_TIME，不發布其候選 Addendum，也不提高 1,800 秒上限。9. 如有需要，可另行提出 SHCE exact resumable design proposal，但本輪不授權實作或 wall-cap exception。10. 不修改 V3.3 pinned state、Base Queue、Accepted Results 與歷史 Receipts。V3.4 的 Release Report 必須清楚區分：新解鎖的執行能力、實際新增 Accepted Cells，以及尚未解除的 Resource Blockers。

### R12-CMP 探索性比較與 Coverage 報告慣例
> Option 1：正式採納全部七項 P4 Exploratory Comparison & Coverage Conventions。附加驗收要求：1. 五筆 FUTURE Placeholder 必須在 Coverage Matrix 的 other 類別中可追溯，與 Denominator Manifest 對帳後總數為 13,447；不產生虛構 Accepted Result。2. Primary Annual Coverage 使用 Applicable Cells 分母（24.6%）；包含 N/A 的 19.3% 僅作 Supplementary Figure，兩者標記不同分母。3. 25 個 Equivalence Rows 不納入 Applicable Denominator，保留 Equivalence Mapping 與原始來源。4. 允許同圖不同權重的比較，但全部標記 CROSS_WEIGHT，與 SAME_WEIGHT 分層統計；不得將權重變體的差異直接歸因為演算法差異。5. Multi-output Representative 固定為 C_density、Q_bypass、Q_walk、RSH_raw、C_total、Q_decrease，並保存完整 Method ID → Output Column Mapping。不得根據相關係數高低事後挑選輸出。6. Redundancy 保留原生指標方向；如另提供 Direction-aligned 相關性，必須與 Raw Correlation 分開呈現，並揭露 Degree Dependence。7. Top-decile 使用 inclusive-ties policy。若臨界點存在並列，全部納入；逐方法報告實際 Selected N、Selected %、Tie Count，不宣稱固定恰好 10%。8. 這些決策只修改描述性報告契約，不修改任何 accepted score、native formula、原始 queue、歷史 receipt 或 V3.3 pinned state。9. 更新 P4 第 5、5b 節與 Comparison Metadata，完成 deterministic reconciliation 後凍結此次探索性比較版本。本輪不進行方法優劣排名、不進行統計因果推論，也不將高度 Spearman 相關直接認定為數學等價。

## 第 13 輪（2026-12-13）V3.4.1 Hotfix Release Gates（研究者原文）

V3.4.1 Hotfix 維持目前既定修補流程，不需要重新規劃。

額外確認以下 Release Gates：

1. Cache Key 必須包含 method-specific binding hash，並驗證不同方法共用 Citation S_OR Network 時，不會錯用其他方法的 Binding。

2. 補上多方法同時 Prepare、Cache Hit/Miss、Binding Version Change、Crash/Resume 的回歸測試。

3. V3.4 Production Batch 繼續執行合法任務。Hotfix 僅在 staging 開發與測試，不得修改目前正在使用的 Live Harness。

4. 正式切換 V3.4.1 前，確認 Supervisor 沒有 Running Jobs，完成安全停止、狀態保存與版本 Hash Pinning。

5. 已 Accepted 或 Reuse 的 Cells 一律禁止重新 Prepare、重新派工或覆寫結果。

6. Citation S_OR 因 Binding Mismatch 而失敗的 Cells，修補後重新進行 Prepare 與 Pilot；不得沿用錯誤的 Binding Receipt。

7. 確認 M2 Effective Queue View、Resource Gates、C1 Immutability 與 Addendum 授權規則沒有被繞過。

8. 完成獨立稽核、完整測試、Bounded Pilot 後才發布 V3.4.1。

最終提供 Hotfix Root Cause、Regression Receipt、Release Decision，以及修補後 Citation Cells 的實際執行結果。

不修改原生 Structural Hole 公式、不提高資源上限、不重算已接受結果。
