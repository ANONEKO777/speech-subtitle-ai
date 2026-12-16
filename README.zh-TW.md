<div align="center">

[English](README.md) | **繁體中文** | [简体中文](README.zh-CN.md) | [日本語](README.ja.md)

# 譯幕：影片字幕翻譯

**在自己的電腦與顯示卡上，把英文、日文或中文的長演講變成時間準確的雙語字幕與重點整理。**

![license](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue)
![platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-0078D6)
![runs](https://img.shields.io/badge/runs-locally%20on%20your%20GPU-f0b23e)
[![download](https://img.shields.io/badge/download-latest%20release-f0b23e)](https://github.com/ANONEKO777/speech-subtitle-ai/releases/latest)

<img src="docs/media/hero.png" alt="播放器在影片下方顯示英文與繁體中文字幕，右側是字幕清單" width="900">

</div>

選一部沒有字幕的英文、日文、國語中文，或日文與英文混合的演講影片。程式會辨識語音、切成字幕、翻譯、寫出附章節的摘要，再讓你在影片下方看著字幕播放。每一個步驟都在你的電腦上執行。

## 特色

- **影片下方的雙語字幕。** 字幕放在影片下方，不蓋住畫面，也不燒進影片檔。你可以切換成只看原文、只看翻譯，或兩個一起看。
- **整條流程都在本機執行。** 匯入影片後，視窗會即時顯示七個步驟：擷取音訊、偵測語音、語音辨識、斷句、翻譯、輸出字幕、重點摘要。中途停掉，下次從停下的那一步接著做。
- **英文、日文、中文與日英混合影片。** 「影片語言」選單告訴程式影片裡的人說什麼話：英文、日文、日文與英文混合，或中文。影片語言可以自己選，程式也會猜一次，但猜得不一定對。
- **直接在清單裡改字幕。** 在字幕上按兩下，或選取後按 F2，就能修改時間與文字。想請模型重新翻譯某一句，打開那一句的編輯框，按「請模型重新翻譯」。
- **專有名詞表。** 角色、地名、產品等專有名詞，只要列進表裡就能譯對。啟用了表的翻譯完成後，程式會自動檢查。
- **附章節的重點整理。** 摘要分頁會列出一句話總結、帶時間的章節、關鍵觀點與結論。摘要由你電腦上的語言模型寫出，可能有錯，所以程式在每份摘要下方都會註明。
- **有媒體庫的完整播放器。** 每一部處理完的演講都收在媒體庫裡，有縮圖、語言標籤與接續播放的進度條。播放清單可以把演講照你要的順序收在一起。
- **匯出。** 可以匯出 SRT（原文、翻譯、雙語）、ASS、VTT，以及 Markdown 格式的摘要。也可以把字幕燒進 MP4，整部影片、從目前位置起的 30 秒，或自己選的一段都行。
- **批次佇列。** 一次排入很多部影片，讓它們跑，夜裡也行，每部影片可以各選目標語言。
- **設定與第一次使用。** 設定精靈會偵測你的顯示卡、顯示記憶體、驅動程式、記憶體與可用磁碟，從三種設定檔（24 GB 顯示卡、8 GB 顯示卡、只用 CPU）裡推薦一個，再下載設定檔需要的項目。視窗語言可選繁體中文、English、简体中文或日本語，也可以跟隨系統。
- **命令列與本機 API。** 視窗能做的事，命令列與有權杖保護的本機 API 也都能做。

| 只看原文 | 只看翻譯 | 雙語 |
| --- | --- | --- |
| <img src="docs/media/mode-en.png" alt="只顯示原文字幕（這場演講的原文是英文）" width="290"> | <img src="docs/media/mode-zh.png" alt="只顯示中文字幕" width="290"> | <img src="docs/media/mode-both.png" alt="原文與翻譯的雙語字幕" width="290"> |

| 附章節的重點整理 | 有媒體庫的完整播放器 |
| --- | --- |
| <img src="docs/media/summary.png" alt="摘要分頁，有章節卡片與關鍵觀點" width="440"> | <img src="docs/media/library.png" alt="媒體庫分頁，有縮圖、語言標籤與播放佇列" width="440"> |

## 支援的語言

程式能辨識四種影片的語音，每一種各有自己能翻成的字幕語言。程式設定頁裡的「支援語言」也列出同樣的內容，並寫出這台電腦現在能處理哪些。

<!-- languages:begin. Written by `uv run python scripts/language_tables.py --write` from the app's language tables. Edit the script, not this block. -->

| 影片語言 | 可以輸出的字幕語言 |
| --- | --- |
| 英文 | **支援**：繁體中文（台灣）、簡體中文、日文、西班牙文、法文、德文、葡萄牙文（巴西）、義大利文、俄文、越南文、印尼文<br>**實驗性**：韓文、泰文 |
| 日文 | **支援**：繁體中文（台灣）、簡體中文、英文<br>**實驗性**：韓文、西班牙文、法文、德文、葡萄牙文（巴西）、義大利文、俄文、越南文、泰文、印尼文 |
| 日文與英文混合 | **支援**：繁體中文（台灣） |
| 中文（國語） | **支援**：英文<br>**實驗性**：日文 |

**支援**是一般的選項。**實驗性**可以用，但翻譯品質還沒有評分，有些句子可能翻不出來，會留空或改用英文顯示，視窗會標上「實驗性」。沒有列在某個影片語言後面的字幕語言，就是這種影片還不能輸出。

<!-- languages:end -->

中文指的是國語，不支援粵語，而語言偵測可能把粵語影片判成中文。每種影片語言在電腦上需要什麼、其他限制，以及翻譯怎麼檢查，見[使用指南](docs/GUIDE.zh-TW.md#支援的語言)。

## 下載與安裝

所有檔案都在[最新發行版本](https://github.com/ANONEKO777/speech-subtitle-ai/releases/latest)頁面。

| 系統 | 下載 |
| --- | --- |
| 64 位元 Windows | `Yimu_<version>_x64-setup.exe` |
| 搭載 Apple 晶片的 Mac（M1 以後），macOS 14 以上 | `Yimu_<version>_aarch64.dmg` |
| glibc 2.35 以上的 64 位元 x86 Linux（Ubuntu 22.04、Debian 12 以後） | `Yimu_<version>_amd64.deb` 或 `Yimu_<version>_amd64.AppImage` |

沒有 Intel Mac 版，也沒有 ARM Linux 版。第一次啟動時，設定精靈會檢查你的電腦，列出它要下載的內容（語音與語言模型，以及執行它們的程式，預設設定檔約 12 GB），然後等你按下開始。

- **Windows 安裝程式沒有程式碼簽章。** 執行時 Windows 可能會警告你。
- **Mac 版 App 沒有經過 Apple 公證。** macOS 會擋下它的第一次啟動，你要允許一次。
- **Linux 版只在 GitHub 的機器上試過。** 專案裡沒有人有 Linux 電腦。

各系統的安裝步驟、怎麼用 `SHA256SUMS.txt` 檢查下載的檔案，以及更新的方式，見[使用指南](docs/GUIDE.zh-TW.md#下載與安裝)。

## 系統需求

這個專案只在一台機器上開發與量測：Windows 11、NVIDIA RTX 4090（24 GB 顯示記憶體）、64 GB 記憶體。其他組合沒有測過。

- **Windows。** NVIDIA 顯示卡與新版驅動程式。預設設定檔要求至少 16 GB 顯示記憶體與約 12 GB 磁碟空間。後端另有 8 GB 設定檔（顯示記憶體 7 GB 以上）與純 CPU 設定檔（約需要 15 GB 記憶體），這兩個還沒有在對應的硬體上實際跑過。
- **Mac。** 設定檔依你的記憶體而定。請預留約 20 GB 的磁碟空間給模型與你的專案。
- **Linux。** GPU 設定檔需要有 Vulkan 驅動程式的顯示卡，還沒有在真正的硬體上試過。

各系統的細節見[使用指南](docs/GUIDE.zh-TW.md#系統需求)。

## 示範影片

https://github.com/user-attachments/assets/e2ca30a6-9098-4748-a5a7-86c3687cb118

[下載影片](docs/media/demo.mp4)。約一分半鐘，依序是匯入、進度、播放、切換模式、快捷鍵清單、修改字幕、跳到摘要章節、換成第二個語言並匯出，接著是批次佇列、設定頁與第一次使用精靈。進度與佇列執行的部分經過加速。

## 隱私

語音辨識、翻譯與摘要預設都在你的電腦上執行。影片與它的音訊不會上傳，本機 API 只監聽 `127.0.0.1`，並且需要每次啟動各不相同的權杖。

程式會連上網路下載模型與執行環境，也會檢查新版本。只有在你設定了雲端語言模型、另一台機器上的 Ollama，或你自己指定的伺服器時，影片的文字才會送到那裡。在 Windows 上，Microsoft 的 WebView2 執行階段會自行連到 Microsoft，ONNX Runtime 也會寫出啟動事件，Windows 可能把這些事件傳給 Microsoft。什麼資料在什麼時候離開電腦，見[使用指南](docs/GUIDE.zh-TW.md#隱私)。

## 更多文件

- [使用指南](docs/GUIDE.zh-TW.md)收錄安裝步驟、每項功能的細節、[已知限制](docs/GUIDE.zh-TW.md#已知限制)、[開發中](docs/GUIDE.zh-TW.md#開發中)的項目、從原始碼建置與命令列。
- [docs/MACOS.md](docs/MACOS.md)（英文）說明 Mac 上的支援範圍與還沒試過的部分。
- [docs/LINUX.md](docs/LINUX.md)（英文）說明 GitHub 的 Linux 機器證明了什麼、沒證明什麼。

## 素材來源

截圖與示範影片使用 NASA 局長 Bill Nelson 的「State of NASA」演說片段，演說日期是 2023 年 3 月 9 日（[NASA Image and Video Library](https://images.nasa.gov/details/2023%20%E2%80%98State%20of%20NASA%E2%80%99%20Address%20from%20Administrator%20Bill%20Nelson)）。片段取自原片的 1:14 到 7:07。NASA 的媒體在美國一般不受著作權保護，仍請參考 [NASA 的媒體使用規範](https://www.nasa.gov/nasa-brand-center/images-and-media/)，NASA 不為本專案背書。影片本身不在這個儲存倉裡。圖中的字幕與摘要由本程式產生。

## 授權

[GNU Affero General Public License v3.0 or later](LICENSE)（AGPL-3.0-or-later）。第三方聲明在 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。
