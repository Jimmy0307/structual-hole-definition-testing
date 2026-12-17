# Inventor 資料取得與版本狀態

**狀態：`BLOCKED_EXTERNAL_DATA`；inventor 軌道沒有被假設為 PASS。**

截至目前已檢查本機列出的 PatentsView/USPTO 資料目錄和壓縮檔；沒有找到與目標期間匹配、可確認 release 身分的官方 disambiguated inventor bulk。官方資料入口轉移至 USPTO ODP 後，已記錄的請求回覆為需要認證（401）；舊下載位置回覆 403。工作目錄沒有可直接使用且來源已核實的 inventor archive。

本輪不將 assignee 名稱或 raw inventor name 當成已消歧 inventor ID，也不將其他資料 release 拼接到現有 assignee/CPC snapshot。API key 不寫入收據或日誌；目前阻塞原因是產品/版本/認證狀態未解，不要求研究者貼出任何密鑰。

解阻前的必要條件：官方產品資料字典、具體 release/version、下載日期與 endpoint、archive SHA256、entity ID 欄位語義，以及與其他層相同 grant cohort 的 join 對帳。若歷史 vintage 無法取得，未來分析也必須標成 retrospective/current disambiguation，不能稱作當年可觀察網絡。
