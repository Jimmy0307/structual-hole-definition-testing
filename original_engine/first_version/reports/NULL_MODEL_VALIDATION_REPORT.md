# Null model與穩健性狀態

已完成兩套各100draws的2016assignee診斷。

一模null保留binary degree；隨機化edge endpoints，因此不保留專利team超邊。二模null精確保留每件專利team大小與每位受讓人的affiliation數，卻不保留projected degree。兩者不可互相取代。參數、acceptance、lag1自相關、seed與全部draws已保存於null_assignee/與null_bipartite/。

二模null觀測projected edges=7,135，null mean=13,115.63；觀測P總量=71,265，null mean=718,563.14。這是指定null下的差異，不證明「結構洞存在」。單鏈有限draws及mixing限制保留；一模draws的三角形、P與transitivity具有代數相關，不當作獨立重複證據。Monte Carlo邊界機率附區間，不把端點標準誤0當作無不確定性。

跨方法比較已完成四種有效母體，各200次component bootstrap；它描述分量重抽樣下的不確定性，不消除所有網絡依賴。尚未完成citation-time、strength-aware、community-constrained等全部null，未據此作多重檢定的理論勝負選擇。
