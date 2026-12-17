# 原文數值重現狀態

| 原文／對象 | 狀態 | 實際完成及界限 | 證據 |
|---|---|---|---|
| Yu et al.2017 Fig1 / Table2 ISH | NUMERICALLY_EQUIVALENT | 原圖10節點，全部10個ISH值與原表四位小數一致；不是原文全部資料集重現 | review/native_extended_review_evidence.json → Yu17_table2 |
| Burchard–Cornwell2018 Fig3 | PARTIAL_REPRODUCTION | 文字範例之redundancy與ES=7/3吻合；另以512張3×3 incidence /1536ego驗證原式邊界 | native_two_mode/NATIVE_TWO_MODE_RECEIPT.json；review/native_extended_review_evidence.json |
| Burt2015 person1 reinforcement例 | PARTIAL_REPRODUCTION | 對應clique支持配置RSH=.75；其他不對稱與替代者fixture保留；未重現原始社會調查樣本 | review/native_extended_review_evidence.json → RSH_fixtures |
| Everett–Borgatti2020 binary bounds / Table1配置 | PARTIAL_REPRODUCTION | star、clique、shadow之degree1–24配置核對；未把作者maximum conjecture升格為普遍證明 | review/final_methods_review_evidence.json → bound_candidate_fixtures |
| Borgatti–Everett2026 shadow例 | PARTIAL_REPRODUCTION | degree8初始constraint=.125、首個shadow約.455與P=21、PQ=10.5等關係；未重做原文industry樣本 | test_mathematics.py；math/COUNTEREXAMPLE_REGISTRY.json |
| Johnson–Sasson2026 | PARTIAL_REPRODUCTION | 原式七項、binary與count-weighted加總、完整共變異恆等式；未重現原文全部模擬及兩個原始實證樣本 | weighted_js/；comparison/results/covariance_7x7.csv |
| HAM原文SHII / Table3 | FORMULA_REPORTING_AMBIGUITY | 按原文查核並保留大於1的報表疑點；不以自加倍率對齊。LCC continuous objective完成不等於SHII重現 | ham/內來源與protocol；最終report追加 |
| HIS／MaxD | PARTIAL_REPRODUCTION | HIS更新與exact-subset參考；MaxD限可驗證objective情形，原Algorithm2缺口保留 | diffusion/EXECUTION_RECEIPT.json |
| 經典實證Ahuja/Burt04/Nerkar/Fleming/Wang | NOT_STARTED_EMPIRICAL_REPLICATION | 完成來源及操作化對照表；專利新樣本驗證不是原作者樣本重現 | literature/ORIGINAL_EMPIRICAL_VALIDATION_MATRIX.csv |

獨立library parity、合成oracle與原文數值重現分開記錄。未取得原始樣本，不得將新專利樣本上得到相似方向的係數稱為原研究exact reproduction。
