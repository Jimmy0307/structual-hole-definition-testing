# Structural Hole Benchmark V4.1：有界恢復報告

R2 Run：`C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203\implementation_inventory_20261204\offline_engineering_20261207\offline_supervisor_20261208\v4_disagreement\runs\v4_20261214_r2`。R1 僅唯讀使用；P4 Queue、Supervisor 與 Accepted／Reuse 基線未修改。
R1 manifest 570/570 項通過 SHA 與大小核對；103 個 PASS unit 的 515 個 unit artifacts 在 R2 逐項保持相同雜湊。

## 五格恢復結果

| Unit ID | Network / window | 結果 | Child exit | 秒 | Peak RSS MiB |
|---|---|---:|---:|---:|---:|
| `facd583faf65d1a98ed8` | Assignee projection / 2016 | PASS | 0 | 0.261 | 343.6 |
| `9c394c0f6fe8bf30aec6` | Assignee projection / 2019 | PASS | 0 | 7.408 | 668.9 |
| `e4dd938c12cb580aca50` | Assignee projection / pooled 2016–2025 | PASS | 0 | 33.190 | 1822.7 |
| `f3cb080ff32e7ce0deb2` | Directed citation / Rolling3 2019–2021 | PASS | 0 | 41.274 | 1507.9 |
| `1a61e78e03056922fece` | Directed citation / Rolling3 2023–2025 | PASS | 0 | 44.879 | 1565.4 |

每格只恢復一次；最高 RSS 與各格 runtime 均低於原 4 GiB／1,800 秒限制。R2 不因成功而更改 R1 原始失敗 checkpoint 或 receipt。

## 根因判讀

四筆 R1 BrokenPipe 的歷史記錄只有 `WinError 109`，沒有 worker exit code、child traceback 或逐單元 stdout/stderr；因此無法事後唯一判定 worker 提前退出原因。RAM gate 為 15–17 GB，R1 沒有 RESOURCE_BLOCKED 標記；不得歸因為 OOM。R2 regression 以 spawn worker 無 payload 離開重現 EOF，並驗證新 executor會保留 IPC exception 與 child exit code。五次恢復 child exit code 均為 0。

R1 Assignee 2016 在 checkpoint 原子替換收到 WinError 5。R2 使用 Windows 不允許 delete-share 的開啟 handle 重現 PermissionError；最小修補使用唯一暫存名並對替換錯誤作有界重試。回歸證明鎖定時舊 checkpoint 未變、解除 handle 後替換成功；歷史 handle 的持有人仍不可追溯。

第一次 R2 recovery 啟動在 import 階段失敗，未建立 attempt ledger、未執行任何 unit；已保存 launch-failure receipt。五格後續只執行一次。計算與聚合完成後，第一次最終封裝因 receipt 子目錄路徑錯誤而中止；此後只執行唯讀驗收與封裝，沒有重跑 unit。

## 最新 pipeline 核對

彙整後 analysis units：108/108 PASS，0 BLOCKED。Pipeline integrity audit=PARTIAL；其 PARTIAL 來自 method-direction coverage 與 clustering/community 研究限制，非 unit 執行失敗。按使用者條件，V4 計算判定為 `V4_ANALYSIS_COMPLETE`；P4 仍為 `BENCHMARK_PARTIAL_WITH_BLOCKERS`。
