# 資料品質與來源界限（2026-12-04）

已重建9,454,161筆grant master，patent ID無重複；2016–2025非withdrawn utility主母體3,247,494。原始utility包含withdrawn的3,261,532不可當分析分母。2026未包含於snapshot，不能解讀為真實專利件數0。

十年ASSIGNEE、CPC_CURRENT、CPC_AT_ISSUE與APPLICATION已完成串流、分年分桶、去重、join與hash收據。明細見decade_data/YEARLY_INTEGRITY.csv、PARTITION_MANIFEST.jsonl、FINAL_RECEIPT.json。2016incidence與保留baseline逐pair完全相同，不只比較總數。原始重複列與去重後關係分開，例如2016assignee原始298,090列、297,978unique關係。

2016citation從152,631,929raw rows抽取5,624,578列，5,624,467unique ordered pairs；32條negative lag與323,944條unknown date保留原始診斷。兩個時間順序版本分別保留unknown或限known nonnegative，未替換原圖。citation_date皆為月初，不能代替master實際核准日。歷史邊界只觀測2016sources的outgoing，未觀測所有歷史targets的outgoing。

12個本機archive已獨立hash，先前5個hash一致。這證明bytes身分，尚未認證官方release或來源取得鏈。資料夾名稱與mtime不能作release version。消歧與current CPC屬回溯版本；as-of-year推論須保留時間洩漏旗標。At-issue也保留action/version欄位，而非自動認定所有record都是當年已知。

發明人官方bulk在已查五個root及275個ZIP目錄中未找到；ODP GET401、舊S3 GET403。仍為DATA_BLOCKED，不能以assignee或姓名字串代替。未宣稱全機所有巢狀壓縮容器都已搜完。
