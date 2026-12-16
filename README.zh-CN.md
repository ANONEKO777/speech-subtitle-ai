<div align="center">

[English](README.md) | [繁體中文](README.zh-TW.md) | **简体中文** | [日本語](README.ja.md)

# 译幕：视频字幕翻译

**在自己的电脑和显卡上，把英语、日语或中文的长演讲变成时间准确的双语字幕和重点摘要。**

![license](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue)
![platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-0078D6)
![runs](https://img.shields.io/badge/runs-locally%20on%20your%20GPU-f0b23e)
[![download](https://img.shields.io/badge/download-latest%20release-f0b23e)](https://github.com/ANONEKO777/speech-subtitle-ai/releases/latest)

<img src="docs/media/hero.png" alt="播放器在视频下方显示英文和繁体中文字幕，右侧是字幕列表" width="900">

</div>

选一个没有字幕的英语、日语、普通话，或日语与英语混合的演讲视频。程序会识别语音、切成字幕、翻译、写出带章节的摘要，然后让你在视频下方看着字幕播放。每一步都在你自己的电脑上运行。

## 特色

- **视频下方的双语字幕。** 字幕放在视频下方，不遮挡画面，也不烧录进视频文件。你可以切换为只看原文、只看译文，或者两者同时显示。
- **整条流程都在本机运行。** 导入视频后，窗口会实时显示七个步骤：提取音频、检测语音、语音识别、断句、翻译、输出字幕、重点摘要。中途停掉，下次从停下的那一步接着做。
- **英语、日语、中文与日英混合视频。** 用“视频语言”菜单告诉程序视频里的人说什么语言：英语、日语、日语与英语混合，或中文。视频语言可以自己选，程序也会猜一次，但猜得不一定对。
- **直接在列表里改字幕。** 双击一条字幕，或者选中后按 F2，就可以修改时间和文字。想请模型重新翻译某一句，打开那一句的编辑框，按“请模型重新翻译”。
- **专有名词表。** 角色、地名、产品等专有名词，只要列进表里就能译对。启用了表的翻译完成后，程序会自动检查。
- **带章节的重点摘要。** 摘要标签页会列出一句话概括、带时间的章节、关键观点和结论。摘要由你电脑上的语言模型写成，可能有误，所以软件在每份摘要下方都会写明。
- **带媒体库的完整播放器。** 每个处理完的演讲视频都收在媒体库里，有缩略图、语言标签和续播进度条。播放列表可以把演讲视频按你想要的顺序放在一起。
- **导出。** 可以导出 SRT（原文、译文、双语）、ASS、VTT，以及 Markdown 格式的重点摘要。也可以把字幕烧录进 MP4，整个视频、从当前位置起的 30 秒，或自己选的一段都行。
- **批量队列。** 一次加入很多个视频让它们自动处理，过夜也行，每个视频可以各选目标语言。
- **设置与首次使用。** 设置向导会检测你的显卡、显存、驱动、内存和可用磁盘，从三种配置方案（24 GB 显卡、8 GB 显卡、只用 CPU）里推荐一个，再下载配置方案需要的组件。“窗口语言”可选繁体中文、英语、简体中文或日语，也可以跟随系统。
- **命令行与本机 API。** 窗口能做的事，命令行和有令牌保护的本机 API 也都能做。

| 只看原文 | 只看译文 | 双语 |
| --- | --- | --- |
| <img src="docs/media/mode-en.png" alt="只显示原文字幕（这场演讲的原文是英文）" width="290"> | <img src="docs/media/mode-zh.png" alt="只显示中文字幕" width="290"> | <img src="docs/media/mode-both.png" alt="原文与译文的双语字幕" width="290"> |

| 带章节的重点摘要 | 带媒体库的完整播放器 |
| --- | --- |
| <img src="docs/media/summary.png" alt="摘要标签页，有章节卡片和关键观点" width="440"> | <img src="docs/media/library.png" alt="媒体库标签页，有缩略图、语言标签和播放队列" width="440"> |

## 支持的语言

软件能识别四种视频的语音，每一种各有自己能翻译成的字幕语言。软件设置页的“支持的语言”也列出同样的内容，并写出这台电脑现在能处理哪些。

<!-- languages:begin. Written by `uv run python scripts/language_tables.py --write` from the app's language tables. Edit the script, not this block. -->

| 视频语言 | 可以输出的字幕语言 |
| --- | --- |
| 英语 | **支持**：繁体中文（台湾）、简体中文、日语、西班牙语、法语、德语、葡萄牙语（巴西）、意大利语、俄语、越南语、印度尼西亚语<br>**实验性**：韩语、泰语 |
| 日语 | **支持**：繁体中文（台湾）、简体中文、英语<br>**实验性**：韩语、西班牙语、法语、德语、葡萄牙语（巴西）、意大利语、俄语、越南语、泰语、印度尼西亚语 |
| 日语与英语混合 | **支持**：繁体中文（台湾） |
| 中文（普通话） | **支持**：英语<br>**实验性**：日语 |

**支持**是普通的选项。**实验性**可以用，但翻译质量还没有评分，有些句子可能翻译不出来，会留空或改用英文显示，窗口会标上“实验性”。没有列在某个视频语言后面的字幕语言，就是这种视频还不能输出。

<!-- languages:end -->

中文指的是普通话，不支持粤语，而语言检测可能把粤语视频判断成中文。每种视频语言在电脑上需要什么、其他限制，以及翻译怎么检查，见[使用指南](docs/GUIDE.zh-CN.md#支持的语言)。

## 下载与安装

所有文件都在[最新发布版本](https://github.com/ANONEKO777/speech-subtitle-ai/releases/latest)页面。

| 系统 | 下载 |
| --- | --- |
| 64 位 Windows | `Yimu_<version>_x64-setup.exe` |
| Apple 芯片的 Mac（M1 及以后），macOS 14 或更高版本 | `Yimu_<version>_aarch64.dmg` |
| glibc 2.35 或更高版本的 64 位 x86 Linux（Ubuntu 22.04、Debian 12 及以后） | `Yimu_<version>_amd64.deb` 或 `Yimu_<version>_amd64.AppImage` |

没有 Intel Mac 版，也没有 ARM Linux 版。第一次启动时，设置向导会检测你的电脑，列出它要下载的内容（语音和语言模型，以及运行它们的程序，默认配置方案约 12 GB），然后等你点击开始。

- **Windows 安装程序没有代码签名。** 运行时 Windows 可能会发出警告。
- **Mac 版没有经过 Apple 公证。** macOS 会拦下第一次启动，你需要允许一次。
- **Linux 版只在 GitHub 的机器上试过。** 项目里没有人有 Linux 电脑。

各系统的安装步骤、怎么用 `SHA256SUMS.txt` 校验下载文件，以及更新的方式，见[使用指南](docs/GUIDE.zh-CN.md#下载与安装)。

## 系统要求

这个项目只在一台机器上开发和测量：Windows 11、NVIDIA RTX 4090（24 GB 显存）、64 GB 内存。其他组合没有测试过。

- **Windows。** NVIDIA 显卡和较新的驱动。默认配置方案要求至少 16 GB 显存和约 12 GB 磁盘空间。后端另有 8 GB 配置方案（显存 7 GB 以上）和纯 CPU 配置方案（需要约 15 GB 内存），这两个还没有在对应的硬件上实际跑过。
- **Mac。** 配置方案按内存决定。留出约 20 GB 空闲磁盘给模型和你的项目。
- **Linux。** GPU 配置方案需要有 Vulkan 驱动的显卡，还没有在真正的硬件上试过。

各系统的细节见[使用指南](docs/GUIDE.zh-CN.md#系统要求)。

## 演示视频

https://github.com/user-attachments/assets/e2ca30a6-9098-4748-a5a7-86c3687cb118

[下载视频](docs/media/demo.mp4)。约一分半钟，依次是导入、进度、播放、切换模式、快捷键列表、修改字幕、跳到摘要章节、换成第二种语言并导出，接着是批量队列、设置页和首次使用向导。进度和队列运行的部分经过加速。

## 隐私

语音识别、翻译和摘要默认都在你的电脑上运行。视频和它的音频不会上传，本机 API 只监听 `127.0.0.1`，并且需要每次启动都不同的令牌。

软件会联网下载模型和运行环境，也会检查新版本。只有在你设置了云端语言模型、另一台机器上的 Ollama，或你自己指定的服务器时，视频的文字才会发送到那里。在 Windows 上，Microsoft 的 WebView2 运行时会自行连接 Microsoft，ONNX Runtime 也会写出启动事件，Windows 可能把这些事件发送给 Microsoft。什么数据在什么时候离开电脑，见[使用指南](docs/GUIDE.zh-CN.md#隐私)。

## 更多文档

- [使用指南](docs/GUIDE.zh-CN.md)收录安装步骤、每项功能的细节、[已知限制](docs/GUIDE.zh-CN.md#已知限制)、[开发中](docs/GUIDE.zh-CN.md#开发中)的项目、从源码构建和命令行。
- [docs/MACOS.md](docs/MACOS.md)（英文）说明 Mac 上的支持范围和还没有试过的部分。
- [docs/LINUX.md](docs/LINUX.md)（英文）说明 GitHub 的 Linux 机器证明了什么、没有证明什么。

## 素材来源

截图和演示视频使用 NASA 局长 Bill Nelson 的 “State of NASA” 演讲片段，演讲日期是 2023 年 3 月 9 日（[NASA Image and Video Library](https://images.nasa.gov/details/2023%20%E2%80%98State%20of%20NASA%E2%80%99%20Address%20from%20Administrator%20Bill%20Nelson)）。片段取自原片的 1:14 到 7:07。NASA 的媒体在美国一般不受版权保护，仍请参考 [NASA 的媒体使用规范](https://www.nasa.gov/nasa-brand-center/images-and-media/)，NASA 不为本项目背书。视频本身不在这个仓库里。图中的字幕和摘要由本程序生成。

## 许可证

[GNU Affero General Public License v3.0 or later](LICENSE)（AGPL-3.0-or-later）。第三方声明在 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。
