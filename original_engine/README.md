# 原始引擎存檔（只供查證，不需要執行）

正式結果（2,907 次計算、7,507 組比較）當初是用這裡的程式算出來的。它依賴原電腦上的絕對路徑、檔案雜湊關卡和背景監督程式，**搬到別台電腦不能直接跑**。
要重現研究，請用最上層的 `run.py`；那是另外寫的一套，並和這裡產生的正式結果逐點核對過。

| 資料夾 | 內容 |
|---|---|
| `engine/methods` | 每種方法的原始程式 |
| `engine/harness`、`engine/supervisor` | 執行、驗收、排程 |
| `engine/network_builders` | 五種網絡的建立程式與網絡清冊（含每張網絡的雜湊） |
| `engine/definitions`、`engine/method_decisions`、`engine/docs` | 公式定義、研究決定、階段報告 |
| `engine/tests` | 原始測試 |
| `comparison_v4` | 7,507 組比較的程式、設定、報告、表格 |
| `first_version` | 2026-12-03 的第一版協定、程式、報告（含已被後面取代的草稿） |
| `slide_checks` | 簡報 V4.4–V4.6 當時的核對與畫圖程式 |

報告裡若和最上層 `docs/` 不一致，以 `docs/` 為準。
