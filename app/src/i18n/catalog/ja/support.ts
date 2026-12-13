// Machine translation. No native speaker has read it.
import type { support as en } from "../en/support";

export const support = {
  "langs.nav": "対応言語",
  "langs.title": "対応言語",
  "langs.hint": "アプリが認識できる動画の言語と、それぞれを翻訳できる字幕の言語です。処理できるかどうかは、このパソコンで確認しています。",
  "langs.ready": "このパソコンで処理できます",
  "langs.notReady": "このパソコンでは現在処理できません",
  "langs.supported": "対応",
  "langs.experimental": "試験的",
  "langs.default": "既定の字幕",
  "langs.needs": "必要なもの",
  "langs.needs.none": "プロファイルの音声モデルだけで動きます",
  "langs.need.gpu": "GPU（CPU モードはありません）",
  "langs.need.qwen3": "Qwen3-ASR 音声エンジンのファイル（24 GB のモデルセットがインストールします）",
  "langs.need.engine": "{engine} 音声エンジンのファイル",
  "langs.legend.title": "表示の意味",
  "langs.legend.supported": "通常の選択肢です。",
  "langs.legend.experimental": "使えますが、翻訳品質はまだ評価されていません。翻訳できない文は空白になるか英語で表示されることがあるため、ご自身で確認してください。",
  "langs.legend.missing": "ある動画の言語の下にない字幕の言語は選べません。",
  "langs.limitsTitle": "制限",
  "langs.limit.languages": "ほかの言語の動画、たとえば韓国語やスペイン語の音声は認識しません。",
  "langs.limit.chinese": "中国語は標準中国語のことです。広東語には対応しておらず、言語の推定で広東語の動画が中国語と判定されることがあります。",
  "langs.limit.rated": "試験的な組み合わせと、中国語から英語への翻訳は、まだネイティブの読者が品質を評価していません。",
  "langs.limit.font": "字幕の焼き込みには、その言語を表示できるフォントがこのパソコンに必要です。ない場合は、インストールするフォントをウィンドウが表示します。",
  "langs.limit.track": "動画に音声トラックが複数あるときは、最初のトラックを使います。",
} satisfies Record<keyof typeof en, string>;
