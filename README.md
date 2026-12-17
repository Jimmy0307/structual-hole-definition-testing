# 專利結構洞：換一種算法，答案會不會換

只用美國專利資料，比較 50 種「結構洞」算法會不會給出相同答案。
這個 repo 只放**純專利**的結構洞研究；論文文獻的研究、企業配對與雙層模型的研究都不在這裡（分界見 [`docs/研究分類地圖.md`](docs/研究分類地圖.md)）。

## 結論

1. **算法不能互相替代。** 最常用的 Constraint 和新方法 Q 各選 10 個關鍵技術，2017–2025 連續九年沒有一個相同。
2. **差異有規律。** 加總型的方法（P、Effective Size、RSH 總分、PQ）都在看「往來對象多不多」；Q 看的是「能不能被別人取代」。
3. **在技術網絡上，Constraint 幾乎等於數連線數**（名次相像度 0.997）。公司合作網絡上沒有這麼高（0.76），所以不能推到所有網絡。
4. **洞找得到，也列得出來。** 2017 年技術之間有 169,066 個洞，公司之間有 76,439 個。
5. **還不能說**哪一種方法最好，也不能說已經找到真正的創新機會。

完整說明：[`docs/結論.md`](docs/結論.md)。限制：[`docs/限制與未完成.md`](docs/限制與未完成.md)。

## 怎麼重現

需要 Python 3.14（建議 16 GB 以上記憶體）。算好的年度資料已經放在 `data/annual`，不必下載原始檔。

```bash
git clone https://github.com/Jimmy0307/structual-hole-definition-testing.git
cd structual-hole-definition-testing
python -m venv .venv
.venv\Scripts\activate            # macOS / Linux：source .venv/bin/activate
pip install -r requirements.txt

python -m pytest                  # 用原始論文印出的例題檢查公式
python run.py all                 # 全部 25 個時段：計算 → 核對 → 結論
```

在 32 核心、33 GB 記憶體的電腦上，`run.py all` 約 15 分鐘（`--workers 4`）。記憶體不夠就用 `--workers 1`，會比較久。

| 指令 | 做什麼 | 產出 |
|---|---|---|
| `python run.py measure` | 每個時段、每個節點算全部方法 | `results/scores/` |
| `python run.py verify` | 和原研究的正式結果逐點比對 | `results/verification.csv` |
| `python run.py conclude` | 重算簡報上的 96 個數字、列出所有洞 | `results/conclusions.csv`、`results/hole_lists/` |
| `python run.py conclude --full-lists` | 另外寫出十年合併的 171 萬個公司洞 | 兩個 CSV，約 350 MB |
| `python run.py raw` | 從 PatentsView 原始檔重建 `data/annual` | 見 [`docs/資料來源.md`](docs/資料來源.md) |

## 核對結果

| 檢查 | 結果 |
|---|---|
| 網絡的點、連線、次數（25 個時段 × 2 種網絡） | 和原研究完全相同 |
| 每個方法、每個時段、每個節點的分數 | 1,471 項比對全部一致，最大誤差 4e-11 |
| 簡報上的數字 | 97 個全部重算；94 個和簡報相同，3 個是簡報寫錯，已更正（見 `docs/結論.md` 第六節） |
| 原始論文印出的例題 | 全部算出相同數字 |

有 155 個組合沒有比對，多半是公司網絡多年合併、記憶體需求太大的項目；清單在 `results/verification_not_compared.csv`。

## 檔案在哪

| 位置 | 內容 |
|---|---|
| `patent_holes/` | 乾淨版程式，依步驟一檔一事：建資料、建網絡、算方法、核對、列洞、結論 |
| `tests/` | 測試：原始論文的例題、小網絡逐一列舉、資料檢查 |
| `data/annual/` | 十年的年度網絡資料 |
| `reference/` | 原研究的正式結果，用來比對；含 2,907 次計算清冊和 7,507 組比較 |
| `results/` | 這套程式重算的結論、名單、洞的清單 |
| `docs/` | 結論、方法與公式、資料來源、限制、研究分類地圖 |
| `slides/` | 給教授的投影片 V4.7 和圖 |
| `original_engine/` | 當初產生正式結果的程式與報告，只供查證 |
| `tools/` | 維護用：從原始研究資料夾整理出 `reference/` 和 `original_engine/` |

## 資料授權

專利資料來自 [PatentsView](https://patentsview.org/)（USPTO），授權 CC BY 4.0。原始論文的截圖有版權，沒有放進來。
