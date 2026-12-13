// Machine translation. No native speaker has read it.
import type { support as en } from "../en/support";

export const support = {
  "langs.nav": "支持的语言",
  "langs.title": "支持的语言",
  "langs.hint": "软件能识别哪些视频语言，每一种又能翻译成哪些字幕语言。能否处理，是在这台电脑上检查的。",
  "langs.ready": "这台电脑可以处理",
  "langs.notReady": "这台电脑目前无法处理",
  "langs.supported": "支持",
  "langs.experimental": "实验性",
  "langs.default": "默认字幕",
  "langs.needs": "需要",
  "langs.needs.none": "配置方案的语音模型就够了，不需要其他东西",
  "langs.need.gpu": "一块显卡（没有 CPU 模式）",
  "langs.need.qwen3": "Qwen3-ASR 语音引擎的文件（24 GB 的模型组会安装）",
  "langs.need.engine": "{engine} 语音引擎的文件",
  "langs.legend.title": "标记的含义",
  "langs.legend.supported": "普通的选项。",
  "langs.legend.experimental": "可以用，但翻译质量还没有评分。有些句子可能翻译不出来，会留空或改用英文显示，请自行检查。",
  "langs.legend.missing": "没有列在某个视频语言下面的字幕语言，就不能选。",
  "langs.limitsTitle": "限制",
  "langs.limit.languages": "不识别其他视频语言，例如说韩语或西班牙语的视频。",
  "langs.limit.chinese": "中文指的是普通话。不支持粤语，而语言检测可能把粤语视频判断成中文。",
  "langs.limit.rated": "实验性的组合和中文翻译成英语，都还没有母语读者评过质量。",
  "langs.limit.font": "烧录字幕需要这台电脑上有能显示那种语言的字体。没有的话，窗口会写出要安装哪个字体。",
  "langs.limit.track": "视频有多条音轨时，使用第一条。",
} satisfies Record<keyof typeof en, string>;
