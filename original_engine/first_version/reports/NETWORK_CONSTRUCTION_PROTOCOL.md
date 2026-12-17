# 網絡建構與比較單位

以非withdrawn utility核准年選定專利ID，保留所有可觀測affiliation entity，包括投影後degree0的節點。每個窗口先由patent×entity去重incidence建圖；共同受讓投影採無自環、無向binary edge，另保留共現count及每件專利1/(team_size−1)的fractional權重敏感度。這是共同受讓代理，非完整企業聯盟。

CPC group與subclass各自保存稀疏incidence／投影，不混用階層。Current與at-issue分開保存，CPC類別節點不當作行為者。Native兩模以ego原始affiliation邊界計算BC18，不從全網一模投影反推。

Citation採citing→cited；internal-window與historical-targets邊界分別建構，保留沒有引用的所有303,049個2016citing節點。原始負lag與時間順序filter版本另存，方向反轉只是明示敏感度。

年度2016–2025、pooled、三年與五年rolling的**受讓人binary core**已全部執行。未觀測entity是ABSENT，觀測degree0是ISOLATE，P=0造成Qundefined，三者不同。Window fingerprints含source partition和parent implementation hash，未通過驗收的其他方法不繼承核心PASS。

同一snapshot的entity IDs跨窗口保持一致，但不是historical-vintage實體消歧重建。每窗節點、邊、分量、isolates、degree、strength、team sizes與原始／去重數均由receipt支持。完整窗口清單見WINDOW_NETWORK_DIAGNOSTICS.csv。
