# Structural-hole definitions: what each one is actually measuring

這張表是給方法選擇用的，不是用來投票選出唯一正確答案。所有方法都保留，因為它們對「洞」的定義不同。

| 方法 | 它真正量的是什麼 | 公式/計算直覺 | 專利資料的適用層 | 不能直接宣稱 |
|---|---|---|---|---|
| O/E（非 Burt） | 某兩個 entity 的共同出現是否高於 null | observed co-occurrence ÷ expected co-occurrence | patent×inventor、patent×assignee、patent×CPC | O/E 低不是 structural hole；它只是 association diagnostic |
| Open triads / closure | ego 的 contacts 之間有多少未連接 pair | `open=C(k,2)-t`；`closure=t/C(k,2)` | 一模 projection | projection triangle 不是 native two-mode closure |
| Burt effective size | ego 的 contacts 中有多少非冗餘容量 | `k-2t/k`（unweighted undirected） | inventor、assignee、CPC projection | 不等於獨占性；會受 degree/weight 定義影響 |
| Burt efficiency | 非冗餘容量相對於 contacts 數量 | `effective size / k` | 同上 | 不是「實現了多少績效」 |
| Burt constraint | ego 的直接 tie 與間接冗餘造成的 constraint | `Σ_j(p_ij+Σ_q p_iq p_qj)^2` | 一模 projection；citation 只能做明確的 directed variant | 不能把低 constraint 自動等同於高 realized advantage |
| Johnson–Sasson 7 terms | Burt constraint 中 dyadic/triadic/quadratic 的來源 | inverse degree、tie heterogeneity、cov(TS&C)、兩種 triadic、shadow-ego、quadriad | 一模且 tie-proportion 可明確計算時 | 分解是 constraint 的診斷，不是另一個單一 SH 真相 |
| P | ego 跨越的 open alter-pair 數量 | alter pair 同時連 ego、但彼此不連 | inventor、assignee、CPC projection | 未控制 degree 時不能當純粹 brokerage quality |
| Q | open pair 的平均獨占性 | `mean(1/c_ij)`，`c_ij` 是全網 common neighbors | 全網一模 projection | Q 單獨可能因低品質 pair 消失而上升；要和 P 一起看 |
| PQ | 獨占性加權的總 brokerage | `Σ 1/c_ij = P×Q` | 全網一模 projection | 它仍然是 opportunity，不是實際行動或成果 |
| Exclusive indicator | ego 是唯一 common neighbor 的 open pair 數量 | `Σ I(c_ij=1)` | 全網一模 projection | 這是「完全獨占」版本，不應冒充 base PQ |
| Shortest bypass | ego 拿掉後，alter pair 還有多深/短的替代路徑 | remove ego 後的 shortest path length | 中小型 projection；大圖需 checkpoint | 沒路徑與長路徑要分開，不可填成同一個數 |
| Opsahl native two-mode closure | bipartite four-path 被 six-cycle 關閉的程度 | native bipartite path/cycle denominator | patent×entity incidence | 不能用 projection triangle 偷換 |
| Burchard–Cornwell | projection-free two-mode bridging/effective size | paper-specific two-mode formula | incidence layer，公式驗證後 | 在原文公式未核對前，不能把 projected Burt 當作替代 |
| Gould–Fernandez | 有角色/群組方向的五種 directed brokerage | predecessor–broker–successor 的角色組合 | 只有 directed citation + 事前固定互斥 role partition | CPC/assignee 不是天然 role；不能事後任意分組 |
| Overlapping groups | actor 同時屬於多個 group 時的 brokerage/alter composition | node×category membership matrix | inventor/assignee/CPC 的 overlapping membership | 不可把多重 CPC 硬切成單一互斥 group |
| Betweenness | ego 通過多少最短路徑 | shortest-path share | directed citation 或 undirected projection | 是 path centrality complement，不是 SH 定義本身 |
| Articulation | 移除 ego 是否讓 graph 斷成更多 components | articulation point indicator | undirected projection | articulation=structural hole 不是等價命題 |
| Alternative paths | ego 外的路徑數量/可達性 | path redundancy or bypass count | projection；citation 需保留方向 | 路徑多寡不等同於 pair exclusivity |

## 判讀順序

1. 先看 layer 與 entity resolution 是否適用。
2. 再看分母：degree、eligible alter pairs、two-mode four-paths 或 directed two-paths。
3. 再看方向：高分是否代表更多 open opportunity、更多 exclusivity，或反而更多 constraint。
4. 最後才把同一方法放入 hypothesis model；不能用顯著性來決定定義。

## 專利資料的關鍵限制

- 專利是觀察到的共同申請/共同分類/引用關係，不會自動證明資訊交換、控制力、創新績效或真正的 brokerage 行動。
- CPC 本身是重疊分類；它適合做兩模與 overlapping-membership 分析，但不天然適合 Gould–Fernandez 的互斥角色假設。
- citation 是 directed、時間生成的 network；把它無向化會改變問題，必須另列 variant。
- inventor disambiguation 缺檔時，不可由 assignee、姓名字串或 citation 代替；該層應標 pending。

