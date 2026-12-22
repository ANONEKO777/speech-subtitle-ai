"""The rows of the table that says how a Mandarin talk is translated into each target language.

English is the target of a Chinese talk that names none, so the Chinese source's own fields are the
`en` row applied (`source_langs`). The length limits come from the Z0 measurements
(`docs/ZH-ASR-DECISION.md`, section 8): they sit above the 90th percentile of the ratio of output
characters to Chinese characters over 319 cues a target.

Chinese into Japanese has its own problem: the two share their characters, so a reply that copies
the Chinese looks like Japanese to a check of the script alone. A Japanese sentence of any length
has kana in it, and the kanji it writes are in the Japanese character set, so those two things are
what the reply is checked for.

The ten languages after Japanese are built on the row of each language in `wide_targets`, with the
length limit and failure policy of `_WIDE`. The check of each target's own script rejects a Chinese
character in a cue, so a reply that copied the Chinese fails there. Their length limits come from
the measurements in `docs/zh-multilang-evidence.md`, and all ten are experimental: no reader of any
has judged them.
"""

from __future__ import annotations

import re
from types import MappingProxyType

from backend.core.ja_terms import JaTerm
from backend.core.languages import Density
from backend.core.target_routes import OnFailure, Screen, SummaryNotes, TargetRoute
from backend.core.wide_targets import LINE_COLUMNS, WIDE_TARGETS, Problem, WideTarget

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


def _latin_script(name: str) -> str:
    return f"- Write {name} only. Never leave a Chinese character in the translation."


def _own_script(name: str, script: str) -> str:
    return (
        f"- Write {name} in {script}. Never leave a Chinese character in the translation. "
        "Product, company and person names stay in Latin letters."
    )


def _names(name: str) -> str:
    return (
        "- A Chinese person's or place's name is written in pinyin, family name first (王小明 is "
        "Wang Xiaoming, 成都 is Chengdu). A foreign name that Chinese spells by its sound or "
        f"translates is written the way {name} writes it, never in pinyin (特朗普 and 川普 are "
        "Trump, 微軟 is Microsoft, 虛幻引擎 is Unreal Engine). A company, product or work with a "
        f"usual {name} name takes that name. The speech recognition garbles names, so take the "
        "name the context gives, not a literal copy of the garbled sound."
    )


def _rules(script: str, names: str, link: str, numbers: str, wording: str) -> str:
    """The rules of a target written in letters: the Chinese speech's own, and the target's."""
    return "\n".join(
        (
            _TONE,
            _SUBJECT,
            script,
            names,
            _LATIN_WORD,
            _SAME_TERM,
            _ONLY_WHAT_SAID.format(link=link),
            numbers,
            wording,
            _MISHEARD,
        )
    )


_EN_RULES = _rules(
    _latin_script("English"),
    _names("English"),
    '"in order to solve this problem" or "therefore"',
    "- Keep every number exactly. Convert the Chinese units correctly (三萬 is 30,000, "
    "兩億 is 200 million) and keep decimals and percentages as spoken.",
    "- Write plain spoken English, with contractions where a speaker would use them, and the "
    "terms English-speaking people use in the field of the talk.",
)
_WIDE_NUMBERS = (
    "- Keep every number exactly. Convert the Chinese units correctly (三萬 is thirty thousand, "
    "兩億 is two hundred million), keep decimals and percentages as spoken, and write the "
    "number the way the language writes it."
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


def _chinese_left(name: str) -> Problem:
    """A cue in a language written in letters may hold no Chinese character at all, which the
    target's own check sees. This one is for the notes of the summary, where a name may stay in its
    characters but a sentence left in Chinese may not."""

    def problem(text: str) -> str | None:
        if len(found := _HAN.findall(text)) >= _MIN_HAN_OF_A_CHINESE_NOTE:
            return f"still holds Chinese {''.join(found[:12])}; write {name}"
        return None

    return problem


_LATIN_LETTER = re.compile("[A-Za-z]")
_LATIN_PER_HAN = 2
_KANA_PER_FOREIGN = 3


def _english_kept_note(text: str) -> str | None:
    """Whether a note that no reply got past `_chinese_left` is still English: one that quotes a
    title in its characters has far more Latin letters than those."""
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


def _western_marks(text: str) -> str:
    """Chinese marks a model carried over become the marks of a language written in words."""
    if text != (plain := text.translate(_ENGLISH_PUNCTUATION)):
        return _SPACE_BEFORE_MARK.sub("", _SPACES.sub(" ", plain).strip())
    return text


def _english_clean(text: str) -> str:
    """A mark left standing alone, where the target's own clean-up took a filler out from before
    it, goes back to its word. French puts a space before some marks, so only English does this."""
    return _SPACE_BEFORE_MARK.sub("", _western_marks(text))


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


def _notes_rule(name: str) -> str:
    return (
        f"- Write every field in {name}, never in Chinese.\n"
        "- A product, company or tool name stays in Latin letters. A Chinese person's or place's "
        "name is written in pinyin, and a foreign name that Chinese spells by its sound is written "
        f"the way {name} writes it. Take the name the context gives, not a literal copy of a "
        "garbled sound."
    )


_EN_NOTES = SummaryNotes(_NOTES_FILE, _notes_rule("English"), "35 words", "12 words")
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

_HESITATES = re.compile(r"\W*那?\W*[嗯呃]")
"""A Chinese cue that starts with a hesitation sound, or with 那 and one (那呃)."""
_LETTERS_PER_HAN = 2


def _mostly_chinese(text: str) -> str | None:
    """Whether a note that no reply got past `_chinese_left` is still in its own language: one that
    quotes a title in its characters has far more letters than those."""
    han = len(_HAN.findall(text))
    letters = sum(char.isalpha() for char in text) - han
    return "is mostly Chinese" if letters < _LETTERS_PER_HAN * han else None


def _wide_route(target: WideTarget, most_per_zh_char: float, on_failure: OnFailure) -> TargetRoute:
    name = target.name
    left = _chinese_left(name)

    def problem(text: str) -> str | None:
        return left(text) or target.problem(text)

    return TargetRoute(
        rules=_rules(
            _own_script(name, target.script) if target.script else _latin_script(name),
            _names(name),
            target.link,
            _WIDE_NUMBERS,
            f"- Write natural spoken {target.spoken_name}. {target.style_for('Chinese')} Use the "
            f"terms {name}-speaking people use in the field of the talk.",
        ),
        leftover=_LEFTOVER,
        example=target.example,
        density=Density(most_per_zh_char, 8, 0.3),
        problem=problem,
        needs_script=_needs_script,
        clean=_western_marks,
        clean_from_source=target.clean_from_source(_HESITATES),
        terms=_EN_NAMES,
        notes=SummaryNotes(_NOTES_FILE, _notes_rule(name), target.point_limit, target.topic_limit),
        on_failure=on_failure,
        experimental=True,
        kept_note=_mostly_chinese,
        screen=Screen(LINE_COLUMNS, target.fonts),
    )


_WIDE: dict[str, tuple[float, OnFailure]] = {
    "ko": (2.8, OnFailure.ENGLISH_PIVOT),
    "es": (6.0, OnFailure.LEAVE_EMPTY),
    "fr": (6.3, OnFailure.LEAVE_EMPTY),
    "de": (6.4, OnFailure.LEAVE_EMPTY),
    "pt": (5.7, OnFailure.LEAVE_EMPTY),
    "it": (6.0, OnFailure.LEAVE_EMPTY),
    "ru": (5.3, OnFailure.LEAVE_EMPTY),
    "vi": (5.5, OnFailure.LEAVE_EMPTY),
    "th": (4.6, OnFailure.LEAVE_EMPTY),
    "id": (6.0, OnFailure.LEAVE_EMPTY),
}
"""For each target written in words, the most characters of translation per Chinese character and
what a cue that fails every attempt gets. Korean falls back to the English route, as it does for a
Japanese talk: its failures are Chinese characters the model keeps writing inside the Hangul."""

HOME_TARGET = "en"
ROUTES = MappingProxyType(
    {
        "en": TargetRoute(
            rules=_EN_RULES,
            leftover=_LEFTOVER,
            example=_EN_EXAMPLE,
            density=Density(7.4, 8, 0.3),
            problem=_chinese_left("English"),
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
        **{code: _wide_route(WIDE_TARGETS[code], *row) for code, row in _WIDE.items()},
    }
)
