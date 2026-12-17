# 離線監督程式操作手冊（SHB_OfflineSupervisor）

本手冊說明如何在**完全斷網**的情況下，讓本機持續計算 Structural Hole Benchmark 的 plugin 工作。
監督程式（supervisor）只使用本機 Python，不呼叫 Claude、任何 LLM 或網路；所有子程序啟動時都會封鎖 socket。

以下以 `S` 代表：

```
C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203\implementation_inventory_20261204\offline_engineering_20261207\offline_supervisor_20261208
```

所有指令都在 PowerShell 中執行，**不需要系統管理員權限**。

---

## 1. 第一次設定（只做一次）

先預覽，確認不會改動任何東西：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "S\supervisor\register_task.ps1" -DryRun -RunNow
powershell -NoProfile -ExecutionPolicy Bypass -File "S\supervisor\start_supervisor.ps1" -DryRun
```

第二行會產生 `S\logs\dry_run\DRY_RUN_*.json`，列出「如果現在啟動會排入哪些工作」，但不會啟動任何計算。

確認沒問題後，註冊排程工作並立刻啟動一次：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "S\supervisor\register_task.ps1" -RunNow
```

這會建立目前使用者的排程工作 `SHB_OfflineSupervisor`：

- 觸發條件：**目前使用者登入時**自動啟動。
- 權限：一般使用者權限（LeastPrivilege，等同 `/rl LIMITED`）。
- 沒有執行時間上限，使用電池時也不會停止；同時只允許一個執行個體。
- 執行內容：`pythonw.exe -B "S\supervisor\supervisor.py"`，在背景執行，不會出現視窗。
- 如果監督程式意外結束，每 5 分鐘重試一次，最多重試 3 次。

## 2. 啟動

正常情況下不需要手動啟動，登入後會自動執行。需要手動啟動時，可用以下任一方式：

```powershell
schtasks /run /tn SHB_OfflineSupervisor
# 或
powershell -NoProfile -ExecutionPolicy Bypass -File "S\supervisor\start_supervisor.ps1"
```

`start_supervisor.ps1` 會先清除尚未處理的 STOP 要求，再於背景啟動。
重複啟動是安全的：監督程式以 `S\state\supervisor.lock` 確保只有一個執行個體，第二個會直接以代碼 10 結束。

## 3. 安全停止

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "S\supervisor\stop_supervisor.ps1" -Wait 120
```

這個指令會建立 `S\state\STOP`，監督程式收到後會：

1. 停止派送新工作；
2. 結束正在執行的計算子程序。已完成的 chunk 都已寫入 checkpoint，下次啟動時會從最後一個 checkpoint 繼續，不會從頭算；
3. 寫入最後的 heartbeat 與佇列快照，然後結束；
4. 把 STOP 檔改名為 `STOP.consumed-<時間>`。

其他停止方式：

- 若也要讓**下次登入時不再自動啟動**，加上 `-Disable`：
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File "S\supervisor\stop_supervisor.ps1" -Wait 120 -Disable
  ```
  之後要恢復自動啟動，執行 `schtasks /change /tn SHB_OfflineSupervisor /enable`。
- 若以前景模式執行（`start_supervisor.ps1 -Foreground`），按一次 Ctrl+C 就是安全停止。
- 移除排程工作：`register_task.ps1 -Unregister`。這只會刪除排程，不會停止正在執行的監督程式。

**不要**直接在工作管理員中結束 python。這樣做雖然不會損壞資料（下次會從 checkpoint 續跑），但會留下過期的鎖檔與中斷的工作，需要等下一次啟動時才會自動修復。

## 4. 查看進度

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "S\supervisor\status.ps1"
```

輸出內容包括：

- 監督程式是否存活，以及 heartbeat 的時間。heartbeat 每 10 秒更新一次；若超過 120 秒沒有更新，會顯示警告。
- 目前狀態：`RUNNING`、`WAITING`、`IDLE`、`STOPPING`、`STOPPED` 或 `PAUSED_DISK_LOW`。
- 各狀態的工作數：`PENDING`、`RUNNING`、`DONE`、`FAILED_RETRYABLE`、`BLOCKED`。
- 正在執行的工作，以及各自的 RSS 記憶體用量。
- 已接受的正式結果數、已通過的 pilot 數、被 BLOCKED 的工作及其代碼，以及最新的佇列快照路徑。

原始檔案的位置：

| 檔案 | 內容 |
|---|---|
| `S\state\heartbeat.json` | 存活訊號、目前工作、是否防止睡眠、可用磁碟空間 |
| `S\state\progress.json` | 完整進度、已接受清單、BLOCKED 清單、準備階段被擋下的 cell |
| `S\state\queue.sqlite` | 工作佇列（只能讀取，請勿手動修改） |
| `S\logs\supervisor.jsonl` | 監督程式事件日誌，每行一筆 JSON |
| `S\logs\jobs\<job>\launch-NNN.out.log / .err.log` | 每次子程序的輸出 |

## 5. 重新開機、睡眠與闔上筆電

- **重新開機或登出後再登入**：排程工作會在登入時自動啟動監督程式。
  - 上次被中斷的工作（資料庫中仍標示為 `RUNNING`）會自動改回 `PENDING`，並從 checkpoint 續跑。
  - 過期的鎖檔會依 PID 與程序啟動時間判斷後自動取代。
  - 注意：必須**有人登入 Windows** 才會執行，停在登入畫面時不會計算。
- **閒置睡眠**：只要還有待做的工作，監督程式就會呼叫 `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`，防止系統因閒置而睡眠；全部做完後就會釋放。螢幕仍可以自行關閉。
- **闔上筆電或按電源鍵**：依照 Windows 電源計畫處理，程式無法阻止。
  - 若電源計畫設定為「闔上時睡眠」，計算會暫停，喚醒後自動繼續。
  - 睡眠的時間**不會**計入工作的 wall-time 上限：監督程式與計算程序都會偵測「時間大幅跳動但 CPU 幾乎沒有增加」的情況，把這段時間扣除，並記錄 `SUSPEND_GAP_CREDITED` 事件。
  - 若希望闔上時繼續計算，請在「控制台 → 電源選項 → 選擇闔上螢幕時的行為」中，把「接上電源」設為「不執行任何動作」，並接上電源。
- **斷電或當機**：已寫入的 checkpoint、接受紀錄與收據都是原子寫入，不會被寫壞。下次登入時會從最後一個完整 checkpoint 繼續；已被接受的 cell 不會重算，也不會被重複接受。

## 6. 磁碟空間不足（PAUSED_DISK_LOW）

若 `S` 所在磁碟的可用空間低於 10 GB，監督程式會：

- 停止派送新工作。正在執行的工作會繼續完成。
- 把狀態設為 `PAUSED_DISK_LOW`，照常寫入 heartbeat，並每 5 分鐘重新檢查一次。

它**絕不會**為了騰出空間而刪除已接受的結果或受保護的檔案。請手動釋放空間（例如清空資源回收筒、移走其他資料夾），空間恢復後會自動繼續。

監督程式自動做的磁碟維護只有以下兩項：

- cell 被接受後，刪除該 cell 的 chunk checkpoint，保留最終結果、收據與 oracle 報告。
- 未被接受的 cell 只保留最新兩個 manifest 版本的 checkpoint，較舊的會被刪除。

失敗的嘗試會保留日誌與收據。

## 7. 收據與結果放在哪裡

| 位置 | 內容 |
|---|---|
| `S\cells\<method>\<window>\vNNN\` | `CELL_MANIFEST.json`（雜湊綁定）、`RESOURCE_PREFLIGHT.json`、`PRE_RUN_CONTRACT.json`；被擋下時為 `BLOCKED_RECEIPT.json`（含代碼） |
| `S\attempts\<method>\<window>\<run_id>\` | `EXECUTION_RECEIPT.json`（雜湊、時間、峰值 RSS、oracle 結果、附加輸入的 sha256）、`FAILURE_RECEIPT_NNN.json`、`results\`（`RESULT_ROWS.jsonl.gz`、`RESULT.parquet`、`ORACLE_REPORT.json`） |
| `S\accepted\<method>\_pilot\<plugin>-<param>\PILOT_ACCEPTANCE.json` | 2016 pilot 兩次獨立執行結果相同的證明 |
| `S\accepted\<method>\<window>\ACCEPTED_PRODUCTION_RESULT.json` | 正式接受紀錄，只寫一次、永不覆蓋。同資料夾內有結果複本與 oracle 報告；同時記錄壓縮檔的 sha256 與未壓縮標準內容的 sha256 |
| `S\logs\job_receipts\<job>__launch-NNN.json` | 監督程式對每次子程序的收據，含結束代碼、結果狀態與 BLOCKED 代碼 |
| `S\evidence\UPDATED_RUN_QUEUE_OFFLINE_<UTC時間>_<列數>.csv` 與 `_RECEIPT.json` | 新增式佇列快照：原始佇列不會被修改；P0/P1 已接受的 50 列與歷史重用的 275 列原樣保留，不重複計算 |
| `S\logs\prepare\PREPARE_SUMMARY_*.json`、`S\registry\LANE_METHOD_DECISIONS_*.csv` | 準備階段摘要，以及各方法是否符合登記閘門的決定 |

## 8. 結束代碼與處理規則

| 代碼 | 意義 | 監督程式的處理 |
|---|---|---|
| 0 | PASS | 標示為 DONE；若是接受工作，會觸發佇列快照 |
| 2 | ORACLE_FAIL（獨立驗算不通過） | BLOCKED，不重試，其他工作照常進行 |
| 3 | GATE_FAIL（雜湊、綁定或閘門不符，包含網路存取企圖） | BLOCKED，不重試 |
| 4 | RESOURCE_EXCEEDED（超過 4 GB RSS、1800 秒 wall 或 1800 秒 CPU） | BLOCKED，不重試 |
| 5 | TRANSIENT_IO（檔案被暫時鎖住等狀況） | 最多重試 3 次，間隔逐次加倍；仍失敗則 BLOCKED（`TRANSIENT_IO_RETRIES_EXHAUSTED`） |

BLOCKED 的工作不會自動重跑。若要重跑，需要先修正原因（例如換新版 plugin）。輸入改變後會自動產生新的 manifest 版本，新版本會重新排入佇列，舊版本則標示為 SUPERSEDED。

## 9. Plugin 介面補充

- 若 plugin 定義了 `attach_domain_inputs(graph, window_id)`，它會在圖載入後、`domain_check` 之前被呼叫，Burt 系列與共現系列都一樣。附加輸入的檔案路徑與 sha256 會記錄在 manifest 與執行收據中，執行前也會重新驗證。
- `UNIT_LEVEL` 的處理方式：
  - `node`：分 chunk 呼叫 `compute_chunk`，可續跑。
  - `edge_list` 或 `pair`：呼叫一次 `graph_level`。
  - 若未宣告 `UNIT_LEVEL`，則由 `graph_level` 的回傳值決定。
