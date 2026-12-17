# 方法章工作稿

本研究以美國2016–2025完整核准年度之非withdrawn utility grants為主要母體，研究對象為結構洞測量方法的構念、數學與經驗差異。AI×Decision僅保留為事先固定的補充子群；不使用MLP。

資料來自本機PatentsView格式bulk snapshot；主表9,454,161筆ID唯一，篩選後3,247,494件。壓縮檔、分區與分析產物均記錄SHA256、schema、coverage及join；官方release與取得鏈仍待確認，因此內容可重現性與來源認證分開。

共同受讓、共同發明、CPC共分類與有向引用分開建模，並保留原始二模incidence。共同受讓只是合作代理；CPC節點是技術類別。引用原始方向為citing→cited，反向版本只作明示的方向敏感度。負lag與unknown保留原始診斷，時間順序過濾另存。

每種算法依來源、公式、參考實作、獨立oracle、優化parity、實跑與review依序登錄。小圖包括孤立、單邊、星狀、clique、替代仲介、加權、有向與二模；全枚舉五、六節點簡單無向圖。固定degree下ES與P的等價性不當作獨立證據。

統計比較分別使用全部觀測節點、非孤立、degree≥2與P>0；null不補零。Tie-aware排名採average ranks，1/5/10% top sets納入boundary ties並保存實際大小。Constraint方向明示。Covariance分析保存七項完整矩陣、負交叉項與不同degree母體；不把高度相關誤當數學等價。

受讓人二元核心經2016驗收後，執行10年度、pooled及三／五年rolling共25窗。節點缺席、觀測孤立與Q未定義分開。時間外產出模型採固定訓練與未調參保留年度評估，包含degree/strength/既有產出基準。這些是代理結果與預測比較；不推論因果效果或觀測到的仲介行為。

此為可追溯工作稿；尚缺inventor資料、其他層十年全方法及部分控制／結果。未完成的階段不以既有部分PASS替代。
