# 外部效度：已完成的時間外專利產出部分

完成24個訓練模型、72次保留期評估。訓練特徵年2016–2021；以固定係數、train-only尺度與NB2 alpha，評估2022→2023、2023→2024、2024→2025。2025→2026缺資料，排除且不補零。

Poisson全共同母體baseline平均deviance=2.74886，加PQ後=2.72884，下降0.73%；MAE下降0.58%。改善幅度小且跨樣本、年度與損失函數不一致。NB2保留不利的過度預測結果；不能由收斂或較好的訓練likelihood推論未來預測成功。

限制：只測下一年受讓人專利產出代理；未涵蓋全部forward citations、新CPC組合、共同發明與其他結果。未完整加入technology-field與其他原文控制；entity IDs由當前snapshot消歧，非vintage-safe。此部分完成不等於整體外部效度或因果效應獲支持。完整固定split、同母體比較及所有72次結果見external_temporal/EXTERNAL_TEMPORAL_REPORT.md與HELDOUT_EVALUATION.csv。
