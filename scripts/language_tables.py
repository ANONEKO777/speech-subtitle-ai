"""The language tables of the four READMEs and their guides, written from the app's own tables.

    uv run python scripts/language_tables.py           check: exit 1 naming each page that differs
    uv run python scripts/language_tables.py --write   rewrite the block in each page

Each README and each guide (`GUIDES`) holds one block between `BEGIN` and `END`. The README block
lists what each video language can be translated into and which pairs are experimental. The guide
block lists what each video language needs and the code of each subtitle language. Both are made
from `SOURCES` and `LANGUAGES`, so the pages cannot say something the app does not do. Only the
words are here, one set per README language. A language or an engine with no words here stops the
script with the name of what is missing.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from backend.core.languages import LANGUAGES
from backend.core.source_langs import SOURCES, Need, SourceLanguage

ROOT = Path(__file__).resolve().parents[1]

BEGIN = (
    "<!-- languages:begin. Written by `uv run python scripts/language_tables.py --write` "
    "from the app's language tables. Edit the script, not this block. -->"
)
END = "<!-- languages:end -->"


@dataclass(frozen=True, slots=True)
class Words:
    sources: Mapping[str, str]
    targets: Mapping[str, str]
    engines: Mapping[str, str]
    """The files of each speech engine a source may need, by engine id."""
    gpu: str
    nothing: str
    joiner: str
    and_: str
    supported: str
    experimental: str
    colon: str
    head_needs: tuple[str, str, str, str]
    head_targets: tuple[str, str]
    head_codes: tuple[str, str]
    legend: str
    legend_needs: str


QWEN3 = "crispasr-qwen3-asr-1.7b"

WORDS: Mapping[str, Words] = {
    "README.md": Words(
        sources={
            "en": "English",
            "ja": "Japanese",
            "ja+en": "Japanese and English mixed",
            "zh": "Chinese (Mandarin)",
        },
        targets={
            "zh-TW": "Traditional Chinese (Taiwan)",
            "zh-CN": "Simplified Chinese",
            "en": "English",
            "ja": "Japanese",
            "ko": "Korean",
            "es": "Spanish",
            "fr": "French",
            "de": "German",
            "pt": "Portuguese (Brazil)",
            "it": "Italian",
            "ru": "Russian",
            "vi": "Vietnamese",
            "th": "Thai",
            "id": "Indonesian",
        },
        engines={QWEN3: "the Qwen3-ASR speech engine files, which the 24 GB model set installs"},
        gpu="a GPU (no CPU mode)",
        nothing="Nothing extra",
        joiner=", ",
        and_=" and ",
        supported="Supported",
        experimental="Experimental",
        colon=": ",
        head_needs=("Video language", "Code", "Subtitles by default", "Needs on your computer"),
        head_targets=("Video language", "Subtitle languages"),
        head_codes=("Code", "Subtitle language"),
        legend=(
            "**Supported** pairs are regular choices. **Experimental** pairs work, but their "
            "translation quality has not been rated yet: a sentence may fail and be left blank or "
            "shown in English, and the window labels them “experimental”. A subtitle language "
            "that is not listed for a "
            "video language is not available for it."
        ),
        legend_needs="“Nothing extra” means the speech model your profile installs is enough.",
    ),
    "README.zh-TW.md": Words(
        sources={
            "en": "英文",
            "ja": "日文",
            "ja+en": "日文與英文混合",
            "zh": "中文（國語）",
        },
        targets={
            "zh-TW": "繁體中文（台灣）",
            "zh-CN": "簡體中文",
            "en": "英文",
            "ja": "日文",
            "ko": "韓文",
            "es": "西班牙文",
            "fr": "法文",
            "de": "德文",
            "pt": "葡萄牙文（巴西）",
            "it": "義大利文",
            "ru": "俄文",
            "vi": "越南文",
            "th": "泰文",
            "id": "印尼文",
        },
        engines={QWEN3: "Qwen3-ASR 語音引擎的檔案（24 GB 的模型組會安裝）"},
        gpu="一張顯示卡（沒有 CPU 模式）",
        nothing="不需要額外的東西",
        joiner="、",
        and_="，以及 ",
        supported="支援",
        experimental="實驗性",
        colon="：",
        head_needs=("影片語言", "代碼", "預設字幕語言", "電腦需要"),
        head_targets=("影片語言", "可以輸出的字幕語言"),
        head_codes=("代碼", "字幕語言"),
        legend=(
            "**支援**是一般的選項。**實驗性**可以用，但翻譯品質還沒有評分，有些句子可能翻不出來，"
            "會留空或改用英文顯示，視窗會標上「實驗性」。沒有列在某個影片語言後面的字幕語言，就是這種影片還不能輸出。"
        ),
        legend_needs="「不需要額外的東西」是指設定檔安裝的語音模型就夠了。",
    ),
    "README.zh-CN.md": Words(
        sources={
            "en": "英语",
            "ja": "日语",
            "ja+en": "日语与英语混合",
            "zh": "中文（普通话）",
        },
        targets={
            "zh-TW": "繁体中文（台湾）",
            "zh-CN": "简体中文",
            "en": "英语",
            "ja": "日语",
            "ko": "韩语",
            "es": "西班牙语",
            "fr": "法语",
            "de": "德语",
            "pt": "葡萄牙语（巴西）",
            "it": "意大利语",
            "ru": "俄语",
            "vi": "越南语",
            "th": "泰语",
            "id": "印度尼西亚语",
        },
        engines={QWEN3: "Qwen3-ASR 语音引擎的文件（24 GB 的模型组会安装）"},
        gpu="一块显卡（没有 CPU 模式）",
        nothing="不需要额外的东西",
        joiner="、",
        and_="，以及 ",
        supported="支持",
        experimental="实验性",
        colon="：",
        head_needs=("视频语言", "代码", "默认字幕语言", "电脑需要"),
        head_targets=("视频语言", "可以输出的字幕语言"),
        head_codes=("代码", "字幕语言"),
        legend=(
            "**支持**是普通的选项。**实验性**可以用，但翻译质量还没有评分，有些句子可能翻译不出来，"
            "会留空或改用英文显示，窗口会标上“实验性”。没有列在某个视频语言后面的字幕语言，就是这种视频还不能输出。"
        ),
        legend_needs="“不需要额外的东西”是指配置方案安装的语音模型就够了。",
    ),
    "README.ja.md": Words(
        sources={
            "en": "英語",
            "ja": "日本語",
            "ja+en": "日本語と英語の混在",
            "zh": "中国語（標準中国語）",
        },
        targets={
            "zh-TW": "繁体字中国語（台湾）",
            "zh-CN": "簡体字中国語",
            "en": "英語",
            "ja": "日本語",
            "ko": "韓国語",
            "es": "スペイン語",
            "fr": "フランス語",
            "de": "ドイツ語",
            "pt": "ポルトガル語（ブラジル）",
            "it": "イタリア語",
            "ru": "ロシア語",
            "vi": "ベトナム語",
            "th": "タイ語",
            "id": "インドネシア語",
        },
        engines={
            QWEN3: "Qwen3-ASR 音声エンジンのファイル（24 GB のモデルセットがインストールします）"
        },
        gpu="GPU（CPU モードはありません）",
        nothing="追加で必要なものはありません",
        joiner="、",
        and_="、",
        supported="対応",
        experimental="試験的",
        colon="：",
        head_needs=("動画の言語", "コード", "既定の字幕の言語", "パソコンに必要なもの"),
        head_targets=("動画の言語", "出せる字幕の言語"),
        head_codes=("コード", "字幕の言語"),
        legend=(
            "**対応**は通常の選択肢です。**試験的**は使えますが、翻訳品質はまだ評価されていません。"
            "翻訳できない文は空白になるか英語で表示されることがあり、ウィンドウには「試験的」と表示します。"
            "ある動画の言語の行にない字幕の言語は、その動画では使えません。"
        ),
        legend_needs=(
            "「追加で必要なものはありません」は、プロファイルがインストールする音声モデルだけで動くという意味です。"
        ),
    ),
}


class MissingWords(KeyError):
    pass


def _word(table: Mapping[str, str], key: str, what: str, readme: str) -> str:
    try:
        return table[key]
    except KeyError:
        raise MissingWords(f"{readme} has no words for the {what} {key!r}") from None


def _needs(source: SourceLanguage, words: Words, readme: str) -> str:
    said: list[str] = []
    for need in source.needs:
        if need is Need.GPU:
            said.append(words.gpu)
        elif need is Need.ENGINE_FILES:
            said.append(_word(words.engines, source.asr_engine or "", "speech engine", readme))
    if not said:
        return words.nothing
    text = words.and_.join(said)
    return text[0].upper() + text[1:]


def _row(cells: tuple[str, ...]) -> str:
    return "| " + " | ".join(cells) + " |"


def _table(head: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    return "\n".join([_row(head), _row(tuple("---" for _ in head)), *(_row(row) for row in rows)])


def _source_name(source: SourceLanguage, readme: str) -> str:
    return _word(WORDS[readme].sources, source.code, "video language", readme)


def _target_name(code: str, readme: str) -> str:
    return _word(WORDS[readme].targets, code, "subtitle language", readme)


def _between_markers(*parts: str) -> str:
    return "\n\n".join([BEGIN, *parts, END])


def block(readme: str) -> str:
    """The block of `readme`, markers included: what each video language can be translated into."""
    words = WORDS[readme]
    targets: list[tuple[str, ...]] = []
    for source in SOURCES.values():
        stable = [t.code for t in source.supported_targets() if not source.experimental(t)]
        trial = [t.code for t in source.supported_targets() if source.experimental(t)]
        parts = [
            f"**{label}**{words.colon}{words.joiner.join(_target_name(c, readme) for c in codes)}"
            for label, codes in ((words.supported, stable), (words.experimental, trial))
            if codes
        ]
        targets.append((_source_name(source, readme), "<br>".join(parts)))
    return _between_markers(_table(words.head_targets, targets), words.legend)


def guide_block(readme: str) -> str:
    """The block of the guide of `readme`, markers included: what each video language needs, and
    the code of each subtitle language."""
    words = WORDS[readme]
    needs = [
        (
            _source_name(source, readme),
            f"`{source.code}`",
            _target_name(source.home, readme),
            _needs(source, words, readme),
        )
        for source in SOURCES.values()
    ]
    codes = [(f"`{code}`", _target_name(code, readme)) for code in LANGUAGES]
    return _between_markers(
        _table(words.head_needs, needs), words.legend_needs, _table(words.head_codes, codes)
    )


GUIDES: Mapping[str, str] = {
    readme: "docs/GUIDE" + readme.removeprefix("README") for readme in WORDS
}


def _pages() -> list[tuple[str, str]]:
    """Every page that holds a block, with the block it must hold."""
    return [
        page
        for readme in WORDS
        for page in ((readme, block(readme)), (GUIDES[readme], guide_block(readme)))
    ]


def _span(text: str, page: str) -> tuple[int, int]:
    start = text.find(BEGIN)
    end = text.find(END)
    if start < 0 or end < start or text.count(BEGIN) != 1 or text.count(END) != 1:
        raise ValueError(f"{page} must hold the language block markers exactly once")
    return start, end + len(END)


def stale(root: Path = ROOT) -> list[str]:
    """The pages whose block differs from what the language tables give."""
    out: list[str] = []
    for page, want in _pages():
        text = (root / page).read_text(encoding="utf-8").replace("\r\n", "\n")
        start, end = _span(text, page)
        if text[start:end] != want:
            out.append(page)
    return out


def write(root: Path = ROOT) -> list[str]:
    """Rewrite the block of each page that differs, and return their names."""
    changed = stale(root)
    for page, want in _pages():
        if page in changed:
            path = root / page
            text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
            start, end = _span(text, page)
            path.write_text(text[:start] + want + text[end:], encoding="utf-8", newline="\n")
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check or rewrite the language tables of the READMEs and guides."
    )
    parser.add_argument("--write", action="store_true", help="rewrite the blocks that differ")
    args = parser.parse_args(argv)
    if args.write:
        for page in write():
            print(f"rewrote the language tables of {page}")
        return 0
    if found := stale():
        for page in found:
            print(
                f"{page}: the language tables differ from the app's; run "
                "`uv run python scripts/language_tables.py --write`",
                file=sys.stderr,
            )
        return 1
    print("the language tables of every README and guide match the app's")
    return 0


if __name__ == "__main__":
    sys.exit(main())
