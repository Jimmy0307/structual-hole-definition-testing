"""Consolidate actual receipts into thesis-facing checkpoint reports."""
from pathlib import Path
import json
import pandas as pd
BASE=Path(__file__).parent
def read(p):return json.loads((BASE/p).read_text(encoding='utf-8'))
def write(p,s):(BASE/p).write_text(s,encoding='utf-8')

def main():
    core=read('temporal_assignee/CORE_EXECUTION_RECEIPT.json')
    annual=[];windows=[]
    for w in core['windows']:
        d=w['diagnostics'];r=dict(window=w['window'],network='observed_assignee_binary',nodes=d['nodes'],edges=d['edges'],isolates=d['isolates'],components=d['components'],largest_component=d['largest_component'],max_degree=d['max_degree'],P_positive=w['P_positive'],incidence_rows=d['incidence_rows'],status=w['status'])
        windows.append(r)
        if w['window_kind']=='yearly':annual.append(r)
    pd.DataFrame(windows).to_csv(BASE/'WINDOW_NETWORK_DIAGNOSTICS.csv',index=False)
    pd.DataFrame(annual).to_parquet(BASE/'NETWORK_DIAGNOSTICS_BY_YEAR.parquet',index=False)
    table='| 年度 | 節點 | 邊 | 孤立節點 | P>0 |\n|---|---:|---:|---:|---:|\n'
    table+='\n'.join(f"| {r['window'][-4:]} | {r['nodes']:,} | {r['edges']:,} | {r['isolates']:,} | {r['P_positive']:,} |" for r in annual)
    pooled=next(r for r in windows if r['window']=='pooled_2016_2025')
    pq=read('cpc_pair_quality/PAIR_QUALITY_RECEIPT.json');cv=read('cpc_pair_quality/SAVED_RESULT_VALIDATION.json')
    external=read('external_temporal/RUN_RECEIPT.json')
    e=pd.read_csv(BASE/'external_temporal/HELDOUT_AGGREGATE.csv')
    sub=e[(e.sample_group=='P_PQ_common')&(e.family=='Poisson')].set_index('model')
    b=sub.loc['baseline'];plus=sub.loc['baseline_plus_PQ']
    gain=(b.poisson_deviance_mean-plus.poisson_deviance_mean)/b.poisson_deviance_mean*100
    mae=(b.mae-plus.mae)/b.mae*100
    decision='BENCHMARK_PARTIAL_WITH_BLOCKERS'
    write('DECADE_BENCHMARK_REPORT.md',f'''# 十年專利測量執行報告（2026-12-04）

整體判決：{decision}。以下是**受讓人二元核心**的25個完整窗口結果，不是全體方法／網絡的完成宣告。

主母體2016–2025非withdrawn utility grants為3,247,494件。10個年度、1個pooled、8個三年窗、6個五年窗的已觀測受讓人核心已計算；每個窗口保存原始incidence、projection、node-level、validity flags及hash receipts。缺席窗口的節點不補成孤立節點。

{table}

合併期有{pooled['nodes']:,}個節點、{pooled['edges']:,}條邊、{pooled['isolates']:,}個孤立節點。逐窗口數值見WINDOW_NETWORK_DIAGNOSTICS.csv；核心收據見temporal_assignee/CORE_EXECUTION_RECEIPT.json。時間比較與最終自我驗證另見該資料夾的TEMPORAL_EXECUTION_RECEIPT、SELFTEST及FINAL_REPORT，只有相應檔案存在且通過時才採認。

剩餘：inventor層缺檔；其他網絡的十年完整方法、所有家族的所有變體、pooled全網BC、完整外部效度仍未完成。當前entity resolution與CPC current均為回溯snapshot，不代表當年可得版本；官方release身分未認證。
''')
    write('2016_FULL_BENCHMARK_REPORT.md',f'''# 2016驗收報告：部分完成與明確例外

判決：{decision}。檔名保留master prompt的驗收項目名稱，不能解讀為FULL PASS。

| 網絡 | 已執行範圍 | 未完成／界限 |
|---|---|---|
| 受讓人共同受讓代理圖 | 全43,414節點、7,135邊；Burt/JS/PQ/ISH/RSH/BC/native二模與scenario | 非企業聯盟；部分擴充只在LCC或特定參數 |
| CPC group | 全163,939節點、8,339,697邊；二元Burt/P/Q/PQ | 類別非行為者；全JS/native及部分補充方法未執行 |
| CPC subclass敏感度 | 全665節點、42,309邊核心 | 分類階層敏感度，不替代group層 |
| 有向引用 | 5,624,578raw rows；歷史／內窗／時間順序filter分列；內窗exact BC | 歷史邊界僅觀測2016sources的outgoing；全歷史BC未執行 |
| 發明人 | DATA_BLOCKED | 本機搜尋未找到官方bulk；ODP需授權存取 |

CPC group有{pq['P_positive']:,}個P>0節點；PQ總和守恆對應{cv['global_unordered_distance2_pairs']:,}個距離2無序pair。獨立逐ego核對有明確degree樣本範圍，不冒稱每個hub皆第二套重算。

方法／網絡逐格狀態見METHOD_VARIANT_LAYER_STATUS.csv，共88個要求變體、704格；PASS_FULL僅指該格明確scope。未執行者保留NOT_STARTED、資料阻塞與不適用，不繼承其他方法PASS。
''')
    write('EXTERNAL_VALIDITY_REPORT.md',f'''# 外部效度：已完成的時間外專利產出部分

完成{external['usable_training_fits']}個訓練模型、{external['heldout_evaluations_scored']}次保留期評估。訓練特徵年2016–2021；以固定係數、train-only尺度與NB2 alpha，評估2022→2023、2023→2024、2024→2025。2025→2026缺資料，排除且不補零。

Poisson全共同母體baseline平均deviance={b.poisson_deviance_mean:.5f}，加PQ後={plus.poisson_deviance_mean:.5f}，下降{gain:.2f}%；MAE下降{mae:.2f}%。改善幅度小且跨樣本、年度與損失函數不一致。NB2保留不利的過度預測結果；不能由收斂或較好的訓練likelihood推論未來預測成功。

限制：只測下一年受讓人專利產出代理；未涵蓋全部forward citations、新CPC組合、共同發明與其他結果。未完整加入technology-field與其他原文控制；entity IDs由當前snapshot消歧，非vintage-safe。此部分完成不等於整體外部效度或因果效應獲支持。完整固定split、同母體比較及所有72次結果見external_temporal/EXTERNAL_TEMPORAL_REPORT.md與HELDOUT_EVALUATION.csv。
''')
    write('PROJECTION_BIAS_REPORT.md','''# 投影偏差與表示敏感度

2016同一assignee×patent資料已比較binary、count、fractional投影，並計算BC18 native二模。Native ES與binary全網ES在297個非孤立ego不同，但差異方向由ego-affiliation邊界的集合包含關係決定；這不是方法優越性的獨立證據。

Native與weighted projected ES不受相同單向不等式限制。見review/native_extended_review_evidence.json的weighted反例，以及projection_bias/BINARY_WEIGHTED_COMPARISON.csv。原文Figure/empirical replication與新專利樣本敏感度分開。

Opsahl native closure合格四路徑706,697條、六環關閉116,267條，全域0.1645217。Binary projected transitivity0.1039230；兩者分母不同，不能只以比率大小判定投影高估或低估。同一affiliation原始資料完整保存。

CPC group與subclass是不同分類階層；current與at-issue也有時間版本差異。大hyperedge及projected weights的分布已保存於cpc/group/，完整跨年native與各種投影仍待執行。
''')
    write('NULL_MODEL_VALIDATION_REPORT.md','''# Null model與穩健性狀態

已完成兩套各100draws的2016assignee診斷。

一模null保留binary degree；隨機化edge endpoints，因此不保留專利team超邊。二模null精確保留每件專利team大小與每位受讓人的affiliation數，卻不保留projected degree。兩者不可互相取代。參數、acceptance、lag1自相關、seed與全部draws已保存於null_assignee/與null_bipartite/。

二模null觀測projected edges=7,135，null mean=13,115.63；觀測P總量=71,265，null mean=718,563.14。這是指定null下的差異，不證明「結構洞存在」。單鏈有限draws及mixing限制保留；一模draws的三角形、P與transitivity具有代數相關，不當作獨立重複證據。Monte Carlo邊界機率附區間，不把端點標準誤0當作無不確定性。

跨方法比較已完成四種有效母體，各200次component bootstrap；它描述分量重抽樣下的不確定性，不消除所有網絡依賴。尚未完成citation-time、strength-aware、community-constrained等全部null，未據此作多重檢定的理論勝負選擇。
''')
    write('THESIS_METHODS_DRAFT_ZH.md','''# 方法章工作稿

本研究以美國2016–2025完整核准年度之非withdrawn utility grants為主要母體，研究對象為結構洞測量方法的構念、數學與經驗差異。AI×Decision僅保留為事先固定的補充子群；不使用MLP。

資料來自本機PatentsView格式bulk snapshot；主表9,454,161筆ID唯一，篩選後3,247,494件。壓縮檔、分區與分析產物均記錄SHA256、schema、coverage及join；官方release與取得鏈仍待確認，因此內容可重現性與來源認證分開。

共同受讓、共同發明、CPC共分類與有向引用分開建模，並保留原始二模incidence。共同受讓只是合作代理；CPC節點是技術類別。引用原始方向為citing→cited，反向版本只作明示的方向敏感度。負lag與unknown保留原始診斷，時間順序過濾另存。

每種算法依來源、公式、參考實作、獨立oracle、優化parity、實跑與review依序登錄。小圖包括孤立、單邊、星狀、clique、替代仲介、加權、有向與二模；全枚舉五、六節點簡單無向圖。固定degree下ES與P的等價性不當作獨立證據。

統計比較分別使用全部觀測節點、非孤立、degree≥2與P>0；null不補零。Tie-aware排名採average ranks，1/5/10% top sets納入boundary ties並保存實際大小。Constraint方向明示。Covariance分析保存七項完整矩陣、負交叉項與不同degree母體；不把高度相關誤當數學等價。

受讓人二元核心經2016驗收後，執行10年度、pooled及三／五年rolling共25窗。節點缺席、觀測孤立與Q未定義分開。時間外產出模型採固定訓練與未調參保留年度評估，包含degree/strength/既有產出基準。這些是代理結果與預測比較；不推論因果效果或觀測到的仲介行為。

此為可追溯工作稿；尚缺inventor資料、其他層十年全方法及部分控制／結果。未完成的階段不以既有部分PASS替代。
''')
    write('THESIS_RESULTS_DRAFT_ZH.md',f'''# 結果章工作稿：已完成證據

受讓人2016圖包含43,414個節點，其中37,261個孤立；只有6,153個非孤立與1,284個P>0節點。不同方法的有效母體差異，是解讀排序和相關的必要前提。

五、六節點枚舉支持二元無向且degree>0時ES=1+2P/degree。Constraint可在新增非ego連線後下降的數值反例已保存。這限制把所有分數當作同一構念的解釋，但不直接否定整個理論。

2016binary constraint的inverse-degree covariance share，在非孤立母體約95.25%，degree≥2母體約34.91%。這是特定樣本與明示歸因定義下的結果，不是所有網絡皆由degree主導的普遍結論。Count-weighted版本亦保留負共變異貢獻。

Native ES與binary投影ES有297個非孤立節點不同；其單向差異源自ego-affiliation邊界，不作效度優越宣稱。CPC group全圖Q/PQ的守恆及獨立小圖檢查通過。

受讓人25窗口核心已完成。時間穩定性的數值只從temporal_assignee的完成報告與selftest採認。下一年產出時間外比較中，加PQ的Poisson全共同樣本deviance下降約{gain:.2f}%，效果小且不一致；NB2出現不利過度預測。尚不能據此選定單一最佳測量或宣稱作者理論普遍成立。

完整跨網絡、發明人、其他後續結果及所有方法變體仍未完成；本文可用的結論限於列明的公式域、資料表示及驗證範圍。
''')
    write('SUPERVISOR_EXECUTIVE_SUMMARY_ZH.md',f'''# 教授討論摘要（2026-12-04）

目前判決：{decision}。已超過原先2016小型pilot，但未達整體研究完成門檻。

同名「結構洞」至少涉及不同問題：有多少未連接的聯繫對象組合（P）、是否被其他仲介者分享（Q）、非冗餘聯繫容量（ES）、周邊冗餘限制（constraint）、全網路徑依賴（BC／移除影響），以及角色、擴散與經濟objective。不能用一個顯著係數或多數決決定定義。

已完成25篇核心來源登錄、原式與反例、2016受讓人/CPC完整核心、受讓人十年25窗及時間外專利產出部分。不同有效母體會大幅改變constraint的variance解讀；ES與P在固定degree下是代數連結。新專利樣本的預測改善小且不一致，沒有單一方法全面勝出。

方法選擇：研究缺口數量用P並報degree；研究替代仲介者用P與Q並報；沿用constraint須附組成與分母；研究原始affiliation用native二模與投影敏感度；研究路徑依賴用BC／bypass／removal；角色與objective方法須另列假設。所有結論先限於觀測網絡機會，不能直接推論實際行為或利益。

待補：官方inventor bulk與release取得鏈、其他層的十年全方法、完整結果變數與控制、部分原文algorithm／reproduction缺口。主研究不再以AI×Decision為母體；MLP排除。

詳細文件：DECADE_BENCHMARK_REPORT.md、EXTERNAL_VALIDITY_REPORT.md、MATHEMATICAL_EQUIVALENCE_REPORT.md、METHOD_VARIANT_LAYER_STATUS.csv及review/。
''')
    write('WEBSITE_UPDATE_PAYLOAD.md','''# 教授網站更新內容草案（僅內容，未部署）

研究主題：結構洞測量方法之比較與效度驗證：以十年美國專利網絡為例。

研究進度：十年主母體3,247,494件非withdrawn utility grants；受讓人核心25窗口已計算，2016受讓人及CPC group完整核心、文獻原式與數學反例已整理。各方法量到不同構念，尚無單一最佳方法。外部效度目前僅完成下一年受讓人專利產出的固定時間外比較，改善小且不一致。

整體仍為部分完成：inventor資料與官方release認證待補，其他方法／網絡與結果尚未全部完成。此檔只有可審閱文字；沒有修改或部署既有教授網站。
''')
    write('ALGORITHM_LIMITATIONS_REPORT.md','''# 演算法與結論界限

逐方法／layer狀態為METHOD_VARIANT_LAYER_STATUS.csv。88個要求變體不能因家族中一個方法跑完就整組PASS。Inventor為具體DATA_BLOCKED；仍可實作但尚未執行的方法列NOT_STARTED，不能一律歸咎於外部阻塞。

受讓人25窗是binary O=1核心。CPC2016全PQ不代表CPC十年或所有native方法。HAM/HIS限LCC與登錄情境；MaxD受限objective不等於原Algorithm2；SHII報表疑點保留。SHCE僅dmax2未校準情境。BC18 node constraint sum明示為衍生聚合。Normalized constraint maximum保留作者conjecture狀態。

合成／library／原文數值／新樣本實跑是不同驗證門檻。回溯disambiguation、current CPC、未知release及citation observation date限制historical推論。相同年度兩個network的節點不是同類actor，不能強行合成排名。未完成完整外部效度與因果識別。
''')
    write('REPORT_BUILD_RECEIPT.json',json.dumps(dict(date='2026-12-04',status='SCOPED_REPORTS_GENERATED',overall=decision,windows=len(windows),yearly=len(annual),external_fits=external['usable_training_fits'],external_heldout_evaluations=external['heldout_evaluations_scored']),indent=2))
    print('SCOPED_REPORTS_GENERATED',len(windows))
if __name__=='__main__':main()
