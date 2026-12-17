# 時間穩定性：受讓人二元核心

25個核心窗口已執行，67組描述性轉換已完成。聯集包含215,981個受讓人ID；pooled圖有52,252條邊、181,219個孤立節點。逐窗口與轉換樣本數、排名、inclusive top sets、cohort及degree條件均保存於temporal_assignee/。

相鄰年度的P Spearman範圍約0.627–0.653，中位數0.635；Q在其自身有限值母體範圍約0.508–0.608，中位數0.544。這些是在各方法自身有效母體上的描述；直接把兩列相關係數當作穩定性勝負會混入樣本差異。共同Q有效母體、degree strata與不同population的對照皆另存於RANK_STABILITY.csv。

缺席不補成0；觀測進入／退出不代表企業出生、倒閉或法定承繼；first/last observed年有母體邊界截尾。Rolling窗共享資料，與pooled比較也共享資料，不能當作獨立樣本或預測驗證。當前消歧ID仍非當年可得版本。

時間後處理完成收據：temporal_assignee/TEMPORAL_EXECUTION_RECEIPT.json。2026-12-04最終SELFTEST_RECEIPT.json已通過17項保存結果檢查；先前唯讀rank-array相容性錯誤與修正紀錄保留。執行完成與自我驗證分開。此報告不涵蓋發明人、CPC或citation的十年全方法。
