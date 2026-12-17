# 結構洞測量基準研究：目前判決

**狀態：`BENCHMARK_PARTIAL_WITH_BLOCKERS`（部分完成，仍有明確阻塞）**  
**研究窗口：2016–2025 十個完整核准年度；2026 未完成年度另列，不當作零件數。**  
**MLP：不在本輪。**

## 給老師看的核心結論

「結構洞」在文獻裡不是一個公式。不同指標回答不同問題：P 數的是 ego 跨著多少組彼此未連線的聯繫對象；Q 看這些組合在全網是否還有其他共同仲介者；PQ 把每一組機會按替代者稀缺程度加權後加總；effective size 計算非冗餘聯繫容量；Burt constraint 合併直接聯繫份額與兩步替代聯繫；原生二模方法則保留「人／組織—專利」的實際 affiliation 邊界。它們不能用顯著性、多數決或高相關決定誰是唯一正確版本。

2016 專利資料已顯示這些差異會改變排序和解讀：

- 在無向二元網絡中，固定 degree 時 `ES = 1 + 2P/degree`，所以 P 與 ES 在相同 degree 內完全同序；全網比較時，degree 不同，排序就不必相同。
- Burt constraint 的 95.25% 是「T1 與 constraint 的 covariance attribution share」，母體是 6,153 個非孤立受讓人；只看 degree≥2 的 2,333 人時變成 34.91%。兩者不是因果百分比，也不是純粹的單項 variance share。排除 degree=1 會改變分母與組成。
- Assignee 的 P 與 PQ 在 43,414 個觀測節點上的 Spearman 約 1.000，但它們概念仍不同；Q 只有 1,284 個 P>0 節點可定義。這個高度重疊是該網絡和母體下的結果，不能推成所有網絡等價。
- CPC subgroup-code 投影的 P/Q/PQ 全節點結果顯示另一種關係：P 與 PQ 的 Spearman 約 0.965，ES 與 P 約 0.997。這是分類代碼共現拓撲，不是公司或發明人的 brokerage 行為。
- CPC subclass 敏感度中，count 與 fractional weighted ES 對 binary 的排序相關約 0.992；Constraint 約 0.42–0.43、Efficiency 約 0.49–0.52。這是 665 個 subclass symbols 的分類拓撲結果，不是行動者 brokerage 效度。
- CPC subclass binary/count/fractional 的 Johnson–Sasson 七項分解也已完成；非孤立節點 T1 的 signed covariance attribution 分別為 99.35%、62.76%、42.53%，degree≥2 時為 97.97%、44.76%、27.49%。這是跨節點 covariance 分解，不是因果百分比。
- 原生二模 assignee ES 與投影 binary ES 在 6,153 個有效節點中有 297 個數值不相等，Spearman 0.9879。高排名一致不消除兩者的不同 affiliation 邊界。
- 2016→2025 的受讓人二元核心已完成 25 個年度／合併／rolling windows。時間外下一年專利產出比較有 72 次保留期評估；Poisson 的增益小且不一致，NB2 也保留不利結果。它不支持選出一個普遍最佳指標，也不建立因果關係。

## 六環勘誤

舊 native closure 函式把回到起點的四環算成目標路徑，不能代表五個不同節點構成的簡單四路徑及六環閉合。舊 oracle 記錄保留並標為 `SUPERSEDED_INVALID_MEASUREMENT`。修正後的 2016 assignee native closure 有 706,697 條合格四路徑，其中 116,267 條閉合，整體比率 0.164522；1,492 個 ego 有非空分母。檢查未發現 frozen Burt/projected 表或 pilot 受此錯誤影響，因為它們沒有使用該 native closure 欄位。

## 對十個研究問題的目前回答

| 問題 | 目前能回答什麼 | 尚不能下的結論 |
|---|---|---|
| 公式正不正確？ | 已完成主要核心公式的來源定位、合成 oracle、數值重建與部分獨立 parity；六環錯誤已修正。 | 完整 Burt 1992 書本、所有 25 篇原文與所有實作不是全部完成第二人盲審。 |
| 哪些指標受 degree 影響？ | ES 與 P 在 binary 無向圖內有固定 degree 恆等式；constraint 的 T1 attribution 隨有效母體大幅改變。 | 不可把 2016 一張 assignee 圖概括為每種圖和年份。 |
| P、Q、PQ、constraint 差在哪？ | P 是開放組合數；Q 是每組開放機會的平均替代者稀缺；PQ 是加權機會總量；constraint 合併活動份額與兩步替代。 | 不能把任何一項換名成另一項。 |
| 原生二模與投影差多少？ | 2016 assignee native/projection ES 有 297 個數值不同，排名 Spearman 0.9879。 | 尚未完成 CPC/inventor/weighted native 全層比較。 |
| 哪些候選跨年穩定？ | 受讓人 binary core 有跨年度與 rolling 比較，67 個轉換比較已通過保存輸出檢查。 | 不等於其他網絡層或其他方法的穩定性，也不代表真實歷史版 entity resolution。 |
| 哪些方法有增量預測能力？ | 固定的受讓人下一年產出 proxy 已做 bounded out-of-time 比較；Poisson 的平均改善小且不一致。 | 未涵蓋完整 outcome/control family；不支持普遍預測效度或因果主張。 |
| AI×Decision 子群成立嗎？ | 2016 strict 標記 216 件專利、144 個受讓人節點；部分分數是這些節點在全 utility graph 的分數。 | 尚不能說有 AI×Decision 特異性；AI-only / Decision-only 對照與 power 分析未完成。 |
| 六環錯誤影響哪裡？ | 影響 legacy oracle 的 native closure 記錄；修正後 2016 assignee 結果已算。 | 不可再引用舊 oracle 的 closure=0 作為該方法結果。 |
| 哪些已驗證，哪些未知？ | 見 `03_2016_BENCHMARK_STATUS.csv`、`METHOD_VARIANT_LAYER_STATUS.csv` 和本目錄收據。 | 未計算與外部阻塞不可以說成零或 PASS。 |
| 能推薦唯一指標嗎？ | 目前證據支持按研究問題選構念，並報相關替代方法和有效母體。 | 沒有充分證據選出對所有結構洞假說都最好的單一分數。 |

## 仍未封頂的主要工作

1. 官方 PatentsView／USPTO bulk release 身分與取得 provenance 尚未核實；本機 SHA256 只證明本機 bytes 身分。
2. 官方 inventor 資料未取得，標記 `BLOCKED_EXTERNAL_DATA`。
3. CPC subgroup 七項分解的安全前置估算約 3,809 億次巢狀 membership iterations；全量未啟動。二元 Burt core 與 P/Q/PQ 不受影響。
4. CPC subgroup JS7 與 weighted/fractional/native variants、CPC subclass native two-mode、十年 CPC/citation 全方法、完整 AI-only/Decision-only 比較未完成。
5. 外部效度仍缺完整 technology/year/control 與多種前瞻 outcome 家族。

所以本文件是目前判決，不是 `BENCHMARK_COMPLETE` 宣告。來源、結果、研究主張邊界詳見本 revision 的 Measurement Contract、公式來源 audit、六環 erratum、CPC/assignee/citation 子報告和逐方法 status ledger。
