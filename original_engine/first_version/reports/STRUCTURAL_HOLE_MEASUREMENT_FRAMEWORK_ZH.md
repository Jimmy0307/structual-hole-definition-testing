# 結構洞測量方法選擇框架（有證據界限的工作版）

研究者應先指定要測的構念、節點意義與資料觀察範圍，再選公式。現階段的證據支持條件式方法選擇，尚無充分依據指定唯一最佳方法。

| 研究問題 | 優先考慮 | 必須同時報告 | 結論界限 |
|---|---|---|---|
| 聯繫對象彼此缺少多少連線？ | P、open triads、closure | degree、eligible alter pairs | 表示局部開放機會；不能推論獨占性或成果 |
| 有多少非冗餘聯繫容量？ | effective size、efficiency | binary/weighted 定義、degree | binary 無向且 degree>0 時 ES=1+2P/degree，兩者不是獨立證據 |
| 仲介機會是否被其他人分享？ | P 與 Q 並報、PQ、exclusive indicator | 全網觀察邊界、P=0 的 undefined Q | 基本 Q 反映二步替代者，不能當作全網不可替代性 |
| ego 移除後是否還有替代路徑？ | bypass distance、articulation、removal impact | disconnected 狀態、分量邊界 | 表示路徑依賴性，未觀察到真實交易權力 |
| ego 是否位於許多全網最短路徑上？ | global betweenness，與 ego betweenness 分列 | exact/approximate、方向、normalization | 測量路徑 centrality；不保證存在跨知識內容的 brokerage |
| 研究沿用 Burt constraint？ | constraint 與分解並列 | degree/strength、有效母體、variance/covariance | 先確認主要變異來源，再解釋結構效果；重建守恆本身不證明效度 |
| 資料本質是 entity×patent？ | native two-mode 與投影敏感度分析 | hyperedge 大小、投影權重、native path 分母 | projection 的人工 cliques 可能改變局部冗餘性 |
| 研究角色型有向仲介？ | Gould–Fernandez | 事前設定的互斥 group roles、邊方向 | 沒有具理論意義的角色定義時，不能任意套用 |
| actor 同時屬於多個類別？ | overlapping-membership 方法 | membership normalization、類別階層 | CPC category 節點本身不具組織行為能力 |
| 研究特定 diffusion 或 economic objective？ | HIS/MaxD、HAM、SHCE 等原目標方法 | 原始 objective、參數與 Top-k 規則 | 強制選出 k 個節點不等於結構洞存在性檢定；模型效用不是實際經濟利益 |

目前可直接重算的證據：五、六節點圖枚舉中的 ES/P 等價條件與 constraint 方向反例；2016 全體受讓人圖的有效母體差異、核心分數與 degree/共變異診斷；count/fractional 投影敏感度。來源詳見各資料夾的 receipt 與 node-level Parquet。

時間穩定性、十年外部效度及「哪位作者的實證主張獲支持」仍需完成對應階段。單一網絡的 covariance 分解不能概括所有年份、網絡種類或整個結構洞理論。
