# 數學等價性與反例（已完成範圍）

## 1. Effective size、P 與 closure

限簡單、無向、二元圖，ego degree=k>0，alter–alter 邊數=t：

`P=k(k-1)/2-t`，`ES=k-2t/k=1+2P/k`。

因此固定k時，ES與P是正向線性轉換；closure則為`1-P/choose(k,2)`。它們不能充當三個獨立的驗證證據。跨degree時此線性映射不再有共同斜率，排序可以不同。k=0時原Burt ES未定義；P是空集合計數0。五、六節點全部簡單圖的焦點節點均已驗證，另有獨立library比對。資料：`math/enumeration_n5.csv.gz`、`math/enumeration_n6.csv.gz`與`EXHAUSTIVE_RECEIPT.json`。

## 2. PQ、Q與二步 betweenness

對ego所跨越的未連接alter pair `{a,b}`，令`c_ab`為全網共同鄰居數，則`PQ=sum(1/c_ab)`，`Q=PQ/P`（P>0）。PQ是全網只計長度2 geodesics的ego份額。Ego betweenness若只在觀測到的ego誘導子圖內計算，其共同鄰居分母可能較小；外部替代仲介者會降低全網PQ，卻未必改變ego-only betweenness。

全圖有以下守恆：`sum_i PQ_i = 全網距離恰為2的無序節點對數`。2016 CPC group結果為669,533,972對；全部PQ總和669,533,971.9999999，殘差約1.19e-7。每個pair的份額分配加總1，這是代數守恆，不是實際仲介行為發生的證據。資料：`cpc_pair_quality/SAVED_RESULT_VALIDATION.json`。

## 3. Native二模與binary投影

限目前實作的BC18二元ego-affiliation邊界：令`t_local`為只透過ego原始affiliations形成的alter邊，`t_global`為全網binary投影的alter邊。因`t_local<=t_global`：

`ES_native-ES_binary_global=2(t_global-t_local)/k>=0`。

所以2016受讓人圖中297個native ES較高的案例，首先是邊界差異的直接結果，不能解釋為native方法獲得較高效度。此不等式不適用於所有weighted投影比較。資料：`native_two_mode/`與獨立review中的weighted反例。

## 4. O/E與association strength

在共同專利獨立性期望`E=d_a*d_b/N`下，`O/E=N*O/(d_a*d_b)`。同一N內，這個O/E和此定義的association strength只有固定倍數差，排序完全相同。換null或換N後不可沿用這個等價說法。資料：`controls/ASSIGNEE_PAIR_ASSOCIATION_CONTROLS.parquet`。

## 5. Binary RSH的限制條件

在二元、無向、全網alter-neighborhood與來源指定ordered dyad聚合下：

`RSH_i=sum_gaps[1-(c_ab/2)*(1/degree(a)+1/degree(b))]`。

它使用alter degree與共同鄰居，與P或PQ具有不同依賴結構。星狀圖的P很高，但葉節點沒有ego以外的reinforcement，RSH為0。不能把上述化簡直接套到weighted RSH。原式與獨立有理數參考在420個ego案例一致，詳`review/native_extended_review_evidence.json`。

## 6. Constraint不是同一個open-pair計數

目前來源核對與小圖測試保留了相同degree下，增加非ego連線後constraint反而降低的反例；相同操作下P/PQ不可增加的性質在枚舉中成立。事件次數是逐圖逐候選新增邊的計數，不是獨立樣本數或統計顯著性。所有反例均保留，見`math/COUNTEREXAMPLE_REGISTRY.json`。

Johnson–Sasson的加總重建與variance/covariance identity已驗證，但這是代數／實作驗證。是否量到理論構念、是否預測後續結果，是另外的驗證層級。二元O=1的tie heterogeneity與organization covariance項理論上為0；count-weighted版本才能對其中部分變異作實際觀察。
