# 預測效度：固定時間外受讓人產出 proxy

## 已執行的 bounded 比較

特徵年度 2016–2021 用於訓練，2022–2024 作 held-out feature years，分別預測 2023、2024、2025 一年後的 observed-assignee 專利件數。共 24 個訓練模型、72 次固定係數保留期評估；負二項 dispersion 只用訓練資料估計。2025 特徵年→2026 outcome 未觀測，排除、不補零。

在共同樣本 Poisson 模型中，加入 PQ 的平均 deviance 從 2.74886 降至 2.72884（約 0.73%），MAE 約下降 0.58%。改善幅度小，跨樣本、年度和損失不一致；NB2 保留了不利的過度預測結果。receipt 顯示模型係數、損失與 prediction 可重建，但這不是全套模型來源驗證。

## 尚缺項目與結論邊界

- 這只測下一年 assignee patent count proxy，不包括未來引用、合作形成、技術範圍、知識流或經濟回報。
- 尚未完整加入全部 technology-field/year controls 和完整 outcome family；當前 entity disambiguation 是 retrospective snapshot，有時間洩漏風險。
- 比較相對最初研究框架的部分模型選擇屬 post hoc；不稱為 preregistered confirmation。
- 不是隨機化設計，不建立因果效應。性能增益不足以推薦一個通用結構洞指標。
- 對應的固定 split、完整 72 行、資源及 validation receipts 位於 `external_temporal/`；聚合方法/版本限制另見 `external_validity/`。

**目前判讀：**有限的樣本外預測信號存在，但幅度小而不穩；不能說已證實 structural-hole theory，也不能用這次預測比較決定唯一測量定義。
