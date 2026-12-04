# Dashboard（Blazor Web App，Interactive Server）

只參考 Engine；只負責設定／檢視／圖表（「模擬」頁直接呼叫 Engine 的 `BatchSimulator`）。讀到這個資料夾的檔案時自動載入。

## 檔案地圖
**`Components/Pages/`**：Home `/`、Versions `/versions`（版本控管：規則版本、引擎版本、特徵版本、資料格式版本、每個策略的策略版本（程式裡的版本不一致時標紅）與每個版本的 commit、修改內容；讀 `docs/versions.json`，用 `Services/VersionLog.cs`，頂端用 `.vtile` 小卡顯示這個 Dashboard 的規則、引擎、特徵、資料格式版本與 git commit；表格 `table.data.vtable` 標題置中；小卡與表格的外觀和 ML UI 的版本控管頁一致，兩邊要一起改）、Simulate（每個座位是一張有框的 `.seatrow`，用 CSS subgrid 對齊標題列；座位 id＝結果裡顯示的名稱（`SeatParams.Ids`）：有估值模型的 MCTS 座位寫成 `mcts(<模型名>)`，同名再加 `#1`、`#2`；座位順序選項來自 `SeatParams.SeatOrders`；頁籤「一般對戰」「參數掃描」；第一列玩家數、局數、座位順序、主種子，結果檔名獨佔一列）、Results `/results`、Overview（多檔彙整）、Compare（A/B 並排）、Replay（逐步看盤面）、Sweep、Config。

**`Components/`**
- `BoardView.razor`：回放盤面。精簡版面，連同上下一步要放進一個視窗；中欄寬度＝4 張職業卡（供應區、貨船、交易所）；玩家在兩側，從左下順時針為座位 1→2→3→4。
- `MctsSearch.razor`：MCTS 每個合法動作的 N／Q／SE／ΔQ／Noise／UCT 與佔比、勝率（`Entry.WinRate` 只供顯示）；UCT 最大的動作標 🎯；被選中的動作用紅黃綠燈（`SearchSummary.Assess`，只與第 2 名比，雜訊＝1.5 倍標準誤差 `NoiseZ`）；標題列顯示模擬次數、rollout 策略、回合數、探索係數。**表格下方的說明文字大部分是使用者寫的，改動前先問。** `Entry.Line` 引擎仍保留但畫面不顯示。
- `MctsTraceWindow.razor`：回放頁的浮動視窗「逐步看搜尋」（標題列可拖曳、右下角可調整大小、可縮小；按鈕在 `MctsSearch` 下方，不動摘要）：某次 MCTS 決策的每一次模擬分三階段重現（①選擇與擴展的 UCT 表、②葉節點估值與分數怎麼算、③回傳），加上樹（每個節點列訪問最多的前 6 個子節點、可摺疊）與「現在停下來會選什麼」，跑完後與回放頁的搜尋摘要對帳。視窗上方可「再 +100／+500／+2000 次」繼續模擬超出設定次數（假設情境：重播到該決策讓那次搜尋多跑，前面的模擬與真實決策相同；位置保留，超出的標「超出設定次數」），根節點下方有「選擇隨模擬次數的變化」（設定次數的選擇 vs 現在、最後一次換選擇）；快取鍵是（步驟，額外次數）。`MctsSearch` 標題列多一個深度 chip（平均／最深）。資料由 `Replay.razor` 按需呼叫 `SearchTraceCapture.Capture`（重新跑那一局，約 3～8 秒，越後面的決策越久；最近 3 份快取，離開頁面視窗關閉）。方向鍵：在視窗裡點一下後 ←／→ 控制視窗（`twin-active`），否則仍是回放頁（`App.razor` 的 JS）；Esc 關閉。文字在 `i18n/dash.*.json` 的 `tw.*`。
- `LegalActions.razor`：沒有 MCTS 搜尋的決策，列出當時所有合法動作並標示選中的（手寫策略有分數時依分數排序）；用決策前的盤面快照重列，不改引擎。
- `GameList.razor`：結果頁的對局列表（`GameFilter` 篩選、排序、分頁，「重播」連到 `replay?file=&game=`）。
- `QuickFilter.razor`：快速篩選（標籤＋分段按鈕「全部｜值｜值」，樣式和 ML UI 的 `filter_bar` 一樣，CSS `.qf-bar`／`.qf*`）：`<QuickFilter T="int" @bind-Value="x" AllValue="0" Options="…" />`，一次點擊就篩選（對局列表加 `@bind-Value:after="Apply"` 立即套用）；選項只能少數幾個（不捲動），像建築這種長清單仍用 `<select>`。總覽（人數）、回放（座位）、對局列表（結束原因、勝者策略、勝者座位、同分、玩家策略、名次）都用它；新的「全部＋少數選項」篩選照做。
- `Layout/MlUiNav.razor`（側欄最後「機器學習」）：一行「🌱 ML UI 執行中●」（綠，新分頁連結）或「ML UI 未啟動○」（紅，按下啟動；啟動中黃◐）；狀態是膠囊標籤，執行中有流光掃過（`prefers-reduced-motion` 時不動）。每 5 秒檢查 `127.0.0.1:8501`（不用 localhost：Windows 會先試 IPv6，被拒要等約 2 秒），逾時 3 秒，連續兩次失敗才變「未啟動」（ML UI 忙時偶爾慢一次不會閃）。側欄收合時改成圖示的綠／紅／黃框。啟動：`Services/MlUiLauncher.cs` 先用 `ml/check_env.py` 依啟動檔同樣的順序找套件齊全的 Python（`PR_PYTHON`，Windows `python`→`py`），都沒有就顯示 check_env 的訊息（哪個 Python、要執行的那一行；專案路徑經 `Scrub` 顯示成相對路徑），否則 Windows 用新的 cmd 視窗執行 `ml/start-ui.cmd`、其他系統背景執行 `ml/start-ui.sh`（紀錄 `results/logs/ml-ui.log`），等健康檢查通過。分頁在按下時先開（`App.razor` 的 `prMlTab`，之後才開會被擋成彈出視窗），好了再導向、失敗就關掉。未啟動時下方顯示「新裝置先 python -m pip install -r ml/requirements.txt」。Dashboard 不依賴 ML UI；啟動的 ML UI 獨立於 Dashboard。
- 結果檔清單（`FilePicker`、結果總覽、並排比較、模擬重播）一律用 `Engine/Simulation/ResultFiles.List`：`results/*.json` 加 `results/ml/*.json`（ML UI 的對戰結果；`*.bin.json` 是 dump 資料不算），選單顯示 `ml/<檔名>`。
- `FilePicker.razor`、`Charts/`（純 SVG：BarChart／StackedBars／LineChart）、`App.razor`（含一小段 JS：回放頁 ←／→ 會點 `#replay-prev`／`#replay-next`；`prMlTab` 給 ML UI 按鈕預先開分頁）、`Layout/`。

**`Services/`**
- `Loc.cs`（UI 文字查表，注入成 `@inject Loc L`，`_Imports.razor` 已加）：`L.T("鍵", 參數…)`，文字在根目錄 `i18n/dash.en.json`／`dash.zh-TW.json`（占位符 `{0}`、`{1}`；預設英文，缺字退回英文，再缺顯示鍵）。語言由 cookie `pr-lang` 決定（`App.razor` 在靜態頁讀它，經 `Routes` 的 `Lang` 參數交給 `Loc.Use`；沒有 cookie 時看環境變數 `PR_LANG`）；側欄的 🌐 按鈕全頁導向 `/lang/{code}`（`Program.cs`）設 cookie 後回到原頁。翻譯進度：Dashboard 全部頁面與元件都已查表（Playwright 逐頁驗證過：英文模式下除了語言鈕的「中文」和 `docs/versions.json` 的內容，沒有中文；`MctsSearch` 表格下方的說明清單是使用者寫的，英文稿已經使用者確認）。靜態方法的錯誤丟 `LocException(鍵, 參數)`，顯示時用 `L.Describe(e)`（catch 要寫 `… or LocException or …`）；`ActionText.Describe(L, state, action)`、`Palette.SeatOrderLabel(…, L)`、`StrategyInfo.All(L)`、`VersionLog.Load(L)` 都要傳 `L`；「複製摘要給 AI」由 `ResultSummary.ToMarkdown(r, a, L.T)` 產生（文字是 `sum.*` 鍵，在兩個語言檔裡；引擎不寫死語言）；引擎的錯誤訊息不在翻譯範圍；`ml/tests/test_i18n.py` 檢查兩個檔鍵與占位符一致、英文沒有中文、程式裡用到的鍵都存在（寫死的鍵要寫成 `L.T("…")` 這種字面形式才會被掃到）。`MlUiLauncher.StartAsync(Loc, …)` 用它翻訊息，也把語言傳給 `ml/check_env.py --lang`。
- `AppState.cs`：載入結果／掃描檔；`ReadConfigAsync` 只讀檔案開頭的 config（先讀 64 KB，不夠就加倍；以路徑＋大小＋修改時間快取），所以「結果總覽」列出整個 `results/` 約 1 秒、不佔記憶體；選好檔案後才整份載入；`SetTemplate`（用這份設定再模擬）；畫面上的路徑一律用 `DisplayPath`／`Scrub` 顯示成相對專案根目錄。
- 「策略模擬」頁的範本下拉選單：先列 `results/*.json`（結果檔、掃描檔），再列專案設定檔（根目錄 `config*.json`、`mcts/`、`tournaments/`、`sweeps/`、`ml/data-configs/`，顯示相對路徑；`Simulate.razor` 的 `ConfigFolders`）。`AppState.ReadConfigAsync` 讀結果檔的 `config` 欄位，沒有時整份當純設定檔讀（頂層就是 `seats`）。新增放設定檔的資料夾要加進 `ConfigFolders`。
- `SimulationService.cs`（背景執行、進度、取消）、`SnapshotEventSink.cs`（回放：每個決策前的狀態、動作、搜尋摘要）。
- `TraceActionNames.cs`：搜尋樹節點的文字（把動作逐一套用在決策前盤面的複製上才能用 `ActionText.Describe`；搜尋是開環的，隨機事件可能讓動作在複製上不合法，退回 `GameAction.ToString`）。
- `ActionText.cs`（動作的說明文字，查表：`Describe(L, state, action)`）、`StrategyInfo.cs`（流派介紹：文字全在 `i18n/dash.*.json` 的 `strat.<id>.title／summary／rule.N／p.N.name／default／meaning／range`、`strat.group.<組>.title／hint`，程式只有排序與分組：`All(L)`、`Doc(L, id)`、`Groups(L)`、`InGroup(L, key)`）、`Palette.cs`（策略顏色與名稱）、`OverviewPresets.cs`。
- 「策略模擬」頁的座位參數：每個參數一個輸入框，**直接填入預設值**（沒有另外寫出預設；改掉的欄位藍框、應是數字卻填了文字的紅框）。`pv` 只存「改過的」：清空或改回預設值（`SeatParams.IsDefault`，數字比數值）就移除，所以依其他設定而變的預設（有模型時 `leafRollout` 40）會跟著變。顯示哪些框：只列策略說明（`StrategyInfo`，`ShownParams`）有寫的該策略自己的參數（共用的 `randomTies`／`tie*` 不列；已有輸入值的才補上）。MCTS 座位的順序固定為 `Engine/Simulation/SeatParams.MctsFirst`（valueModel、simulations、leafRollout、rolloutRounds、rolloutStrategy），再其他（ML UI 流程排定頁經 `ml/engine-info.json` 讀同一份，改這裡就好）。參數清單與預設值取自引擎（`SeatParams.Defaults`＝`StrategyRegistry.Resolve(...)`，依玩家人數；`Simulate.razor` 的 `Defaults` 只是快取），所以新增策略參數（用 `GetDouble`／`GetString` 讀）不用改 Dashboard；名稱的 tooltip 是 `StrategyInfo` 的意義與範圍。每個座位打的值存在 `pv`（名稱→文字），`SeatParams.Build` 轉成引擎參數（預設值是數字的必須是數字）；這些規則有單元測試（`Tests/SeatParamsTests.cs`），改規則就改 `SeatParams.cs`，頁面只負責畫面；`valueModel` 用下拉選單、`rolloutStrategy` 用策略下拉選單；換策略時丟掉新策略沒有的參數。
- `ValueModelCatalog.cs`：列出正式 `ml/models/` 與本機 `ml/local/models/` 的估值模型（標「正式／本機」；讀 `.meta.json` 的人數、種類、對原版 MCTS 最佳勝率，正式模型另讀 `ml/local/match-records/`；不依賴 Python）；「策略模擬」頁 MCTS 座位的 `valueModel` 參數用它做下拉選單，選擇結果寫回該座位的參數值（`valueModel=ml/models/…`）。
- `PageMemory.cs`：每個瀏覽器分頁一份的頁面記憶（Results／Sweep 的資料在 `AppState`，本來就保留）。

**`wwwroot/`**：`app.css`（色票 token；只有一套扁平深色主題，沒有淺色模式）、`favicon.svg`。

## 常見修改
- **複製摘要給 AI**：結果頁的 `div.ai-summary`（只有按鈕，不顯示文字），文字由 `Engine/Simulation/ResultSummary.ToMarkdown` 產生（有單元測試），複製鈕呼叫 `App.razor` 的 `window.prCopy`（`navigator.clipboard`，localhost 可用）。
- **圖表**：統計放 `Engine/Simulation/ResultAnalysis.cs`（加單元測試），畫圖用 `Components/Charts/`（不引入 JS 套件）；顏色用 CSS 變數（`--series-N`，策略顏色走 `Palette.Color`，顏色跟策略不跟排名）；每張圖附表格檢視；Razor 的 `@for` 裡寫 SVG `<text>` 要包在 `<g>` 裡（`<text>` 是 Razor 保留標籤）。
- **頁面狀態要在切頁後保留**：在該頁的 `Snap` 記錄加欄位（`@implements IDisposable`、`Dispose` 存、`OnInitialized` 還原；範本 `Pages/Overview.razor`）；載入到一半離開不要存半成品（`Memory.Forget`）。
- **策略有增改**：同步 `Services/StrategyInfo.cs` 的 `Ids`／`GroupIds`、`Services/Palette.cs` 的顏色（`app.css` 只有 12 個色票，`guided-random` 沒有自己的顏色）與兩個語言檔的 `strat.<id>.*` 鍵（規則與參數照 `.rule.0`、`.p.0.*` 依序編號，缺一條就不會顯示）；`ml/tests/test_i18n.py::test_every_strategy_has_its_texts_and_a_colour` 檢查沒有漏。
- **驗證**：頁面本身沒有自動化測試（Tests 只參考 Engine），所以能不靠畫面測的邏輯放 `Engine/Simulation/`（`ResultAnalysis`、`GameFilter`、`SeatParams`…）並加單元測試；畫面用 Playwright 截圖（切換頁面再回來檢查狀態還在）。

## 注意
- 會把整份結果檔讀進記憶體，並可讀伺服器上任意路徑：只在本機執行（localhost:5080），不要對外開放。
- 一個瀏覽器分頁同時只跑一個模擬任務；大量局數仍建議用 Runner。
- `dotnet run --project Dashboard` 啟動的程序名稱是 `bin/Release/net8.0/Dashboard`（apphost），不是 `Dashboard.dll`：要停掉用 `pkill -f net8.0/Dashboard`；舊的沒停掉時新的會因 5080 被佔用而啟動失敗。
- 「啟動 ML UI」按鈕（`MlUiLauncher`）只執行專案裡固定的啟動檔，不能把任何使用者輸入接進指令列。
- 從 Dashboard 連本機其他服務（健康檢查等）用 `127.0.0.1` 不要用 `localhost`：Windows 上 `localhost` 先試 IPv6，對方只聽 IPv4 時每次多等約 2 秒，短逾時會間歇失敗。
