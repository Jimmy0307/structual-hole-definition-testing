# Structural Hole Benchmark：離線全量執行報告（2026-12-08）

本報告的 sidecar 路徑記為 `S`：
`C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203\implementation_inventory_20261204\offline_engineering_20261207\offline_supervisor_20261208`

## 狀態旗標

| 旗標 | 結果 | 依據 |
|---|---|---|
| OFFLINE_SUPERVISOR_READY | **是** | 以排程工作執行，不需要 Claude 或網路；185 項測試全部通過 |
| OFFLINE_TEST_PASS | **是（程序層級）** | 所有計算程序都封鎖了 socket 與 DNS；**沒有**實際拔除網路卡測試（見第 11 項） |
| BATCH_RUNNING | **否，本批已完成**；監督程式仍以 IDLE 狀態常駐 | 可執行的工作都已做完，目前沒有待算的 cell |
| ACCEPTED_PRODUCTION_RESULTS | **新增 408 筆** | 17 個方法 × 24 個窗口，oracle 全部 PASS |
| BLOCKED_REQUIRING_METHOD_DECISION | **是** | 本車道仍有 22 個方法、528 個 cell 等待方法決策 |
| EXECUTABLE_SCOPE_COMPLETE_WITH_BLOCKERS | **是** | 在凍結契約下可執行的範圍已全部完成 |
| BENCHMARK_COMPLETE | **否** | 佇列仍有 10,289 個 BLOCKED（大多是網絡層尚未建立指紋） |

## 1. 監督程式與啟動方式

- **排程工作 `SHB_OfflineSupervisor`**
  - 目前使用者登入時自動啟動，一般權限，沒有時間上限。
  - 執行 `pythonw.exe -B S\supervisor\supervisor.py`。
- **持久化與續跑**
  - 佇列存在 SQLite：`S\state\queue.sqlite`。
  - 以鎖檔保證只有一個執行個體；每 10 秒寫一次 heartbeat。
  - checkpoint 與收據都原子寫入；中斷後從最後的 checkpoint 冪等續跑。
- **失敗處理**
  - 只有暫時性 I/O（檔案鎖、檢查點競爭）會重試，最多 3 次。
  - formula、oracle、fingerprint、schema、cohort、資源上限的失敗一律記為 BLOCKED，並記錄原因，不重試。
- **資源**
  - 磁碟剩餘少於 10 GB 時暫停派送新工作。
  - 有待做工作時防止系統閒置睡眠。
- **手動啟動：** `schtasks /run /tn SHB_OfflineSupervisor`。
- **操作手冊：** `S\docs\OPERATOR_GUIDE_ZH.md`。

## 2. 可呼叫方法登錄表（Callable Registry）

`S\registry\CALLABLE_REGISTRY_20261208.csv`（39 列，對應本車道的 39 個方法）

- **CALLABLE：17 個**
  - Burt 家族 10 個：constraint_count、constraint_fractional、constraint_maximum_conjecture_binary、constraint_minimum_binary、dyadic_component、inverse_degree_effect、normalized_constraint_binary、redundancy、three_term_decomposition、triadic_quadratic_components。
  - 拓撲 2 個：articulation、bridges。
  - 共現 5 個：association_strength、O_over_E_independence、cosine、Jaccard、inclusion_index。
- **BLOCKED_REQUIRING_METHOD_DECISION：22 個**
  - 21 個 registry 狀態為 BASELINE_STATUS_CARRIED_OR_EXCEPTION 或受限狀態。
  - `tie_concentration_effect`：registry 閘門通過，但參數未凍結（count 或 fractional 權重未定）。在二元圖上它等於 1/k，與 inverse_degree_effect 相同。

每個 plugin 都匯入原始 native 程式（路徑與 sha256 已比對 registry），並附有獨立 oracle 與測試：`S\methods\`、`S\tests\`。

## 3. 已驗證的網絡輸入清單

`S\registry\VALIDATED_NETWORK_INPUT_MANIFEST.csv`，共 206 個「層 × 窗口」：

- **已建立並指紋化（29）：** assignee binary core 的 25 個窗口，以及 subgroup 標籤列。
- **定義已凍結、輸入在本機、可以建立（175）**
- **定義未凍結（2）：** matched controls、all-category universe。
- **原始輸入：** 13 個 ZIP 的 SHA-256 全部相符，沒有缺漏。

## 4. 更新後的 12,997 格佇列

`S\evidence\UPDATED_RUN_QUEUE_OFFLINE_20261207T205333740439Z_12997.csv`（sha256 `168535a3…f057`）

| status_after_offline | 數量 |
|---|---|
| ACCEPTED_PRODUCTION_RESULT | 458（原有 50 筆，**未重算、未重複計數**，加上本次新增 408 筆） |
| REUSE_ACCEPTED | 275（未變動） |
| NOT_APPLICABLE | 1,975 |
| BLOCKED | 10,289 |

P1 原始佇列檔沒有被修改，sha256 `af04f64e…dc43` 與修改前相同。

## 5. 批次啟動收據

`S\evidence\BATCH_LAUNCH_RECEIPT_20261208.json`

## 6. PID 與排程工作

| 項目 | 值 |
|---|---|
| 排程工作 | `SHB_OfflineSupervisor`（XML：`S\logs\task\SHB_OfflineSupervisor_20261208T034355.xml`） |
| 監督程式 | 目前 PID 27100（pythonw.exe，父程序是 Task Scheduler 的 svchost，與 Claude 無關） |
| 先前的 PID | 43896、39048，都是正常停止，用來修正程式 |

## 7. 已接受結果數

- 本次新增 **408** 筆 production 結果：17 個方法 × 24 個窗口。
- 另有 2016 pilot：每個方法跑兩次，輸出 SHA 必須完全相同，才放行其他窗口。pilot **不算入** production。
- 驗證結果：
  - oracle 408／408 PASS，最大絕對誤差 5.2e-14；
  - 1,224 個輸出檔重新雜湊比對，0 不符。
- 結果位置：`S\accepted\<method>\<window>\`。每個 cell 都有 `ACCEPTED_PRODUCTION_RESULT.json`，綁定佇列列、來源、cohort、網絡指紋、程式與輸入的 hash、資源檢查與 oracle。

## 8. checkpoint 與續跑狀態

- 佇列：`S\state\queue.sqlite`。
- 進度：`S\state\progress.json`。
- 每個 cell 的 checkpoint 位於 `S\attempts\...`；cell 被接受後會刪除其 checkpoint。
- 目前 DONE 922、BLOCKED 649，沒有待做工作。
- BLOCKED 的明細：
  - 644 筆是新版 manifest 取代的舊版工作（SUPERSEDED），對應的 cell 已用新版程式接受；
  - 5 筆是修正前的舊失敗，同樣已被新版取代並接受。

## 9. 資源用量與上限

| 項目 | 上限 | 實際 |
|---|---|---|
| 每個 cell 的 RSS | 4 GB | 最高 1,019 MB（constraint_fractional，pooled 窗口） |
| 每個 cell 的 wall／CPU | 1,800 s | 最長 44 s；全部執行合計 3,664 s |
| 並行數 | 4（RAM 預算 20.4 GB） | 4 |
| 磁碟 | 剩餘少於 10 GB 時暫停 | 用掉約 3 GB，目前剩 33.5 GB |

## 10. 阻擋登錄表（Blocker Register）

`S\registry\BLOCKER_REGISTER.csv`，總數合計 12,997。主要阻擋：

| 原因 | cell 數 |
|---|---|
| 網絡層尚未建立指紋 | 6,344 |
| 方法閘門未過，且網絡層缺失 | 2,947 |
| 方法閘門未過（assignee 網絡） | 411 |
| 本車道需方法決策 | 504 + 24 |
| JS7 在 CPC subgroup 上的資源阻擋（依指示保留） | 50 |
| assignee 變體缺指紋 | 7 |
| COHORT | 2 |

## 11. 離線就緒測試收據

`S\evidence\OFFLINE_READINESS_TEST_RECEIPT_20261208.json`

1. **第一批新的 accepted cell：** PASS。
2. **與 Claude 工作階段無關：** PASS。
3. **停止與續跑：** PASS。實際正常停止並重啟 2 次，狀態保留，沒有重算或重複接受。
4. **無網路執行：** **程序層級 PASS**。所有計算程序都封鎖 socket 與 DNS；plugin 嘗試連網會以代碼 3 失敗，且不重試。

限制：本工作階段**沒有**實際拔除網路卡，因為那會中斷控制中的工作階段。真正斷網的執行會在電腦離線時發生。

## 12. 查看進度與安全停止

```powershell
# 查看進度
powershell -NoProfile -ExecutionPolicy Bypass -File "S\supervisor\status.ps1"
# 安全停止（下次會從 checkpoint 繼續）
powershell -NoProfile -ExecutionPolicy Bypass -File "S\supervisor\stop_supervisor.ps1" -Wait 120
# 停止，而且下次登入時不再自動啟動
powershell -NoProfile -ExecutionPolicy Bypass -File "S\supervisor\stop_supervisor.ps1" -Wait 120 -Disable
```

請不要在工作管理員直接結束 python。

## 本輪修正過的問題（都已加回歸測試）

1. 7 個 plugin 的 native 相對路徑解析錯誤，導致第一次 prepare 時被遺漏，而且沒有出現在阻擋計數中。兩者都已修正。
2. 獨立審查提出的缺陷：
   - 收據與 checkpoint 的原子寫入；
   - 毀損 checkpoint 的隔離與重算；
   - 用 RSS 峰值判斷資源上限；
   - accept 階段重新檢查所有閘門；
   - pilot 鍵包含程式與輸入的 hash；
   - 暫時性 I/O 只限檔案鎖與 checkpoint 競爭；
   - 睡眠時間的扣除方式。
3. dyadic_component（pair 層級）原本缺少 graph_level。
4. 刪除 checkpoint 遇到唯讀屬性時會失敗；現在改為盡力刪除，失敗時記錄，不會影響接受結果。

## 需要研究者決定的事

1. **tie_concentration_effect：** 權重語意要用 count 還是 fractional？決定前，這 24 格維持 BLOCKED。
2. **constraint_fractional 的網絡綁定：** 權重由已 hash 的 `INCIDENCE.parquet`，依 `weighted_projection.py` 的 1/(團隊人數 − 1) 規則現場推導。registry 已定義此變體，但沒有獨立凍結的 fractional 邊檔，收據改以輸入與程式的 hash 作為綁定。請確認是否接受。
3. **其他 21 個方法：** registry 狀態為例外或受限，需要逐一做方法決策。
4. **建立網絡層：** 要解除 6,344 格「網絡層缺指紋」，需要建立 CPC、citation、inventor 等層。部分網絡層（CPC subgroup rolling 與 pooled、citation rolling5 與 pooled）超過先前 1.5–2 GB 的記憶體上限，需要決定是否提高上限或改為分塊建立。

## 斷網前請確認

- **闔上筆電：** 程式只能防止「閒置睡眠」。若要在闔上時繼續計算，請接上電源，並把「控制台 → 電源選項 → 闔上螢幕時」設為「不執行任何動作」。
- **登入：** 排程工作只在 Windows 有人登入時執行。

本輪沒有做跨方法的數學推廣，也沒有 push、merge 或修改任何 P0／P1 檔案。保護檔完整性在執行前後都是 PASS。
