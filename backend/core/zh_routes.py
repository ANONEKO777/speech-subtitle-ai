"""The rows of the table that says how a Mandarin talk is translated into each target language.

English is the target of a Chinese talk that names none, so the Chinese source's own fields are the
`en` row applied (`source_langs`). The length limits come from the Z0 measurements
(`docs/ZH-ASR-DECISION.md`, section 8): they sit above the 90th percentile of the ratio of output
characters to Chinese characters over 319 cues a target.

Chinese into Japanese has its own problem: the two share their characters, so a reply that copies
the Chinese looks like Japanese to a check of the script alone. A Japanese sentence of any length
has kana in it, and the kanji it writes are in the Japanese character set, so those two things are
what the reply is checked for.
"""

from __future__ import annotations

import re
from types import MappingProxyType

from backend.core.ja_terms import JaTerm
from backend.core.languages import Density
from backend.core.target_routes import OnFailure, SummaryNotes, TargetRoute

ENTRIES = (
    '{"id": 7, "zh": "[[7]]上個月，我做了一件有點[[8]]離譜的事。"} '
    'and {"id": 9, "zh": "我送出了 2,000 個 PR。"}'
)

_TONE = (
    "- Keep the speaker's spoken tone. Be natural and accurate. Do not add or remove "
    'information. Leave out spoken Chinese filler and padding such as "嗯", "呃", "啊", "那個" '
    '(那个), "這個" (这个), "就是" and "然後" (然后), and the second of two words the speaker said '
    "twice while thinking, when <<NAME>> does not need them<<FILLER_NOT>>. Leave fillers out only "
    "from the cue they are in, and never move words between cues. A cue that holds only a filler "
    "gets <<FILLER_CUE>>."
)
_SUBJECT = (
    "- Chinese often leaves the subject out. Read the context to find who or what each sentence "
    "is about, and write that subject only when <<NAME>> needs it. Never invent a subject, a "
    "person or a number that the sentence and its context do not give."
)
_LATIN_WORD = "- A Latin word the speaker says inside a Chinese sentence stays in Latin letters."
_SAME_TERM = "- Use the same translation for a name or term everywhere."
_ONLY_WHAT_SAID = (
    "- Translate only what the Chinese says. Never add a reason, a link such as {link}, a clause "
    "or a name that the sentence does not have, and never turn a plain statement into an "
    "explanation."
)
_MISHEARD = (
    "- The Chinese comes from speech recognition and may contain mishearings. Use the context to "
    "pick the most likely meaning."
)

_EN_RULES = "\n".join(
    (
        _TONE,
        _SUBJECT,
        "- Write English only. Never leave a Chinese character in the translation.",
        "- A Chinese person's or place's name is written in pinyin, family name first (王小明 is "
        "Wang Xiaoming, 成都 is Chengdu). A foreign name that Chinese spells by its sound or "
        "translates is written the way English writes it, never in pinyin (特朗普 and 川普 are "
        "Trump, 微軟 is Microsoft, 虛幻引擎 is Unreal Engine). A company, product or work with a "
        "usual English name takes that name. The speech recognition garbles names, so take the "
        "name the context gives, not a literal copy of the garbled sound.",
        _LATIN_WORD,
        _SAME_TERM,
        _ONLY_WHAT_SAID.format(link='"in order to solve this problem" or "therefore"'),
        "- Keep every number exactly. Convert the Chinese units correctly (三萬 is 30,000, "
        "兩億 is 200 million) and keep decimals and percentages as spoken.",
        "- Write plain spoken English, with contractions where a speaker would use them, and the "
        "terms English-speaking people use in the field of the talk.",
        _MISHEARD,
    )
)
_JA_RULES = "\n".join(
    (
        _TONE,
        _SUBJECT,
        "- Write Japanese with kana and the kanji forms Japan writes (国, 学, 会, 発, 説). Never "
        "copy a Chinese sentence, a word only Chinese uses or a Simplified or Chinese-only "
        "character.",
        "- A Chinese person's or place's name is written in the kanji Japan writes. A foreign "
        "name that Chinese spells by its sound or translates is written the way Japanese writes "
        "it, in katakana or Latin letters, never in its Chinese characters (特朗普 and 川普 are "
        "トランプ, 微軟 is Microsoft, 虛幻引擎 is Unreal Engine). The speech recognition garbles "
        "names, so take the name the context gives, not a literal copy of the garbled sound.",
        _LATIN_WORD,
        "- An English sentence or clause the speaker says is translated into Japanese. Only "
        "single words, names and terms stay in Latin letters.",
        "- Never turn a spoken 嗯 or 呃 into a Japanese filler such as うん, ええ, ええと, えー, "
        "うーん or あの inside a cue that has other words. Leave it out.",
        _SAME_TERM,
        _ONLY_WHAT_SAID.format(link="この問題を解決するために or そのため"),
        "- Keep every number exactly, including decimals and percentages.",
        "- Chinese words written with kanji often mean something else in Japanese (手紙, 汽車, "
        "勉強, 質量). Translate the meaning, never the characters.",
        _MISHEARD,
    )
)
_LEFTOVER = (
    "- Translate every Chinese word except names, product names and technical terms that are "
    "normally written in Latin letters. Do not leave Chinese words in the <<NAME>>."
)

_EN_EXAMPLE = (
    '{"translations": [{"id": 7, "text": "[[7]]Last month, I did something a bit '
    '[[8]]outrageous."}, {"id": 9, "text": "I shipped 2,000 PRs."}]}'
)
_JA_EXAMPLE = (
    '{"translations": [{"id": 7, "text": "[[7]]先月、ちょっと'
    '[[8]]とんでもないことをやりました。"}, {"id": 9, "text": "PRを2,000件出しました。"}]}'
)


def _name(simplified: str, traditional: str, written: str) -> JaTerm:
    """A company or product Chinese names in its own characters, in both scripts. The source text
    is Traditional unless the recogniser's own script was kept."""
    if simplified == traditional:
        return JaTerm(traditional, written)
    return JaTerm(
        f"{traditional}|{simplified}",
        written,
        literal=False,
        hint=f"{traditional} ({simplified})",
    )


_EN_NAMES = (
    _name("虚幻引擎", "虛幻引擎", "Unreal Engine"),
    _name("微软", "微軟", "Microsoft"),
    _name("谷歌", "谷歌", "Google"),
    _name("苹果公司", "蘋果公司", "Apple"),
    _name("辉达", "輝達", "NVIDIA"),
    _name("英伟达", "英偉達", "NVIDIA"),
    _name("腾讯", "騰訊", "Tencent"),
    _name("阿里巴巴", "阿里巴巴", "Alibaba"),
    _name("字节跳动", "字節跳動", "ByteDance"),
    _name("华为", "華為", "Huawei"),
    _name("索尼", "索尼", "Sony"),
    _name("任天堂", "任天堂", "Nintendo"),
    _name("特朗普", "特朗普", "Trump"),
)
_JA_WRITES = {
    "Tencent": "テンセント",
    "Alibaba": "アリババ",
    "Huawei": "ファーウェイ",
    "Sony": "ソニー",
    "Nintendo": "任天堂",
    "Trump": "トランプ",
}
_JA_NAMES = tuple(
    JaTerm(term.ja, _JA_WRITES.get(term.zh, term.zh), literal=term.literal, hint=term.hint)
    for term in _EN_NAMES
)

_HAN = re.compile("[㐀-䶿一-鿿]")
_KANA = re.compile("[぀-ヿㇰ-ㇿｦ-ﾟ]")
_MIN_HAN_TO_REQUIRE = 5
_MIN_HAN_OF_A_CHINESE_NOTE = 7
_MIN_KANJI_WITHOUT_KANA = 12
_JOYO_BEYOND_SHIFT_JIS = frozenset("𠮟塡剝頰")


def _needs_script(source: str) -> bool:
    """A cue with this many characters has words to translate. A cue of "好" may come back as a
    single mark."""
    return len(_HAN.findall(source)) >= _MIN_HAN_TO_REQUIRE


def _english_problem(text: str) -> str | None:
    """A cue in English may hold no other script at all, which the English target checks. This
    one is for the notes of the summary, where a name may stay in its characters but a sentence
    left in Chinese may not."""
    if len(found := _HAN.findall(text)) >= _MIN_HAN_OF_A_CHINESE_NOTE:
        return f"still holds Chinese {''.join(found[:12])}; write English"
    return None


_LATIN_LETTER = re.compile("[A-Za-z]")
_LATIN_PER_HAN = 2
_KANA_PER_FOREIGN = 3


def _english_kept_note(text: str) -> str | None:
    """Whether a note that no reply got past `_english_problem` is still English: one that quotes
    a title in its characters has far more Latin letters than those."""
    if len(_LATIN_LETTER.findall(text)) < _LATIN_PER_HAN * len(_HAN.findall(text)):
        return "is mostly Chinese"
    return None


def _in_charset(charset: str, char: str) -> bool:
    try:
        char.encode(charset)
    except UnicodeEncodeError:
        return False
    return True


def _in_japanese_set(char: str) -> bool:
    return char in _JOYO_BEYOND_SHIFT_JIS or _in_charset("cp932", char)


def _only_japan_writes(char: str) -> bool:
    """A form of a character that Japan writes and neither Taiwan nor China does (売, 発)."""
    return (
        _in_charset("cp932", char)
        and not _in_charset("cp950", char)
        and not _in_charset("gb2312", char)
    )


def _japanese_problem(text: str) -> str | None:
    han = _HAN.findall(text)
    if foreign := sorted({char for char in han if not _in_japanese_set(char)}):
        return f"uses Chinese characters Japanese does not write {''.join(foreign)}; write Japanese"
    if len(han) >= _MIN_KANJI_WITHOUT_KANA and not _KANA.search(text):
        return "has no kana, so it is Chinese; write Japanese"
    return None


def _japanese_kept_note(text: str) -> str | None:
    """Whether a note that no reply got past `_japanese_problem` is still Japanese: one that
    quotes a title or a name in its Chinese characters has far more kana than those."""
    foreign = sum(not _in_japanese_set(char) for char in _HAN.findall(text))
    if len(_KANA.findall(text)) < _KANA_PER_FOREIGN * max(1, foreign):
        return "is mostly Chinese"
    return None


def _copied_chinese(translation: str, source: str) -> str | None:
    """A reply of kanji alone to a sentence that has words to translate is the Chinese again, or
    a word list no subtitle should be, unless it writes a character as only Japan does: a title
    such as 販売形態、特徴 is Japanese."""
    if (
        _needs_script(source)
        and len(_HAN.findall(translation)) >= _MIN_HAN_TO_REQUIRE
        and not _KANA.search(translation)
        and not any(map(_only_japan_writes, _HAN.findall(translation)))
    ):
        return "has no kana, so it is still Chinese; write a Japanese sentence"
    return None


_ENGLISH_PUNCTUATION = str.maketrans(
    {
        "，": ", ",
        "。": ". ",
        "、": ", ",
        "？": "? ",
        "！": "! ",
        "：": ": ",
        "；": "; ",
        "（": " (",
        "）": ") ",
        "《": '"',
        "》": '"',
    }
)
_SPACES = re.compile(r"  +")
_SPACE_BEFORE_MARK = re.compile(r" +(?=[,.?!:;)](?:\s|$))")


def _english_clean(text: str) -> str:
    """Chinese marks a model carried over become English ones. A mark left standing alone, where
    the target's own clean-up took a filler out from before it, goes back to its word."""
    if text != (plain := text.translate(_ENGLISH_PUNCTUATION)):
        plain = _SPACES.sub(" ", plain).strip()
    return _SPACE_BEFORE_MARK.sub("", plain)


_JA_HESITATION = re.compile(
    r"(?:ええと|えーと|えっと|うーん)(?:、|(?=。|\Z))|(?:(?<![^。？！、])(?:うん|あの|ええ+|えー+))、"
)
_NOTHING_SAID = re.compile(r"[、。？！…\s]*")


def _japanese_clean(text: str) -> str:
    """The full-width comma is Chinese; Japanese writes 、. A hesitation sound the model wrote for
    a spoken 嗯 or 呃 is taken out, unless the cue holds nothing else."""
    text = text.replace("，", "、")
    said = _JA_HESITATION.sub("", text)
    return text if _NOTHING_SAID.fullmatch(said) else said


_NOTES_FILE = "summarize_map_zh_to.md"
_EN_NOTES = SummaryNotes(
    _NOTES_FILE,
    "- Write every field in English, never in Chinese.\n"
    "- A product, company or tool name stays in Latin letters. A Chinese person's or place's name "
    "is written in pinyin, and a foreign name that Chinese spells by its sound is written the way "
    "English writes it. Take the name the context gives, not a literal copy of a garbled sound.",
    "35 words",
    "12 words",
)
_JA_NOTES = SummaryNotes(
    _NOTES_FILE,
    "- Write every field in Japanese with kana and the kanji forms Japan writes, never in "
    "Chinese and never with Simplified characters.\n"
    "- A product, company or tool name stays in Latin letters or its usual katakana. A Chinese "
    "person's or place's name is written in the kanji Japan writes. Take the name the context "
    "gives, not a literal copy of a garbled sound.",
    "60 Japanese characters",
    "20 Japanese characters",
)

HOME_TARGET = "en"
ROUTES = MappingProxyType(
    {
        "en": TargetRoute(
            rules=_EN_RULES,
            leftover=_LEFTOVER,
            example=_EN_EXAMPLE,
            density=Density(7.4, 8, 0.3),
            problem=_english_problem,
            needs_script=_needs_script,
            clean=_english_clean,
            terms=_EN_NAMES,
            notes=_EN_NOTES,
            on_failure=OnFailure.LEAVE_EMPTY,
            kept_note=_english_kept_note,
        ),
        "ja": TargetRoute(
            rules=_JA_RULES,
            leftover=_LEFTOVER,
            example=_JA_EXAMPLE,
            density=Density(2.7, 8, 0.4),
            problem=_japanese_problem,
            needs_script=_needs_script,
            clean=_japanese_clean,
            terms=_JA_NAMES,
            notes=_JA_NOTES,
            on_failure=OnFailure.LEAVE_EMPTY,
            experimental=True,
            against_source=_copied_chinese,
            kept_note=_japanese_kept_note,
        ),
    }
)
