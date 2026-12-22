# TODO — 目前狀態

記錄專案目前的待辦、已知問題與想法。標記：【直接做】使用者點名就能動手；【先討論】會改架構／輸出格式／引入新工具或方向未定；【使用者】需使用者自己操作。維護規則見 `CLAUDE.md`。開工前讀下面的「目前狀態」；使用者點名待辦時再讀該項，「已知問題／限制」與「想法」在相關工作時再查。

## 目前狀態
- 引擎 1.7.0（3 人局 `leafRollout` 預設 40、正式模型 `3p-v4`）、規則版本 2；4 人局以 `4p-v2` 模型＋`leafRollout` 40 的 MCTS 為天花板，模型本身不再投入（見「機器學習」）。
- 手寫策略的 4 人局職業卡金幣權重剛調完並重測（分析文件 9.3、9.4）；回放頁「逐步看搜尋」視窗（含深度、超出設定次數的繼續模擬、選擇軌跡、UCT 欄）已完成。
- 進行中／下一步：待辦 22（用新手寫策略重產生 4 人局訓練資料）、待辦 3（手寫策略弱點）；待辦 20 需使用者在 Windows 實測。
- Windows CI 的 `Engine_Info_File_Matches_The_Code` 失敗是換行符號（CRLF）造成，修正已在 PR 等 CI 驗證。

## 待辦

3 人局已照 4 人局步驟做完（分析文件 10.14）；其餘 3 人局議題（調參、`exploration`、手寫策略）仍先擱置，記在下方「擱置」。

2. 【已結案 2026-12-22】cheap-engine 的弱點不再追（分析文件 9.6）：用現行預設重跑陪練，第 3 階以上建築 cheap 每局約 0.31 座、MCTS 約 0.85 座（弱點仍在），但平均總分 cheap 36.1 對 MCTS 35.1、大型加成只差 0.5 分，貨爛掉也沒少分；加分、減產、倉庫等參數實驗都無效（9.1、9.2、9.5）。若要再追，只剩逐決策比較前 4 回合職業選擇（節奏），預期收益低。
3. 【先討論】手寫策略其他方向：corn-shipper 的 Settler 估值已調（`settlerCornOffer` 4 人局 3，分析文件 9.5，勝率 14.3%→17.1%，MCTS 沒變弱）；剩下：premium 避開被搶種植園的做法（前期不搶玉米的實驗沒有幫助）；corn-shipper 其他估值（玉米價值、其他種植園）無影響。
4. 【先討論】MCTS 擴充（分析文件第 5、10.7、10.8 節）：加大模擬次數已量過，300 對 600 打平（49.2% 對 49.6%）、300 對 1200 只多 5.0 個百分點（不顯著、平均分 +1.4、時間 4 倍），搜尋大致飽和，瓶頸在價值模型；動作空間也沒有大到搜不動（建築師平均 8.6 個動作、每個動作約 47 次模擬，沒有動作完全沒被訪問）。剩下可做：(a) rollout 的職業選擇不再完全隨機（單純加偏好已證實較差，有希望的做法接近雙頭網路，證據弱，暫緩）；(b) 想要最強設定時 `simulations` 設 1200（4 倍時間換小幅度的可能進步）；(c) 搜尋樹重用在現有介面做不到（第 5 節）。
5. 【直接做】Dashboard 擴充：「策略模擬」頁加續跑；模擬重播可加兩局並排。

### 機器學習（`ml/`，分析文件第 10 節，模型總表 `docs/models.md`）
**結論（2026-12-03）：4 人局以 `4p-v2` ＋ `leafRollout` 40 為天花板，模型本身（樹／葉、資料、特徵、自我對戰）不再投入；待辦 12 的截短實驗與待辦 6、10 只在想換槓桿時才做。**目前：4 人局 v2／v3（LightGBM）同時間對原版 MCTS 約 65%／32%、對手寫 91～95%，第二輪自我對戰（v3）沒有再進步；手寫資料多打局數沒用，加大模型同模擬次數略強（10.4）；MLP v2（PyTorch）與 LightGBM v2 一樣強；`leafRollout` 40 對原版 MCTS 77.3%（待辦 8）。工具：ML UI（Streamlit，進入點 `ml/ui.py`、各頁 `ml/mlui/`，另外啟動；左側導覽 建立排程／訓練資料／估值模型／AI 分析／排程佇列／單項工作（舊版）三頁／hash 說明／版本控管）、背景工作、`.meta.json`、Dashboard 估值模型下拉選單、RunPod 腳本（`docs/runpod.md`）都已完成。

6. 【先討論】特徵版本 2（82 個衍生特徵）已驗證**沒有進步**（分析文件 10.6：`4p-f2-a` 對 `4p-v1` 同桌 46.2% 對 48.3%，對原版 51.0%），流程停在 (c)，沒做自我對戰與 `4p-f2-b`。特徵版本 2 的程式與資料格式保留（舊版並存）；4 人局想再進步要換槓桿：加大搜尋（待辦 4）或雙頭網路（待辦 10）。
7. 【先討論】要不要把 4 人局模型（v2）設成 `mcts` 的預設（改了第 5、7、9 節含 MCTS 的 4 人局數字都要重跑）。
8. 【先討論】價值模型診斷（決定要不要做待辦 10）：靜態估值很難預測「打完剩下的局」，需要往前看（分析文件 10.9～10.13）。`leafRollout` 讓動作排序只略好、卻解釋不了 +20 個百分點的來源，原因待查（可試比隨機更好的 rollout 策略）；D3 多次重打平均當低雜訊標籤價值有限；MCTS 自我對戰延續的雜訊成本高，之後再說。
9. 【使用者】「建立排程」頁（舊名流程排定）已改成「新增走彈出卡、頁面只顯示唯讀的詳細資訊」（資料、訓練、對戰都可以有多個項目；工作順序＝所有資料，再每個模型接著跑它自己的對戰；失敗整條停止）：請在你的電腦排一條多資料、多模型的管線實測（特別是 Windows）。
11. ML UI「AI 分析」頁（`ml/llm.py`）：已做 Gemini＋Claude（Claude 預設不啟用，每家一條對話、分頁並排、可單獨重送）。待辦：(a) 每家各自的前情提要與系統指示（共用／附加／取代）；(b) OpenAI 相容轉接器；(c) 對戰結果檔（`results/*.json`）納入分析（建議 Runner 新增選項輸出精簡摘要，引擎次版本 +1）；(d) 串流顯示、對話存到 `ml/local/`。尚未用真的金鑰試過（只用假的 HTTP 測試），端點與預設模型名稱（`gemini-2.5-flash`、`claude-sonnet-5-5`）是依記憶寫的，第一次實測要確認。
12. 【先討論】大模型過擬合診斷（本機 `r1600-l256`：訓練 0.3708／驗證 0.4330）：加大容量不划算（`docs/models.md`）。待決定：(a) 截短實驗——模型只留前 300／500／800 棵、各打同一組對戰（≥1000 局），做成 `tools/` 工具或 ML UI 按鈕二選一；(b) 訓練加 `early_stopping` 最小改善門檻（新增訓練參數要同步 `fingerprint.LGBM_OPTIONS`、hash 說明頁）；(c) 降低容量（`num_leaves`、`min_data_in_leaf`、`lambda_l2`）。另待做：同時間對戰各 960 局；對戰紀錄記每座位耗時。
13. 【選做】ML UI 模型分析的後續：多圖比較再加 loss 曲線疊圖、分段 MSE 折線、對各對手的分組長條圖、特徵家族並排；校準圖（用 `4p-v3` 試作：ECE 0.012，校準良好、前期強勢局面略樂觀，價值有限，要做就在訓練時記錄驗證集預測的分箱、只有新模型有）；MLP 的訓練 loss（每輪結束後整份訓練集的 loss，與 LightGBM 的記錄方式要一致）；舊模型事後補算訓練 loss（需要資料檔還在）。
15. 【直接做】ML UI 舊的單項工作三頁（模擬對局採樣、模型訓練/蒸餾、對戰驗證）退場：先把獨有功能搬走——設定檔管理（列出、刪除、只存不執行）做成「管理」分組的「設定檔」頁；訓練參數說明表放進訓練彈出卡或「說明」分組；逐項比對舊頁面與排程彈出卡的檢查（同名檔案配方比對、工作要用的檔案不能覆寫）——再從導覽拿掉三頁、舊網址 `?page=data`／`train`／`match` 轉到建立排程、刪掉 `mlui/data.py`／`train.py`／`match.py` 的表單與測試。

16. 【直接做】ML UI 對戰的自動檔名加局數（`-g<局數>`，局數不是預設值時）：現在檔名由「模型、模擬次數、leafRollout、對手、種子」組成，同設定同種子重打 960 局會撞到 240 局的結果檔（`mlui/common.py` 的 `match_default_name`）；目前的做法是改種子（同種子的前幾局與舊結果是同樣的對局，不是獨立樣本）。
17. 【直接做】ML UI 模型的對戰紀錄表加「刪除這筆紀錄」（現在只能整個刪模型或手改 `.meta.json`／`ml/local/match-records/*.matches.json`），結果檔已被刪掉的紀錄標「結果檔已刪」（現在照常顯示、照常計入「原版MCTS勝率」）。
18. 【直接做】多圖比較前三個子頁（`modelmeta.comparison_rows`）局數相同時取較早的一筆，清單、並排表與 loss 對勝率（`common.best_vs_default`）取較晚的一筆，統一成較晚的；同條件內局數差很多時（例如 240 對 960）在圖上標局數或提示。
19. 【選做】「建立排程」的訓練資料表目前只能用「我的最愛」篩選、不能直接加星號（星號只在「訓練資料」「估值模型」頁設定）；舊的「模型訓練/蒸餾」頁的資料表沒有我的最愛。
20. 【使用者】Windows 實測（都只在 Linux 驗證過）：`ml\update.cmd`（含從 ZIP 轉成 git 資料夾後的第一次更新）、產生資料時 Runner 直接寫 `.bin.gz`（`--dump-gzip`）與 `python ml/positions.py compress`、「匯入／匯出」頁（尤其「上傳檔案」來源：自動測試不能操作上傳元件，只測了「輸入路徑」）；有問題把畫面訊息貼回來。
21. `docs/models.md` 與 README 的模型勝率數字沒有用「局數最多的一筆」規則重算（`python3 ml/model_report.py` 可取數字）；README 模型表要放規則版本 1 或 2 的數字也待確認。
22. 【先討論】用新的手寫策略重新產生 4 人局訓練資料（進度 2026-12-18，建立在 PR #99 的 corn-shipper `settlerCornOffer` 3 之上、引擎 1.6.0）：已在容器內做完 (a)(b)——`ml/data-configs/4p-hand-a/b/c`、`4p-random` 用目前預設（`--dump-rate 0.01 --dump-gzip --feature-version 1`）重產生到 `results/ml/`（各 2 萬局，列數 47～61 萬；只有含 corn-shipper 的 `4p-hand-b` 因 #99 變了，其餘三份與 #99 之前相同），並訓練 `ml/local/models/4p-v1-newhand`（參數同 `4p-v1`：400 棵、63 葉、lr 0.05、min-leaf 200；驗證 MSE 0.0613、R² 0.590，舊 `4p-v1` 為 0.0699／0.532，驗證集不同不能直接比）。**這些檔都在容器內、容器回收就沒了（`results/`、`ml/local/` 被 git 忽略）；要用請在本機或 RunPod 照同樣指令重跑（資料約 2 分鐘、訓練約 2 分鐘）。** 本項沒動程式、不進版（版本由 #99 進 1.6.0）。#99 之後若再改 4 人局手寫策略，這批資料要重產生。待做（成本高，建議 RunPod）：(c) 用新 v1 模型改 `ml/data-configs/4p-selfplay-v1.json` 的 `valueModel` 走自我對戰（`leafRollout` 40）再訓練 v2 型模型；(d) 新模型對 `4p-v2`＋`leafRollout` 40 同桌對打，並對原版 MCTS（基準 75.2%）與手寫桌（83.1%），同時間也比一次。預期要保守：先前資料方向的改動都只換到 1～3 個百分點、不顯著（10.4、10.5、10.12）。

### 1.0.0 之後（1.0.0 已於 2026-11-20 發佈）
10. 【先討論，1.0.0 之後做】MCTS＋策略價值雙頭網路（MLP，Policy-Value Dual-Head）。現況只有單頭價值 MLP（ReLU＋sigmoid，葉節點估值，UCT；`4p-mlp-v2` 與 LightGBM 一樣強、推論慢 1.5～3 倍），沒有策略頭、動作編碼與 PUCT。工作項目：
    (a) **固定動作空間編碼**：把所有 `ActionType`（建築 23 種、種植園 6 種、職業 7、出貨的貨種×船與 Wharf、市長的 slot、倉庫保留、Pass…）編成固定長度向量，並與 `Rules.GetLegalActions` 對照；決定市長階段（「下一個殖民者放哪」）與出貨（貨種×船）怎麼編。
    (b) **訓練資料**：自我對戰時除了局面與結果，另記 MCTS 根節點的訪問次數分布當策略標籤；dump 要新增欄位（資料格式版本 +1，同步 `positions.py`）。
    (c) **模型**：共享隱藏層＋價值頭（沿用 0.6×勝負＋0.4×名次分、sigmoid）＋策略頭（logits）；損失＝價值交叉熵＋策略交叉熵；新的模型 JSON 格式（`ValueModel.cs` 要認得，舊的單頭模型照常可用）；PyTorch 為主、NumPy 後備；`LGBM_OPTIONS`／`MLP_OPTIONS`、hash 配方與「hash 說明」頁同步。
    (d) **引擎端**：純 C# 推論兩個輸出；展開節點時一次算先驗，softmax 前把非法動作的 logits 設成 −∞；`mcts` 新增 PUCT 選擇（參數，例如 `selection`＝`uct`／`puct`、`cPuct`），預設維持 UCT。
    (e) **驗證**：與 `4p-v2`（LightGBM）的 MCTS 同桌對打，同模擬次數與約同時間兩種（各 480 局以上），再對原版 MCTS 與手寫桌。
    (f) **版本**：`mcts` 策略版本 +1、引擎次版本 +1、資料格式版本 +1（若 dump 加欄位）、`docs/versions.json` 補筆數；舊版特徵、資料與模型不變舊。
    (g) **風險與前置**：特徵版本 2（TODO 6）與加大搜尋（分析文件 10.8）都只換到一點點，價值模型本身可能已到頂；動作空間沒有大到搜不動（10.7），所以雙頭網路的主要動機（動作空間）不成立，剩下的動機是「用策略先驗讓搜尋更有效率」，值不值得做要再討論；動作空間大的階段（建築師、市長）才是它的主要動機，要先量測目前 UCT 在這些階段的搜尋深度；MCTS 含浮點運算，跨平台不保證逐局相同（黃金樣本不含 MCTS），README 的可重現性說明要照實寫。

### 擱置（使用者指示，暫不處理）
- RunPod 實測：在真正的 pod 上照 `docs/runpod.md` 跑一次（`setup.sh --test`、`start.sh`、SSH 通道、帶回模型）；視需要加 `--summary-only` 之類的輸出選項。
- 推論成本：更少／更淺的樹、更小的 MLP，比同時間勝率（MLP 256-128 比 LightGBM 慢 1.5～3 倍）；選做：勝負模型（回放顯示真實勝率估計）、用 v2 當陪練找手寫策略弱點。
- 3 人局模型：已完成（分析文件 10.14）；`3p-v4` 加 `leafRollout` 40 對原版 80.2%、對手寫 82.9%。剩下：3 人局 `exploration` 掃描（等 4 人局結論）、`leafRollout` 20 對 40、3 人局專用特徵、第三輪自我對戰（預期有限）。
- 3 人局手寫策略：build-first 在新同分預設下變弱（第 2 節），可依對手調整採石場策略（8.6）；cheap-engine 的 3 人局另外調參。
- 兩個 UI 的亮暗主題切換與字體大小設定（使用者指示先不動作；評估：Dashboard 主題約 1 天、字體約 0.5 天，ML UI 主題約 2～3 天（Streamlit 主題引擎，`ml/mlui/style.py` 約 200 個色碼要改 CSS 變數）、字體約 1 天（`st.dataframe` 是 canvas，不隨 CSS 縮放）；字級選項 12／16／18／20，預設與現行 15 的差要決定；cookie 不分連接埠，兩個 UI 可共用設定）

## 已知問題／限制

- 4 人局手寫策略的職業卡金幣權重預設改了（2026-12-03，分析文件 9.3）：第 1 節（除了最上面的新階層）、第 2 節以外的 4 人局數字、第 5 節 MCTS 對手含 build／premium／harbor 的結果都是舊預設下量的，尚未重跑；模型對手寫桌的勝率已重測（`docs/models.md` 最上面的新一節、README 有圖：`4p-v2`＋`leafRollout` 40 對手寫桌 83.1%、對原版 MCTS 75.2%），但 `docs/models.md` 的其餘表格與 `.meta.json` 的對戰紀錄還是調參前的；新預設下 MCTS 對 corn／premium／build 桌是 61.0%（舊 82.2%）。
- cheap-engine 4 人局預設改成 `roleCoinWeight` 3、`earlyMayor` 6、`marketValue` 5、`premiumValue` 5（2026-12-03）：分析文件第 5、9 節、MCTS 對手含 cheap-engine 的對戰、`docs/models.md` 與 README 的模型勝率（同桌有 cheap-engine）都是舊預設 1 下量的，尚未重跑；沒有 `resolvedSeats` 的舊結果檔用凍結的 `ml/strategy-params.legacy.json`（cheap-engine 預設 1）補算，仍然正確。
- 使用者電腦建置的 Dashboard 顯示 git commit 帶 `-dirty`（建置時有已追蹤但未提交的修改），原因還沒查（可能是改過的檔案、刪過內建設定檔、或 Windows 換行字元）；請使用者執行 `git status --short` 確認，若是換行字元可加 `.gitattributes`。
- `wharf-rush` 在這份實作下偏弱（4 人局約 18%、3 人局約 39%）：Wharf 平均到第 9～10 回合才買到；MCTS 陪練（random 或 wharf-rush rollout）都不買 Wharf、也打贏它，目前沒有證據顯示 Wharf 太強（分析文件 7.2）；前期金幣來源的參數掃描在 4 人局沒有進步（7.1）。`wharf-premium`（菸草／咖啡籌錢）也沒有更強（7.5）。`corn-monopoly` 的搗亂效果已量化並拆成兩種手段（7.3、7.4：囤貨比搶種植園傷，且大部分落差只是多一個玉米玩家）。

- Dashboard 的 ML UI 啟動在 Linux 驗證過（啟動、狀態、缺套件的錯誤訊息）；Windows 上已能啟動，但多個 Python 時曾裝錯地方（`No module named 'lightgbm'`），改成挑套件齊全的 Python 並印出修正指令後還沒在 Windows 實測。
- Windows 上曾因編碼（cp950）讓對戰工作在寫紀錄時當掉（`UnicodeEncodeError`），已改成一律 UTF-8；修正後還沒在 Windows 實測。
- 黃金樣本（`Tests/VersionTests.cs`）不含 MCTS，且只在 Linux 驗證過：Windows 上若 hash 不一致（浮點、不同的 .NET 版本）要先看是哪個案例，不要直接重產生 `golden.json`。RULES 案例同時涵蓋規則、亂數與 random 策略，三者分不開。
- 版本控管清單（`docs/versions.json`）的規則版本與策略版本都只有基準 v1：11-13 以前的行為修改（Settler 同分順序、手寫策略第二準則等）沒有版本號，併入基準。沒有 `resolvedSeats` 的舊資料用凍結的 `ml/strategy-params.legacy.json` 補算完整參數（假設產生時的預設值與 v1 相同；11-13 之後只有 cheap-engine 4 人局 `roleCoinWeight` 在 12-03 由 1 改成 2，凍結檔仍是 1，對舊資料正確）。
- 配方 hash（`ml/fingerprint.py`）只在 Linux 驗證過；MLP 的 torch／numpy 兩個後端各算各的 hash。`train_lgbm` 的樹與執行緒數無關只用小資料驗證過（測試 `test_lightgbm_trees_do_not_depend_on_the_thread_count`），大資料與不同機器未驗證。
- Windows 上長時間工作曾在約 10 分鐘後被誤判為「中斷」（心跳執行緒停止）：已改成重試、心跳不中斷，程序還在時改標「失聯」並暫停佇列；修正後還沒在 Windows 實測（失聯的程序偵測用 kernel32，只在 Linux 測過）。
- 本機工作區 `ml/local/`（ML UI 的模型、設定、對戰紀錄，不進 git）與「設為正式模型／移到本機」只在 Linux 驗證過。
- ML UI 的工作佇列（一次一個、依序執行、關掉 UI 繼續、失敗／取消後接著跑）在 Linux 驗證過；Windows 由 CI（`windows-latest`）跑 pytest（含真的開程序的測試），沒有真人操作過。佇列只能排「已經存在」的東西：還沒訓練出來的模型不能先排它的對戰、還沒產生的資料不能先排訓練（要等前一個完成）。
- ML UI 只在 Linux（Chromium）實際操作驗證過；Windows 上的背景程序（`DETACHED_PROCESS`）、`start-ui.cmd` 與 Ctrl+C 後工作繼續執行，還沒在 Windows 實測。Windows 上取消資料／對戰工作是直接結束 Runner（沒有共用的主控台可送 Ctrl+C），不會保留已完成的局數。
- ML UI 模型清單的勾選是用列號記的：換快篩（人數、種類…）會清掉勾選，「多圖比較」也跟著變空；先選好快篩再勾選。
- 策略模擬頁（`Simulate.razor`）在瀏覽器能正常顯示（Playwright 截圖，座位參數框、座位順序選單），座位參數的轉換規則有單元測試（`SeatParamsTests`）；但「完全平衡」局數提示、MCTS 耗時警告、自訂結果檔名、實際按「開始模擬」還沒逐一點過。
- 4 人局模型對戰（v1／v2／v3／MLP）也已在規則版本 2 重測（`docs/models.md`），結論不變，`.meta.json` 沒改。4 人局 `tournaments/` 已用規則版本 2 重跑，與規則版本 1 的差最大 0.7 個百分點、排名不變，分析文件第 1、7 節 4 人局數字已更新；3 人局（第 2 節）與第 3 節以後仍是規則版本 1。
- 分析文件第 1、2、7 節的數字是 `balanced` 座位 + 新同分預設（`tournaments/` 4 人 100,008／3 人 100,002 局）；第 3～4 節的調參與第 5 節 MCTS 實驗是舊預設下做的（第一到第三輪調參是 `rotate`、未重跑，MCTS 的對手 build-first／harbor-rush 也是舊同分順序）；總覽頁的「座位順序」欄會標示每份結果用哪種。
- 陪練實驗（第 9 節）MCTS 每桌只有 480 局，勝率誤差約 ±4 個百分點；`tools/sparring` 不在 `PuertoRico.sln`，改了 Engine 後要另外 `dotnet build -c Release tools/sparring`（否則會用到舊的 Engine）。
- 規則中未明說、引擎採用的詮釋（2026-11-19 使用者已依官方規則確認，見 `docs/rules-interpretations.md`；Factory、Craftsman 特權、倉庫保留已依官方規則改掉，這裡只剩確認無誤的三條）：
  - Guild Hall／City Hall 計算的建築不要求有殖民者（只有大型建築本身要）；可由 `Scoring.CountedBuildingsNeedColonist` 切換。（官方：照算）
  - Hacienda 盲抽時牌疊已空：先把棄牌洗回再抽。（官方：一致）
  - 市長階段是逐位玩家把全部殖民者拔起再放（由市長起算順時針）；結果與同時放置相同。（官方：一致）
- 結果記錄不含「各職業被選次數」（Prospector 偏好等要另外統計）與「每個建築是否有派殖民者」。
- 規則：隱藏資訊（對手 VP）只靠約定，沒有機制阻止策略讀取。
- 續跑（`--resume`）需要 `output.perGameRecords: true`；結果檔約 700～900 bytes／局（10 萬局：3 人局約 70 MB、4 人局約 89 MB）；舊版本（沒有建築清單）的結果檔仍可在 Dashboard 檢視，但不能 `--resume`。
- 手寫策略的對戰結論見 `docs/strategy-analysis.md`；3 人與 4 人階層不同（4 人局 2026-12-03 起 premium > harbor > build > corn（職業卡金幣權重調過之後，分析文件 9.3），3 人局 harbor ≈ premium > build > corn（舊預設）；random 座位）；手寫策略的預設參數依人數分開（3 人局另外調過，`HeuristicStrategy.Configure`／`Param`）。座位優勢仍在（4 人局座位 1／2／3／4 勝率約 17%／24%／37%／23%）。
- 引擎玩家數 3 或 4（`players`）；5 人局與擴充不支援。4 人局職業 Prospector 在手寫策略裡的估值很簡單（約等於 1 枚金幣）。
- 沒有 lint 工具（`dotnet format --verify-no-changes` 可用；Python 可用 `python3 -m pyflakes ml`）。Dashboard 頁面沒有自動化測試（Tests 只參考 Engine）；能不靠畫面測的邏輯在 `Engine/Simulation/`（`ResultAnalysis`、`GameFilter`、`SeatParams`…）有單元測試，畫面以 Playwright 截圖驗證。
- ML UI 貼給 AI 的 Markdown（`modelmeta.match_summary`／`dump_summary`／`train_summary`、`model_digest`）只有中文；Dashboard 的結果摘要已改成依語言查表（`sum.*`），ML UI 這幾段若要英文版，照同樣做法把字串搬進 `i18n/ml.*.json`。
- 估值模型的推論成本與一次 8 回合隨機 rollout 同級（LightGBM 400 棵樹約 20 µs、MLP 256-128 約 30 µs，每個座位一次），所以同樣模擬次數下時間沒有省；模型依人數分開，目前只有 4 人局。
- MCTS 比手寫策略慢很多（4 人局預設 300 次模擬、截斷 8 回合：400 局約 92 秒，4 核心），只適合數百局的實驗；它看得到完整狀態（含對手 VP），不偷看牌堆（每次模擬重洗）；實驗結果在 `docs/strategy-analysis.md` 第 5 節，設定在 `mcts/`。
- Dashboard「模擬」頁可跑一般對戰與參數掃描，但沒有續跑；比較頁只比一般結果檔的勝率與平均分（不比建築等細項），顯著性假設兩份獨立，一個瀏覽器分頁同時一個任務；模擬與 Dashboard 同一程序，跑大量局數時建議仍用 Runner。
- Dashboard 會把整份結果檔讀進記憶體（10 萬局約 50 MB 沒問題，百萬局以上要改成只讀摘要），並可讀取伺服器上任意路徑：只在本機執行（預設綁 localhost:5080），不要對外開放。
- 效能：4 核心約 21,000 局／秒（約 5,000 局／秒／核心，隨機玩家，一局約 500 個決策）。
- 隨機玩家下座位 3（玉米起手）勝率約 49%，座位 1、2 各約 24%；已驗證不是引擎不對稱（三家都改染料起手後各 33%）。
- SessionStart hook 已在 main；其「dotnet 不存在時 apt 安裝」分支在已安裝的容器中無法重測（新 session 若沒有 dotnet，請確認 hook 有執行，必要時手動 `apt-get install -y dotnet-sdk-8.0`）。
- `builds.dotnet.microsoft.com` 被這個雲端環境的網路代理擋住，`dotnet-install.sh` 在這裡不可用，只能用 apt 安裝 .NET（RunPod 上 `deploy/runpod/setup.sh` 會在 apt 失敗時改用它）。

## 想法
- ML UI「對戰驗證」的「對另一個估值模型」目前只記在被測的模型；可考慮同時記到對手模型的對戰紀錄。
- 規則變體（自訂規則，例如起始金錢 5 元、貨物或殖民者無限、貨船容量、商人特權 +2、VP 籌碼）：設定檔 `rules.variant`＋選項，顯示 `base-v2-rich-start`。先做只改 `Setup` 的參數類，再做寫死在規則裡的常數（商人特權），改邏輯的玩法用旗標分支；要處理不變量檢查、模型與變體不一致的警告。hash 已預留 `variant`／`variantOptions`。範圍擴張，使用者決定後才做。
- 擴充版：先取得規則、盤點 `BuildingCount`／`MaxPlayers` 等常數的依賴量，再決定同專案（規則集可替換）或另開專案。規則集名稱 `base` 已進 hash。
- 手寫策略同分的第二準則：機制在 `tieTile`／`tieGood`／`tieRole`／`tieBuild`（分析文件 8.2）；build-first、harbor-rush、wharf-rush 預設「糖先於靛藍、玉米先於採石場」（8.3，`DefaultTieTile`，`tieTile: ""` 關閉）；其他策略實測引擎順序已是最好或無差別（8.4、8.5：貨物、建築、選職業、出貨同分），不設預設。剩下的同分都只有零星幾次；特徵權重版本（貨價、建築費用、`tieOpponent` 等）之後再加。
- build-first 3 人局 `quarryTarget` 的最佳值取決於對手（8.6）：對沒有 cheap-engine 的桌子 1 較好，有 cheap-engine 時 1 崩盤、2～3 較好；若要改需依對手動態決定或接受取捨。
- 回放頁「逐步看搜尋」視窗（`MctsTraceWindow`）：還沒用真實的 4 人 MCTS 局逐一驗過每個階段的文字；超出設定次數的「再 +N 次」每次都重播整局（數秒），沒有進度條；深層節點的動作文字在開環搜尋下可能退回原始動作名稱（隨機事件讓動作在複製盤面上不合法）；可加：樹只看某個子樹、依訪問次數／平均報酬排序切換、記住視窗大小。
- 對局列表只能用結果檔現有欄位篩選；要篩「終局手上貨物、殖民者有沒有派下去」或「某步發生過什麼」需要新增記錄欄位（先問）。重播後比對名次與分數、重播結果存附屬檔案都還沒做。
- Dashboard：`app.css` 有 12 個策略色票，已全部用掉（`guided-random` 用備用色）；再加策略要定義更多色票或改用小倍數圖。
- 參數掃描目前是網格搜尋、對手固定；可考慮多目標座位同時掃、或交替調參（調 A 對固定 B，再調 B 對新 A）。
- 結果檔過大時，`games` 另寫 JSONL，主檔只放 summary。
