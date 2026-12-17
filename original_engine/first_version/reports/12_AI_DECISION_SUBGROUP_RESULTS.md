# 2016 AI×Decision 子群：目前結果邊界

2016 strict AI×Decision 標籤為 216 件 utility grants，對應 1,431 條 patent×assignee incidence rows、144 個受讓人節點。當前 assignee node table 中的 `AI_DECISION_member` 表示該受讓人曾出現在這組標記專利上；分數仍是在**全 utility assignee network**計算，不是 AI×Decision 專屬 induced graph 的節點分數。

因此目前可以說資料有一個明確的 strict 子群標籤並保存為補充分析；不能說它具有 AI×Decision 特有的 structural-hole pattern。AI-only 與 Decision-only 比較、相近 degree/技術組合對照、稀疏樣本 power、分類準確性外部驗證及子群專屬 outcome 模型仍不完整。這組結果不取代全部美國 utility grants 的主要母體，也不一般化到所有 AI 專利。

本輪 MLP 完全排除。完整來源與樣本限制見 `assignee_2016/` 與 `review/BASELINE_ADVERSARIAL_REVIEW.md`。
