# Windows 程式碼簽章：現況、SignPath Foundation 申請草稿與檢查表

日期：2026-12-05。狀態：草稿。沒有送出任何申請，沒有註冊任何帳號，沒有接受任何條款，也沒有改程式或工作流程。同日後續：P72 處理了後端執行檔的版本資訊、ONNX Runtime 遙測和 README 的隱私段落，本文相關段落已照它做到和驗證過的內容改寫。2026-12-10 更新：未簽章的 0.2.0 已經公開發布（標籤 `v0.2.0`），和發布有關的段落已改寫，其他查核仍是 2026-12-05 的內容。

這份文件給操作者本人。目標是：你決定要消除 Windows 安裝警告時，只需要讀、調整、送出。

## 結論

1. **「已經用要簽章的形式發布過」這一條，現在符合了。** 2026-12-05 寫這份草稿時還沒有任何公開版本，0.2.0 在 2026-12-10 發布。
2. **我判斷現在送件仍很可能被拒，原因是知名度。** SignPath 寫明，可執行程式需要「可查證的聲譽」。本專案的 GitHub 儲存庫建立於 2026-11-25，2026-12-05 時是 0 顆星、0 個 fork、貢獻者只有 1 人。SignPath 沒有公布任何門檻，所以這一點是判斷，不是事實。
3. **另外有幾件事建議在送件前處理。** 安裝檔內嵌微軟的 WebView2 啟動安裝程式。專案頁面沒有「Code signing policy」和獨立的隱私權政策。後端執行檔的版本資訊和 ONNX Runtime 遙測這兩項，P72 已處理：執行檔帶有產品名稱和版本。遙測只停用到 ONNX Runtime 允許應用程式停用的程度，Windows 上仍會寫出幾個啟動事件。
4. **簽了章，警告也不一定立刻消失。** 微軟的文件說，新簽章的檔案在累積足夠信譽之前，SmartScreen 仍可能跳警告。用 SignPath 簽章時，憑證上的發行者是 SignPath Foundation，不是你。

建議順序：先決定 WebView2 的安裝方式（後端版本資訊和 ONNX Runtime 遙測已由 P72 處理），再補上專案頁面的政策文字，累積一段時間的下載和使用紀錄，再送件。等不了的話，替代方案見「其他選項比較」。

會讓結論改變的事：有維護者以外的人在用而且查得到（下載次數、議題、討論、文章），以及下面表格裡「不符合」和「部分」的項目補齊。

## 你要做的事

照順序。標「可交給 AI」的項目是程式或文件修改，你說一聲就可以另開工作。前四項原訂在第一次公開發布之前決定或完成，還沒勾的請在送件前處理。

- [x] 決定專案名稱（見「名稱」）。2026-12-08 改名為 `Yimu`，0.2.0 用這個名稱發布。
- [ ] 決定 WebView2 的安裝方式。我建議改成安裝時才下載（`downloadBootstrapper`）。可交給 AI。
- [x] 讓 `vst-backend.exe` 帶有產品名稱和版本（P72）。
- [x] 讓後端停用 ONNX Runtime 的非必要遙測事件，並更新四個語言版本 README 的隱私段落（P72）。API 呼叫做不到全部關閉（見「ONNX Runtime 遙測」）。
- [ ] 確認你的 GitHub 帳號已開啟雙重驗證（GitHub → Settings → Password and authentication）。我查不到這個設定。
- [x] 發布第一個公開版本（`docs/RELEASE-KEY.zh-TW.md` 和 `installer/README.md` 的發布步驟）。
- [ ] 讀完下面的隱私權政策草稿和簽章政策草稿，調整後放上專案頁面。放上去之前，它們都不是正式內容。
- [ ] 等有可查證的使用紀錄，填好申請草稿裡的 Reputation 欄位。
- [ ] 自己讀 [SignPath 條件](https://signpath.org/terms)全文。頁面開頭標示行為準則仍是草稿。
- [ ] 到 [申請頁](https://signpath.org/apply) 填表。姓名和 email 只在表單裡填，不要寫進儲存庫。
- [ ] 勾選條款、通過 reCAPTCHA、按送出。
- [ ] 通過後建立 SignPath 帳號並開啟多重要素驗證，再照「拿到憑證之後」那一節改發布流程。

## SignPath 的條件與本專案現況

出處欄的代號：**T** 是 [signpath.org/terms](https://signpath.org/terms) 的小節名稱，**F** 是 [signpath.org/apply](https://signpath.org/apply) 上的申請表，**G** 是 [SignPath 的 GitHub 整合文件](https://docs.signpath.io/trusted-build-systems/github)。三者都在 2026-12-05 讀取。

| 條件 | 出處 | 現況 | 依據與說明 |
|---|---|---|---|
| 不含惡意軟體或使用者不想要的程式 | T「No malware」 | 自認符合 | 沒有做第三方掃毒。 |
| 所有元件都用 OSI 核可的開源授權，沒有商業雙重授權 | T「OSS License」 | 部分 | 本專案是 AGPL-3.0-or-later，沒有雙重授權。內附 FFmpeg 的函式庫授權清單有 63 個項目，其中 6 個的授權在 SPDX 清單上沒有標示 OSI 核可（見下一節）。 |
| 不含專有元件，系統函式庫例外 | T「No proprietary code」 | 有疑義 | 安裝檔內嵌 WebView2 啟動安裝程式，以及微軟的 C/C++ 執行階段 DLL。 |
| 有持續維護 | T「Maintained」 | 符合 | `main`（`a40e6c0`）從 2026-11-03 起有 627 個 commit，最近一個在 2026-12-05。 |
| 已經用要簽章的形式發布 | T「Released」 | 符合 | 0.2.0 在 2026-12-10 發布，附未簽章的 Windows 安裝檔。 |
| 下載頁說明程式功能 | T「Documented」 | 符合 | README 有完整說明。0.2.0 的 Release 頁列出功能和安裝步驟。 |
| 只簽自己的專案 | T「Sign your own projects only」 | 符合 | 儲存庫和開發都在同一個帳號下。 |
| 只簽自己原始碼建出來的檔案，上游開源專案的未簽章檔案可以一起打包 | T「Sign your own binaries only」 | 可以做到，有一點未確認 | 只簽主程式、後端執行檔、安裝檔。後端執行檔含 PyInstaller 預先編好的啟動器，FFmpeg 是 BtbN 編的版本，SignPath 是否接受，沒有確認。 |
| 不含駭客工具功能 | T「No hacking tools」 | 符合 | App 是字幕與摘要工具。 |
| 尊重隱私。蒐集使用者資料並傳到使用者沒指定的系統時，要有隱私權政策、安裝時顯示、安裝選項可關閉 | T「Respect user privacy and security」 | 部分 | App 本身不蒐集資料。啟動時的更新檢查和微軟元件的診斷資料（包含 ONNX Runtime 仍會寫出的啟動事件、WebView2 自行發出的連線）是否算在內，由 SignPath 判斷（見下一節）。安裝程式目前沒有顯示隱私說明，也沒有關閉選項。 |
| 改動系統設定前要清楚告知 | T「Announce system changes」 | 大致符合 | 只安裝在目前使用者帳號。工作完成後讓電腦睡眠或關機的功能預設關閉，開啟時要先經過你確認。缺 WebView2 時安裝程式會安裝它，下載頁應該寫明。 |
| 提供解除安裝 | T「Provide uninstallation」 | 符合 | 有解除安裝程式。是否連同下載的資料一起刪除是勾選項目，預設不勾。 |
| 團隊成員在 GitHub 和 SignPath 都用多重要素驗證 | T「Follow security best practices」 | 要你處理 | GitHub 的設定我查不到。SignPath 帳號還不存在。 |
| 指定 Authors、Reviewers、Approvers | T「Assign code signing roles」 | 要你處理 | 單人專案三個角色都是你。外部的 pull request 要由你審查。 |
| 首頁和下載頁要有「Code signing policy」，含指定的聲明文字、角色名單、隱私權政策 | T「Specify a code signing policy」 | 不符合 | 草稿在下面。 |
| 被簽章的檔案要有版本資訊欄位並由 SignPath 強制檢查。產品名稱都是專案名稱，同一次建置的產品版本一致 | T「SignPath configuration requirements」 | 部分 | 安裝檔、主程式和 `vst-backend.exe` 的 ProductName 都取自 `tauri.conf.json` 的 `productName`。P72 的未簽章本機建置用 7-Zip 解開讀取，三個都是當時的名稱 `Video Subtitle Translator`，ProductVersion 都是 `0.1.0`。改名後是 `Yimu`（NM 讀了本機建置的主程式，以及 `scripts/version.py` 產生的後端版本資訊）。後端執行檔的這兩欄和 `tauri.conf.json` 不同時，`installer/build.ps1` 會停下來。SignPath 端的強制檢查要等有帳號才能設定。 |
| 從原始碼可驗證地建置，GitHub 整合要求簽章前的工作都在 GitHub 代管的執行器上 | T「Don't fight the system」，G「Checks performed by SignPath」 | 大致符合 | `release.yml` 用 GitHub 代管的 Windows 和 Ubuntu 執行器，打包工作不使用快取，FFmpeg 以雜湊值固定。測試工作重用 `ci.yml`，那裡有快取。Rust 用當時的 stable 版，NSIS 和 WebView2 啟動安裝程式在建置時下載。 |
| 每次發布都要人工核准簽章 | T「Don't fight the system」 | 要你處理 | 每次發布到 SignPath 按核准。 |
| 收到違規指控時，團隊要協助查證和找原因 | T「Investigate accusations of violation」、「Conditions for free code signing certificates from SignPath Foundation」 | 要你處理 | 申請表要你勾選同意行為準則。專案只要違反其中任何規則，SignPath Foundation 保留兩項權利：不事先通知就暫停或終止訂閱，以及撤銷憑證，撤銷可以立即生效，也可以追溯生效。 |
| 可查證的聲譽（可執行程式適用） | T「Common misunderstandings」 | **不符合**（判斷） | 見結論第 2 點。申請表的 Reputation 是必填。 |
| 專案名稱用網路搜尋能清楚認出這個專案 | F「Project Name」 | 有風險 | 見「名稱」。 |
| 下載頁要寫明使用 SignPath Foundation 簽章 | F「Download URL」（選填） | 不符合 | 見「放到專案頁面的文字」。 |

SignPath 也寫明（T「Common misunderstandings」）：接不接受最終由它決定，它沒有義務接受任何專案，也沒有獨立的仲裁機制。它願意聽你針對自身情況提出的理由，但一般不討論政策，並請申請者不要和它爭辯。

## 送件前建議處理的問題

名稱、WebView2 的安裝方式、後端的版本資訊和 ONNX Runtime 遙測，原訂在第一次公開發布之前決定或完成。名稱已在 2026-12-08 改為 `Yimu`，後兩項 P72 已處理。WebView2 的安裝方式在 0.2.0 沒有改，送件前要決定。

### 安裝檔裡有什麼

我解開了一個 CI 建出的未簽章安裝檔（分支 `pr/F1-release-blockers`，commit `7abba85`，`release.yml` 的產物，沒有執行它），逐一讀取 106 個程式檔（含安裝檔本身）的 Authenticode 簽章和版本資訊。這個 commit 的檔案內容和併入後的 `main`（`a40e6c0`）完全相同。`main` 沒有自己的安裝檔產物。

| 類別 | 數量 | 簽章 |
|---|---|---|
| 本專案的檔案：安裝檔、主程式、`vst-backend.exe` | 3 | 無 |
| WebView2 啟動安裝程式 | 1 | 微軟 |
| 微軟 Universal CRT（`api-ms-win-*`、`ucrtbase.dll`） | 44 | 微軟 |
| 微軟 Visual C++ 執行階段 | 5 | 微軟 |
| Python 執行階段與它附的函式庫 | 22 | Python Software Foundation |
| ONNX Runtime | 3 | 微軟 |
| NSIS 外掛 | 4 | 無 |
| FFmpeg | 9 | 無 |
| NumPy 和 pydantic 的原生模組 | 15 | 無 |

### 專有元件

- **WebView2 啟動安裝程式**是微軟的專有程式。依我對 GPLv3 第 1 節的理解，它是安裝程式，不是 SignPath 允許的「系統函式庫」。建議把 `tauri.conf.json` 的 `webviewInstallMode` 從 `embedBootstrapper` 改成 `downloadBootstrapper`，缺 WebView2 的電腦在安裝時才向微軟下載。代價是那些電腦安裝時需要網路。這個改法沒有試做。
- **Universal CRT 和 Visual C++ 執行階段**是 PyInstaller 收進來的。它們比較像編譯器和作業系統的系統函式庫，但這是我的解讀，由 SignPath 決定。申請表沒有欄位可以說明，被問到時要誠實回答。
- **安裝後下載的 NVIDIA CUDA DLL** 不在安裝檔裡，不會被簽章。它們是專有授權（`installer/THIRD_PARTY.md` 有清單）。SignPath 的條件寫的是「專案不可包含專有元件」，執行時下載算不算，沒有確認。

### FFmpeg 內含函式庫的授權

`installer/licenses/FFmpeg-external-libraries.txt` 對照 SPDX 授權清單（2026-12-05 讀取）的 `isOsiApproved` 欄位，下列沒有標示 OSI 核可：fontconfig（HPND-sell-variant）、FreeType（以 FTL 使用，另可選 GPL-2.0）、LCEVCdec、SVT-AV1、VVenC（BSD-3-Clause-Clear）、zimg（WTFPL）。它們都是常見的開源函式庫，SignPath 是否在意到這一層，沒有確認。如果被要求排除，就得自己編譯一份較精簡的 FFmpeg。

### 隱私

P72 改寫了四個語言版本 README 的隱私段落，逐項列出什麼資料在什麼時候離開電腦。原本要在送件前補上的三件事，現況如下。

- **ONNX Runtime 遙測。** 後端用它做語音偵測（`backend/core/vad.py`）。P72 讓後端套用套件說明列出的兩個執行期開關，README 寫明 Windows 上仍會寫出啟動事件。細節見後面的「ONNX Runtime 遙測」。
- **另一台機器上的 Ollama。** Ollama 網址可以指向別台機器，影片的文字會送過去。README 已寫明。程式只對雲端模型要求同意（`backend/manager/settings.py`）。App 內的警告由另一項工作（F2）處理，本文沒有確認它的狀態。
- **WebView2。** [微軟的說明](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/data-privacy)（2026-12-05 讀取）說 WebView2 會蒐集診斷資料，由 Windows 的「診斷資料」設定控制，另有一部分必要資料不受此設定影響。WebView2 內的 SmartScreen，本專案使用的 `wry` 0.57.1 預設以瀏覽器參數關閉，設定檔沒有覆寫。P72 用和 `wry` 預設相同的停用功能參數啟動打包版，讓視窗閒置約 90 秒，Chromium 網路紀錄裡有三個微軟主機：`config.edge.skype.com`（設定）、`edge.microsoft.com`（元件更新）、`msedge.b.tlu.dl.delivery.mp.microsoft.com`（下載檔案）。沒有檢查傳送的內容。

如果 SignPath 認定更新檢查屬於「蒐集並傳送使用者資料」，安裝程式還要加一頁隱私說明和「啟動時檢查更新」的勾選。我建議先不做，被要求再做。

### ONNX Runtime 遙測

**後端載入哪個檔案。** Python 匯入 `onnxruntime`（1.31.1）時載入的原生模組是 `onnxruntime_pybind11_state.pyd`。同一個資料夾裡的 `onnxruntime.dll` 沒有被載入。我在開發環境匯入套件後查看已載入的模組，而那個 `.pyd` 和上面那個安裝檔裡的檔案 SHA-256 相同。

**套件說明怎麼寫。** Python 套件附的 `Privacy.md`（安裝檔沒有帶這個檔案）寫：

- 官方版本預設開啟遙測。
- 用在 Windows 應用程式和元件（例如 Windows ML）的建置，使用 Windows 內建的 ETW 事件追蹤。
- 其他 Windows 建置，包含官方發行版，使用內建的 1DS SDK，透過 HTTPS 把事件傳給微軟。
- 兩種情況都寫蒐集以使用者同意為前提。
- 同一份文件開頭另寫，使用本軟體即視為同意這些做法。

**二進位檔看到什麼。** 安裝檔裡的 `.pyd` 從 `ADVAPI32.dll` 匯入 Windows 的事件追蹤函式（`EventRegister`、`EventSetInformation`、`EventWriteTransfer`、`EventUnregister`），檔案裡有追蹤提供者名稱 `Microsoft.ML.ONNXRuntime`。它的匯入表和延遲載入表沒有 `winhttp`、`wininet` 或 `ws2_32`，整個檔案也搜不到這三個名稱和 `ORT_DISABLE_TELEMETRY` 字串。

**實際看到的事件。** 照 `Privacy.md` 的分類，官方發行版應該使用 1DS，但這個檔案只有 ETW 的跡象。P72 在開發機上開一個只收本行程的 ETW 追蹤工作階段（追蹤提供者 `{3a26b1ff-7484-7484-7484-15261f42614d}`），確實收到事件，所以這個檔案會寫出 ETW 事件。分類為什麼對不起來，沒有確認。Windows 有沒有把這些事件傳給微軟，沒有觀察。`Privacy.md` 寫，給 Windows 應用程式和元件用的建置，只有在外部追蹤工作階段收集時才記錄 ETW 事件。這個檔案是否屬於那一類，沒有確認。

**能關掉多少。** `onnxruntime.disable_telemetry_events()` 這類 API 只停用非必要的遙測事件。`Privacy.md` 寫，在能呼叫它之前，ONNX Runtime 可能已經送出一個最小的初始化事件。同一份文件另外寫，在 ONNX Runtime 初始化之前設定環境變數 `ORT_DISABLE_TELEMETRY=1`，可以停用 1DS 的全部遙測，而舊的 Windows TraceLogging 後端不使用這個變數。P72 的量測（`onnxruntime` 1.31.1，Windows）：

| 情況 | ONNX Runtime 事件數 |
|---|---|
| 載入、建立一個工作階段、推論一次，什麼都不關 | 15 |
| 同上，只設 `ORT_DISABLE_TELEMETRY=1` | 15 |
| 同上，只呼叫 `disable_telemetry_events()` | 4 |
| `main`（`a40e6c0`）的語音偵測處理兩段 3 秒靜音 | 389 |
| P72 的語音偵測處理同樣兩段 | 4 |
| P72 打包版匯入一段 15 秒的公開音訊（只算它的 `vst-backend.exe`） | 4 |

所以這個環境變數對本專案的 Windows 檔案沒有作用。剩下的 4 個事件（`ProcessInfo`、`DriverInfo`、`RegisterEpLibraryStart`、`RegisterEpLibraryEnd`）在匯入套件時就寫出，來不及用 API 擋下。內容是處理器名稱與邏輯處理器數、記憶體容量、顯示卡名稱與驅動程式版本、ONNX Runtime 版本、CPU 執行後端和幾個技術旗標，沒有影片的任何內容。原本多出來的事件包含模型檔名 `silero_vad.onnx`、工作階段資訊，以及每一小段音訊推論的開始和結束。P72 的獨立驗證另外量到：語音偵測進行中，如果追蹤工作階段重新啟用這個追蹤提供者，或向它要求目前狀態，會再寫出各次推論的紀錄、推論次數與總時間；要求目前狀態時，還有模型檔名和模型的技術資訊。

**Mac 版。** `uv.lock` 固定的 macOS arm64 套件（下載後雜湊相符，只讀字串）含有 `events.data.microsoft.com`、`OneCollector` 和 `ORT_DISABLE_TELEMETRY`，推論它帶有 1DS，也會讀這個變數。照 `Privacy.md`，匯入前設定變數會停用 1DS。沒有在 Mac 上實際執行。

**現在的狀態。** P72 讓後端在匯入 `onnxruntime` 之前設定 `ORT_DISABLE_TELEMETRY=1`，匯入之後立刻呼叫 `disable_telemetry_events()`。全專案只有 `backend/core/vad.py` 載入它，有測試守住。下載的八個執行檔壓縮檔裡沒有任何以 onnxruntime 命名的檔案（只看了檔名）。這樣做仍然不能說遙測已經關閉。套件說明另一個辦法是用 `--no_telemetry` 自行編譯 ONNX Runtime，沒有評估。

### 名稱

申請表要求用網路搜尋能清楚認出專案。原本的「Video Subtitle Translator」是描述性名稱。2026-12-05 用一個只回美國結果的搜尋工具查這個名稱，結果裡有同名的 [iOS App](https://apps.apple.com/us/app/id6740042270) 和同名的[網頁工具](https://elysiatools.com/en/tools/video-subtitle-translator)，前面的結果沒有本專案。

2026-12-08 你決定改名為「譯幕」，拉丁字母寫作 `Yimu`，在第一次公開發布之前。產品名稱、安裝路徑、安裝檔名稱和各語言的視窗標題都已改成這個名稱，下面的草稿也用 `Yimu`，和檔案的 ProductName 一致。用 `Yimu` 搜尋能不能認出本專案，公開發布後還沒有查過。

## 申請表草稿

欄位名稱和選項是 2026-12-05 在[申請頁](https://signpath.org/apply)的表單上讀到的。我只開啟頁面和下拉選單，沒有輸入任何內容，沒有送出。`*` 是必填。角括號是你送出前要換掉的地方。

| 欄位 | 要填的內容 |
|---|---|
| Project Name* | `Yimu`（見「名稱」） |
| Repository URL* | `https://github.com/ANONEKO777/speech-subtitle-ai` |
| Homepage URL* | `https://github.com/ANONEKO777/speech-subtitle-ai` |
| Download URL | `https://github.com/ANONEKO777/speech-subtitle-ai/releases/latest`（發布後，而且頁面上有簽章政策文字才填） |
| Privacy Policy URL | `https://github.com/ANONEKO777/speech-subtitle-ai/blob/main/docs/PRIVACY.md`（把下面的隱私權政策放上去之後才填） |
| Wikipedia URL (optional) | 留空 |
| Tagline* | 見下方 |
| Category* | `AI Tools`。選單：Accessibility、AI Tools、Audio、Developer Tools、Educational、Gaming、Graphics、Productivity、Science、Other |
| Description* | 見下方 |
| Reputation* | 見下方 |
| Maintainer Type | `Individual maintainer(s)` |
| Build System* | `GitHub Actions` |
| First Name* / Last Name* / Email* | 你自己在表單裡填 |
| Company Name | 個人專案就留空 |
| Primary Discovery Channel* | 照實選。如果是從我們的規劃得知，選 `AI / LLM tools`。選單：Organic search、AI / LLM tools、Developer platforms (e.g. GitHub)、Community platforms、Social media、Events、Referral、Direct contact、Other |
| Please specify the exact source (optional) | 可留空 |
| 同意 Code of Conduct，了解憑證以 SignPath Foundation 名義簽發、違反條款時可能被撤銷* | 你讀完後自己勾。條件頁寫的權利範圍見上表「收到違規指控」一列 |
| I agree to receive other communications from SignPath. | 選填。不想收行銷信就不勾 |
| I agree to allow SignPath to store and process my personal data.* | 你決定後自己勾 |

### Tagline

```text
Open-source Windows app that makes bilingual subtitles and a key-points summary for talk videos, on your own PC.
```

### Description

表單的欄位說明要求不要列出版本特定的功能或相依套件（F「Description」：Avoid listing version-specific features or dependencies）。

```text
Yimu is a free and open-source desktop application that turns a long recorded talk into timed bilingual subtitles and a key-points summary. Speech recognition, translation and summarizing run on the user's own computer with openly published models that the user chooses to download, so the video, audio and transcript stay on that computer unless the user deliberately configures a language model somewhere else. The application is licensed under AGPL-3.0-or-later.
```

### Reputation

送件當天把角括號換成查得到的數字和連結。沒有的項目就寫 `none yet`，不要美化。下載次數可以用 `gh api repos/ANONEKO777/speech-subtitle-ai/releases` 的 `download_count` 查。

```text
This is a young project and we want to be upfront about that. The GitHub repository was created in November 2026 and has one maintainer. As of <date> it has <number> published releases, <number> installer downloads (GitHub release asset counters), <number> stars, <number> forks and <number> issues or discussions opened by other people. External mentions: <links, or "none yet">.

What you can check today: the full commit history, continuous integration that runs the tests on pull requests and on the main branch, and a release workflow that builds the Windows installer on GitHub-hosted runners from a version tag and waits for the maintainer's approval before it uses any signing secret. Releases: https://github.com/ANONEKO777/speech-subtitle-ai/releases
```

## 放到專案頁面的文字（草稿，還不要放上線）

SignPath 要求首頁和下載頁都出現「Code signing policy」。首頁是 `README.md`，下載頁是 `installer/release-notes.md` 產生的 Release 說明。

這裡有一個順序問題。條件要求的聲明寫的是「由 SignPath 提供免費簽章」，通過之前這句話不是真的。申請表又說下載頁要提到使用 SignPath。我建議通過前放「申請中」版本，Download URL 先不填（它是選填）。SignPath 接不接受這個版本，沒有確認。

### 通過之前

```markdown
## Code signing policy

The Windows downloads of this project are not code-signed yet. We intend to apply to SignPath Foundation for free code signing for open-source projects. Until a release says otherwise, treat every download as unsigned and check it against `SHA256SUMS.txt`.

- Committers, reviewers and approvers: [@ANONEKO777](https://github.com/ANONEKO777)
- Privacy policy: [PRIVACY.md](docs/PRIVACY.md)
```

### 通過之後

第一個清單項目是條件指定的文字，不要改寫。

```markdown
## Code signing policy

- Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org)
- Committers and reviewers: [@ANONEKO777](https://github.com/ANONEKO777)
- Approvers: [@ANONEKO777](https://github.com/ANONEKO777)
- Privacy policy: [PRIVACY.md](docs/PRIVACY.md)

Signed files: the installer, the application executable and the backend executable. Third-party files inside the installer keep their own signatures, or have none. Every signing request is approved by hand.
```

放進 Release 說明時，`docs/PRIVACY.md` 要改成完整網址。

### `docs/PRIVACY.md` 草稿

這份描述的是 **加入 P72 之後的程式行為**。ONNX Runtime 那一項只寫實際驗證過的內容，不要改寫成遙測全部關閉。

```markdown
# Privacy policy

Yimu has no account, no analytics of its own and no server run by this project. Speech recognition, translation and summaries run on your computer by default.

## What stays on your computer

Your videos, audio, transcripts, subtitles, summaries and settings are stored on your computer. By default the app's data is in `%LOCALAPPDATA%\video-subtitle-translator` on Windows, in `~/Library/Application Support/video-subtitle-translator` on a Mac, and in `~/.local/share/video-subtitle-translator` on Linux. A project made from the command line is written next to the video. The local API listens on 127.0.0.1 only.

## When the app uses the network

- **Update check.** On Windows, on a Mac and on Linux the app checks for a new version when it starts, at most once a day, and when you press "Check for updates". It requests `latest.json` from this project's latest release on GitHub. GitHub sees your IP address, the time, and the name and version of the updater library. No video, file name or setting is sent. You can turn the check at startup off in Settings. A new version is downloaded only when you click to install it. On Linux, an AppImage replaces its own file, and an installed `.deb` is installed with `pkexec dpkg -i`, which asks for your password.
- **Models and runtimes.** When you agree to a download in the setup wizard or in Settings, the app downloads files from GitHub and Hugging Face. If `mirrors` is set in `storage.json` (the local API can set it too), those downloads go to the host named there instead, and a mirror may be an `http://` address, which carries the request unencrypted.
- **A language model you configure.** If you choose a cloud model, point the Ollama setting at another machine, or give the command line or the local API a server address, the text of your video is sent to that address. None of these is the default. The app asks for your agreement before it saves a cloud setting. It does not ask for that agreement for an Ollama address on another machine or for an address given to the command line or the API. A cloud model also receives your API key. The command line sends the key in the environment variable `VST_LLM_API_KEY` (`--llm-key-env` names a different variable), if there is one, to the address you give it, without asking; rather than send a key to another machine over plain `http://`, it stops with an error. A job that names an address through the local API sends no key.
- **Testing a language model connection.** The app asks the address for its list of models. No video text is sent. A cloud test sends your API key.
- **Links you open.** Links, such as license pages, open in your browser.
- **Installation.** If Microsoft Edge WebView2 is missing, the installer installs it with Microsoft's WebView2 setup program, which contacts Microsoft. On Linux, installing the `.deb` with `apt` fetches the libraries it needs, such as WebKitGTK, from your distribution's package servers. The app itself does not do that, and an AppImage carries them.

## Components made by others

- **Microsoft Edge WebView2** draws the app window, and connects to Microsoft on its own while the app is open. In a test run with an idle window it contacted `config.edge.skype.com`, `edge.microsoft.com` and `msedge.b.tlu.dl.delivery.mp.microsoft.com`. It collects diagnostic data as described in [Data and privacy in WebView2](https://learn.microsoft.com/microsoft-edge/webview2/concepts/data-privacy). Windows' diagnostic data setting controls the optional part.
- **WebKit** draws the app window on a Mac. **WebKitGTK**, the Linux version of the same engine, draws it on Linux. We have not examined what either connects to.
- **ONNX Runtime** by Microsoft runs voice detection. The privacy notice in its Python package says telemetry is on by default in official builds. When the app loads ONNX Runtime, it turns off what ONNX Runtime lets an application turn off. On Windows, a few start-up events are still written to Windows event tracing before that is possible. In our test of version 1.31.1 they held the processor name and number of logical processors, the amount of memory, the graphics card names and driver versions, the runtime's version and processor backend, and a few technical flags, and nothing from the video. Windows may collect these events and, depending on your Windows diagnostic data settings, send them to Microsoft. If a Windows trace session enables ONNX Runtime's event provider again, or asks it for its state, while voice detection is running, more than the start-up events can be written: in our test, entries for the runs of the voice detector with their number and total time, and, on the state request, also the model's file name (`silero_vad.onnx`) and technical details of the model. See [Microsoft's privacy statement](https://privacy.microsoft.com/privacystatement).
- GitHub, Hugging Face and any language model service you choose handle requests under their own privacy policies: [GitHub](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement), [Hugging Face](https://huggingface.co/privacy).

## Removing your data

On Windows, uninstalling offers a box that also deletes the downloaded models, runtimes and projects in the app's data folder. It is not ticked by default.

On a Mac, dragging Yimu from **Applications** to the Trash removes the app but not your data. To remove the data, delete the folder `~/Library/Application Support/video-subtitle-translator` (in Finder, choose **Go**, then **Go to Folder**, and paste the path). It holds the downloaded models and runtimes, your projects and the app's settings files.

On Linux, remove the app first, then the data. For the `.deb`, run `sudo apt remove yimu`, or `sudo apt purge yimu`, which does the same, because the package keeps no settings of its own. For the AppImage, delete the file you downloaded. Neither step removes your data. To remove it, delete the folder `~/.local/share/video-subtitle-translator`. It holds the downloaded models and runtimes, your projects and the app's settings files. The window's own small settings, such as its language, are kept by WebKitGTK in `~/.local/share/app.videosubtitletranslator` and `~/.cache/app.videosubtitletranslator`, if they exist; delete those two folders as well.

On any system, if you moved the models folder or created projects elsewhere, delete those folders yourself.

## Questions

Open an issue at https://github.com/ANONEKO777/speech-subtitle-ai/issues.
```

放上線之前要核對：GitHub 和 Hugging Face 的隱私頁連結在 2026-12-05 能開啟，內容沒有讀。解除安裝是否會刪到搬移後的模型資料夾，我只讀了 `installer/hooks.nsh`（它只刪 `%LOCALAPPDATA%\video-subtitle-translator`），沒有實測。Mac 的資料夾路徑讀自 `backend/manager/storage.py` 和 `docs/MACOS.md`。Linux 的資料夾（`~/.local/share/video-subtitle-translator`，程式不看 `XDG_DATA_HOME`）讀自同一個檔案，更新方式讀自 `docs/LINUX.md`，`.deb` 的套件名稱 `yimu` 讀自 Tauri 打包程式的原始碼（產品名稱轉成小寫連字號），之後由 CI 的 `.deb` 步驟用 `dpkg-deb --field` 查證；專案裡沒有人有 Linux 電腦，這些步驟（包括解除安裝）都沒有在真正的 Linux 桌面上做過。「把 App 拖進垃圾桶不會刪資料」是從 Mac 版沒有解除安裝程式推論的，沒有在 Mac 上實測。WebKit 把視窗的小設定（視窗語言、更新偏好）存在哪裡，沒有查，草稿裡沒有寫。

## 拿到憑證之後，發布流程要改什麼

這一節只是描述。這次沒有改任何工作流程，沒有新增任何秘密值，下面的做法也沒有試跑過。

### SignPath 端

1. 建立組織與專案，加入預設的 Trusted Build System「GitHub.com」並連到專案（G「Prerequisites」）。要做稽核紀錄評估（audit log evaluation）時，必須安裝 SignPath 的 GitHub App，並允許它存取儲存庫（G「Prerequisites」）。同一頁把稽核紀錄列為 GitHub Enterprise 訂閱的評估方式。本專案的儲存庫屬於個人帳號，推論用不到。SignPath Foundation 會不會仍要求安裝，沒有確認。
2. 建立簽章政策。正式政策開啟來源驗證（Verify origin），用 Allowed branch names 限定分支（[來源驗證](https://docs.signpath.io/origin-verification)），核准人是你。`release.yml` 的正式建置由標籤推送啟動，分支限制怎麼套用在這種建置上，沒有確認。先用測試政策走通一次。
3. 建立兩份 artifact configuration：一份簽兩個程式檔，一份簽安裝檔。

### GitHub 端

- 在現有的 `release` 環境加秘密值 `SIGNPATH_API_TOKEN`，由你自己貼。組織 ID、專案代號、政策代號放變數。
- 目前 `main` 沒有分支保護。儲存庫有一個名為 `main` 的 ruleset（2026-12-09 建立，2026-12-10 用 `gh api repos/ANONEKO777/speech-subtitle-ai/rulesets` 查到），但它是停用的（`enforcement` 是 `disabled`），規則只有禁止刪除和禁止非快轉推送，套用的分支清單是空的，所以現在沒有任何效果。`v*` 標籤沒有規則。建議啟用 `main` 的規則（並補上套用的分支），再為 `v*` 標籤加上規則。這不是 SignPath 條件頁列出的要求。

### `release.yml` 與打包腳本

SignPath 不能打開 NSIS 安裝檔簽裡面的檔案（它列的組合格式沒有 NSIS），所以要簽兩次。

下面的指令照 `build.ps1` 的做法在 `app` 資料夾執行。旗標對照過 `build.ps1` 和 `tauri-cli` 2.12.4 的原始碼，**指令本身沒有跑過**。

1. 打包分段。`build.ps1` 目前一次做完建置和打安裝檔，要拆成兩段。`build.ps1` 本身已經不拿更新金鑰（簽章在 `installer/sign.ps1`，`release.yml` 裡是另一個工作），拆開後也要維持這樣。
2. 建置後端和 FFmpeg，再建置主程式和前端：`npx tauri build --no-bundle --config ../installer/tauri.bundle.conf.json`。`--config` 指的檔案把 `installer/build/backend` 和 `installer/build/ffmpeg` 加進安裝檔的內容，`build.ps1` 也帶著它。`vst-backend.exe` 要有 ProductName 和 ProductVersion（P72 已加）。
3. **先處理 Tauri 的標記。** `tauri-cli` 2.12.4 的打包步驟會改寫主程式裡的安裝檔類型標記（`__TAURI_BUNDLE_TYPE_VAR_UNK` 改成 `..._NSS`），簽章之後再改會讓簽章失效。做法是簽章前自己完成同樣的替換，打包時加 `--no-binary-patching`。一定要在 CI 上驗證簽章仍有效，而且 App 內更新仍能運作。
4. 用 `actions/upload-artifact` 上傳兩個程式檔，用 `signpath/github-action-submit-signing-request`（2026-12-05 的最新標籤是 `v3.2`，照本專案慣例固定到 commit）送出第一次簽章要求。
5. 你在 SignPath 按核准。這個動作預設只等 600 秒（`wait-for-completion-timeout-in-seconds`），要調長。
6. 把簽好的檔案放回原位，執行 `npx tauri bundle --bundles nsis --config ../installer/tauri.bundle.conf.json --no-binary-patching --no-sign`。`tauri.conf.json` 開著 `createUpdaterArtifacts`，不加 `--no-sign` 又沒有私鑰時，這個指令會失敗。`--no-sign` 會略過更新簽章，也略過 Tauri 自己的程式碼簽章（本專案沒有設定）。`build.ps1` 用的是另一個做法：多帶一個把 `createUpdaterArtifacts` 設成 `false` 的設定檔。接著把安裝檔改成連字號的檔名，上傳，送出第二次簽章要求，再核准一次。
7. **更新簽章一定要在最後做。** 對簽好章的安裝檔執行 `npx tauri signer sign --app-version <版本> <安裝檔路徑>`，用環境變數 `TAURI_SIGNING_PRIVATE_KEY` 和 `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` 提供金鑰和密碼。手動簽的時候要自己帶 `--app-version`（`tauri build` 會自動帶）。只有這一步拿得到金鑰。`installer/sign.ps1` 已經照這樣做：用 `-UpdateBaseUrl` 和 `-Notes` 產生 `latest.json`，再產生 `SHA256SUMS.txt`。
8. `check_release_files.py` 加檢查：三個檔案的 Authenticode 簽章有效。缺任何一個就停，不建立草稿 Release。
9. 工作權限加 `actions: read`。標籤建置時，測試工作也關掉快取。
10. pull request 的建置維持未簽章、不碰任何秘密值。
11. 拿掉 `installer/release-notes.md` 和 README 裡「尚未簽章」的說法，換成簽章政策。仍然保留 SmartScreen 可能跳警告的說明。

### artifact configuration 草稿

照[語法文件](https://docs.signpath.io/artifact-configuration/syntax)寫的草稿，沒有上傳到 SignPath 驗證過。上傳的資料夾裡兩個程式檔放在同一層。第一份用於兩個程式檔：

```xml
<artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
  <parameters>
    <parameter name="version" required="true" />
  </parameters>
  <zip-file>
    <pe-file path="video-subtitle-translator.exe" product-name="Yimu" product-version="${version}">
      <authenticode-sign />
    </pe-file>
    <pe-file path="vst-backend.exe" product-name="Yimu" product-version="${version}">
      <authenticode-sign />
    </pe-file>
  </zip-file>
</artifact-configuration>
```

第二份用於安裝檔，檔名是 `build.ps1` 改成連字號之後的名稱：

```xml
<artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
  <parameters>
    <parameter name="version" required="true" />
  </parameters>
  <zip-file>
    <pe-file path="Yimu_${version}_x64-setup.exe" product-name="Yimu" product-version="${version}">
      <authenticode-sign />
    </pe-file>
  </zip-file>
</artifact-configuration>
```

### 簽不到的部分

- 解除安裝程式是打安裝檔時在內部產生的，這個兩段式流程簽不到它（推論）。
- FFmpeg、NumPy、pydantic、NSIS 外掛這些上游檔案維持未簽章。條件允許打包，但 SignPath 保留日後要求全部簽章的權利。在開啟 Smart App Control 的 Windows 11 上，這些未簽章檔案可能被擋（微軟說它檢查所有可執行檔），沒有實測。

## 其他選項比較

價格只列在供應商頁面上讀到的數字，讀取日期都是 2026-12-05。稅金和匯率另計，下單前要再看一次。

| 選項 | 價格 | 誰能用 | 對本專案的影響 |
|---|---|---|---|
| 不簽章（現在） | 免費 | 任何人 | SmartScreen 警告。每個新版本的信譽從零開始。 |
| SignPath Foundation | 免費（[首頁](https://signpath.org/)） | 通過審核的開源專案 | 發行者顯示 SignPath Foundation。可接 GitHub Actions，每次發布要人工核准。不用交身分證件給憑證商。目前條件不符。 |
| Certum Open Source Code Signing in the Cloud | [49 歐元](https://shop.certum.eu/open-source-code-signing-on-simplysign.html) | 只發給個人，要驗證身分、附水電費帳單、公開的專案網址（[文件需求](https://support.certum.eu/en/code-signing-required-documents/)） | 文件需求頁沒有列任何知名度要求。憑證上是你的本名，加「Open Source Developer」。簽章要用手機 App 產生驗證碼，推論很難在 GitHub Actions 上全自動，可能得在你的電腦上簽。軟體被認定商業散布會被撤銷。效期商品頁沒寫。 |
| Certum Open Source Code Signing 實體卡組 | [含卡和讀卡機 69 歐元](https://shop.certum.eu/open-source-code-signing.html)，只買啟用碼（要自己已有卡和讀卡機）[25 歐元](https://shop.certum.eu/open-source-code-signing-code.html) | 同上 | 要插卡在你的電腦上簽，CI 用不了（推論）。 |
| 一般 OV 憑證 | 微軟[估計每年 150 到 300 美元](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options)，不是某家供應商的報價 | 全球 | 私鑰要放在硬體或雲端 HSM。信譽一樣要累積。EV 憑證自 2024 年起不再讓警告直接消失（同一頁）。 |
| Azure Artifact Signing（原 Trusted Signing） | [約每月 9.99 美元](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options) | 個人限美國和加拿大。組織的地區清單，[快速入門](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart)比選項頁多列了幾國，兩份都沒有台灣 | 以台灣個人或公司身分都走不通。 |
| Microsoft Store（MSIX） | [開發者帳號免註冊費](https://learn.microsoft.com/en-us/windows/apps/publish/partner-center/open-a-developer-account)，微軟代為簽章 | 全球 | 從商店安裝沒有 SmartScreen 警告。要另外做 MSIX 打包，App 內更新和附帶的執行檔能不能照舊運作，沒有評估。商店的 EXE/MSI 路線仍要自己有憑證。 |
| Apple Developer Program（Mac 版公證） | [每年 99 美元](https://developer.apple.com/programs/enroll/)。費用減免[不適用個人](https://developer.apple.com/help/account/membership/fee-waivers) | 個人或組織，Apple 帳號要開雙重認證 | 只解決 Mac。包含 Developer ID 憑證和公證。SignPath 或 Windows 憑證不能用在這裡。 |

我的建議：維持 `docs/RELEASE-PLAN.zh-TW.md` 的決定，第一版不簽。之後優先申請 SignPath，因為免費、能接現有的 CI、不用公開你的本名。如果在累積知名度之前就覺得警告擋掉太多人，再考慮 Certum 雲端版，但要接受本名出現在憑證上和手動簽章。商店路線值得另外評估一次，因為上面引用的微軟文件只對商店安裝寫明不會有 SmartScreen 警告。Apple 年費照 `docs/RELEASE-PLAN.zh-TW.md`：現在不付，Mac 版先不做公證。要不要付，等有外人要用 Mac 版時再決定。

## 沒能確認的事

- SignPath 對知名度的實際門檻、審核時間，以及會不會接受通過前的簽章政策文字。
- PyInstaller 啟動器、BtbN 的 FFmpeg、微軟執行階段 DLL、執行時下載的 CUDA 檔案、部分非 OSI 標示的函式庫授權，SignPath 會不會接受。
- SignPath Foundation 的行為準則：申請表的勾選連到條件頁，頁面標示草稿。條件頁原始碼最後一次修改是 2025-02-14。
- 本文的兩段式簽章流程、artifact configuration、`--no-binary-patching` 之後的 App 內更新，都沒有跑過。
- ONNX Runtime 寫出的 ETW 事件，Windows 實際上有沒有傳給微軟，以及附的二進位檔和 `Privacy.md` 的分類為什麼對不起來。Mac 版的開關沒有在 Mac 上實跑。
- 來源驗證的分支限制怎麼套用在標籤推送啟動的建置上。SignPath Foundation 會不會要求安裝它的 GitHub App。
- 安裝檔有沒有被任何防毒軟體誤判。PyInstaller 打包的程式有這個風險（推論）。
- Certum 憑證效期、台灣訂購的含稅價、實際驗證所需時間。
- 安裝檔分析用的是上面標明的分支產物。合併之後的第一個正式安裝檔要重新核對。

## 來源（2026-12-05 讀取）

- [SignPath Foundation 首頁](https://signpath.org/)、[條件](https://signpath.org/terms)、[申請](https://signpath.org/apply)、[關於](https://signpath.org/about)、[網站原始碼](https://github.com/SignPath/fdn-website)
- [SignPath：GitHub 整合](https://docs.signpath.io/trusted-build-systems/github)、[來源驗證](https://docs.signpath.io/origin-verification)、[artifact configuration 參考](https://docs.signpath.io/artifact-configuration/reference)、[語法](https://docs.signpath.io/artifact-configuration/syntax)、[GitHub Action](https://github.com/SignPath/github-action-submit-signing-request)
- [微軟：程式碼簽章選項](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options)（頁面更新 2026-11-10）、[SmartScreen 信譽](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)、[Artifact Signing 快速入門](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart)、[WebView2 資料與隱私](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/data-privacy)、[商店開發者帳號](https://learn.microsoft.com/en-us/windows/apps/publish/partner-center/open-a-developer-account)
- [Certum：雲端版](https://shop.certum.eu/open-source-code-signing-on-simplysign.html)、[實體卡組](https://shop.certum.eu/open-source-code-signing.html)、[程式碼簽章商品列表](https://shop.certum.eu/code-signing.html)、[文件需求](https://support.certum.eu/en/code-signing-required-documents/)
- [Apple：註冊](https://developer.apple.com/programs/enroll/)、[Developer ID 憑證](https://developer.apple.com/help/account/certificates/create-developer-id-certificates)、[費用減免](https://developer.apple.com/help/account/membership/fee-waivers)
- Tauri `tauri-cli-v2.12.4` 的原始碼：[打包程式](https://github.com/tauri-apps/tauri/blob/tauri-cli-v2.12.4/crates/tauri-bundler/src/bundle.rs)、[`bundle` 指令](https://github.com/tauri-apps/tauri/blob/tauri-cli-v2.12.4/crates/tauri-cli/src/bundle.rs)、[`signer sign` 指令](https://github.com/tauri-apps/tauri/blob/tauri-cli-v2.12.4/crates/tauri-cli/src/signer/sign.rs)
- `onnxruntime` 1.31.1 Python 套件附的 `Privacy.md`（讀本機安裝的套件）
- [SPDX 授權清單](https://github.com/spdx/license-list-data)
