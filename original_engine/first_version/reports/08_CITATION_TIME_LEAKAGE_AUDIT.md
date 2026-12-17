# 2016 引用資料與時間洩漏稽核

## 對帳

2016 非 withdrawn utility grants 作為 citing patent 母體，原始引用記錄 5,624,578 列，全部列 ordinal 唯一；原始列重複數 0。輸出保留整個 303,049 個 citing-node 母體，包括沒有原始引用記錄的節點。

| 引用目標時間狀態 | 列數 | 處理 |
|---|---:|---|
| 可索引且目標核准早於 2016 | 5,289,773 | 歷史目標；仍受本機 grant index coverage 限制 |
| 2016 主母體內部引用 | 10,580 | 同年度邊；依具體 as-of 設計判斷是否可用 |
| 2016 目標但非主母體 | 250 | 保留分類，不混入主母體節點集合 |
| 2016 以後可索引目標 | 31 | 未來引用；不得回填到 2016 已知特徵 |
| 未索引目標、時間/coverage 未知 | 323,944 | lag 保持缺值與 unknown coverage，不當作沒有引用 |

至少 32 列顯示負 lag 診斷；來源中的 citation date 不是目標核准日的充分替代欄位。`citation_date` 在資料內皆為月初，歷史 lag 優先用實際目標 grant date，不能把資料列的月初值當成精確事件日。若研究定義 as-of 2016 特徵，未來目標邊要排除並保留 `future` flag；unknown target 不能被解釋為 pre-2016。

## 證據與限制

原始引用七欄以可逆 JSON 組合鍵作完整 duplicate audit，並以保存輸出回讀驗證 joins、direction、components 和 unique-edge counts。詳細 receipt：`citation/VALIDATION_RECEIPT.json`，來源與嘗試歷史見 `citation/ATTEMPT_HISTORY.json`。

這完成的是 2016 citing rows 的清理、歷史目標 join 和 lag 診斷，不是十年 citation structural-hole windows，也不是完全無洩漏的歷史引用網絡。官方原始 release/vintage 未認證，target index 內仍有大批 unmatched targets；引用方向必須保持 citing→cited，倒置版本只作敏感度而不是原始方向。
