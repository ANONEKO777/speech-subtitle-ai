"""The languages a talk can be spoken in, as one typed table.

What differs between source languages lives in a `SourceLanguage`: the names of the files that
hold what was said, the cue rules, the wording of the translation and summary prompts, how long a
translation may be next to it, and the check a translation must pass. The rest of the code asks the
`SourceLanguage` it was given and never tests for a language code. English is the default and its
files, prompts and cue rules are exactly what the first release made.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType

from backend.core import mixed_routes, unspaced, zh_routes
from backend.core.ja_routes import HOME_RULES, ROUTES
from backend.core.ja_terms import JA_TERMS, JaTerm, fix_from_source
from backend.core.kana import romanize_katakana
from backend.core.languages import DEFAULT_CODE, LANGUAGES, Density, Language
from backend.core.model import DEFAULT_SOURCE
from backend.core.segmenter import CueRules
from backend.core.target_routes import OnFailure, Screen, TargetRoute
from backend.core.zh_script import TRADITIONAL, Conversion
from backend.core.zh_tw import (
    japanese_only_chars,
    taiwan_terms_from_japanese,
    traditional_from_japanese,
)

ENGLISH = DEFAULT_SOURCE
JAPANESE = "ja"
CHINESE = "zh"

_KANA = re.compile("[぀-ヿㇰ-ㇿｦ-ﾟ]")
_LATIN_WORD = re.compile(r"[A-Za-z0-9]+")
_CJK = re.compile("[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]")
_KATAKANA_MIDDLE_DOT = "・"
_MIDDLE_DOT = "·"


class UnknownSource(ValueError):
    pass


class Need(StrEnum):
    """What a source language needs on the machine beyond the speech model of the profile."""

    ENGINE_FILES = "engine_files"
    """The files of its own speech engine (`asr_engine`)."""
    GPU = "gpu"
    """A GPU, because its own engine has no CPU build."""


@dataclass(frozen=True, slots=True)
class SourceFiles:
    """The names of the files that hold the talk as it was said."""

    subs: str
    srt: str


@dataclass(frozen=True, slots=True)
class SourcePrompt:
    """What `prompts/translate.md` needs to know about the language it translates from. `name`
    stands for the language in the rules and `key` is the field of each entry that holds the text.
    `entries` is the example's input, `rules` replaces the rules about the speech itself and
    `leftover` is the rule about words left untranslated. `examples` gives the worked reply for
    the target languages that have one, or is empty when the target's own example is the reply."""

    name: str
    key: str
    entries: str
    rules: str
    leftover: str
    examples: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class SourceLanguage:
    code: str
    name: str
    native: str
    files: SourceFiles
    cues: CueRules
    prompt: SourcePrompt
    summary_map: str
    """The file in `prompts/` that tells the model how to take notes on one part of the talk."""
    chars_per_token: float
    chars_per_word: float
    """How long a word is, for sizing a part of the talk: the text has no spaces to count."""
    sentence_end: re.Pattern[str]
    density: Density | None
    """How long a translation may be next to its source, when that is not what the target says."""
    targets: frozenset[str] | None
    """The target languages with a worked example and a tested prompt, or None for all."""
    problem: Callable[[str], str | None]
    clean: Callable[[str], str]
    mends_glossary: bool
    """The glossary terms are written in the source's own script, so a translation that copies one
    is mended with the term's fixed translation."""
    repair: Callable[[str], str] | None
    """What is done to a translation that failed every attempt, before it is checked once more
    without its length. None keeps the source text in its place."""
    fonts: tuple[str, ...]
    """The families a burned-in subtitle may write the source text in, best first."""
    rejects_bare_punctuation: bool = False
    """A translation with no letter or digit in it, such as 「。」, is a bad reply: the sentence it
    belongs to was put in the cue before it."""
    members: tuple[SourceLanguage, ...] = ()
    """For a talk in more than one language, the language of each cue. Every other field is then the
    talk's as a whole: the files, the summary notes and the checks of the notes. A route applies to
    each member as well, so a cue is translated by the route of the language it was spoken in."""
    asr_engine: str | None = None
    """The one speech recognition engine that can do this source, when it is not the default."""
    terms: tuple[JaTerm, ...] = ()
    """The terms of the language with the Taiwan form of each. A request names the ones its text
    has."""
    sentence_continues: re.Pattern[str] | None = None
    """What a cue starts with when it goes on with the sentence the cue before it ended on, for a
    language whose speech has no full stops to end a sentence by."""
    fix_from_source: Callable[[str, str, Collection[str]], str] | None = None
    """Rewrites a translation given the source text of the whole sentence it belongs to, for the
    words only the source can tell apart. The third argument is the terms of the glossary, whose own
    translations the rewrite leaves alone."""
    routes: Mapping[str, TargetRoute] = field(default_factory=lambda: MappingProxyType({}))
    """The other targets of `targets`, each as the fields of this language that change with it. The
    fields above describe the home target. `toward` applies a route."""
    needs_script: Callable[[str], bool] | None = None
    """Whether a source text has words that must come back in the target's script, when the target
    cannot tell from the text of an unspaced language."""
    summary_marks: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    """The text for the marks in the summary notes prompt, when the prompt has any."""
    on_failure: OnFailure = OnFailure.KEEP_SOURCE
    """What a cue gets when every attempt at it failed."""
    home: str = DEFAULT_CODE
    """The target a job gets when it names none (`default_target`). The fields above describe the
    translation into it."""
    against_source: Callable[[str, str], str | None] | None = None
    """What is wrong with a translation that only its source text shows, given both."""
    clean_from_source: Callable[[str, str], str] | None = None
    """The clean-up of a translated cue that only its source text allows, given both."""
    kept_note: Callable[[str], str | None] | None = None
    """What is wrong with a note that broke `problem`, when no reply passed. A note it accepts is
    kept as written. Any other is left out, as every one is when None."""
    script: Conversion | None = None
    """The characters the recognised text is rewritten in before it is cut into cues, unless the
    job keeps the recogniser's own. None leaves it as it was recognised."""
    engine: str = "whispercpp"
    """The speech recognition engine a job gets when it names none (`default_engine`). "auto" lets
    the profile of the machine pick one."""
    reply_tokens: int | None = None
    """The most tokens a reply to a translation request may have, or None for no limit."""
    echo_limit: int | None = None
    """A rejected translation of more characters than this is not sent back with the reason, or
    None to send back any. A model that is shown a runaway reply writes it again."""
    screen: Screen | None = None
    """How the translated subtitles go on screen, for a route that cuts them into screens."""

    @property
    def mixed(self) -> bool:
        return bool(self.members)

    @property
    def needs(self) -> tuple[Need, ...]:
        """What this machine must have for a job in this language, beyond the profile's model."""
        return () if self.asr_engine is None else (Need.GPU, Need.ENGINE_FILES)

    @property
    def checks_notes(self) -> bool:
        """Whether `problem` can refuse a note or a line of the summary."""
        return self.problem is not _no_problem

    def of(self, code: str) -> SourceLanguage:
        """The language of a cue spoken in `code`: this one, or its member for a mixed talk."""
        return next((member for member in self.members if member.code == code), self)

    @property
    def spaced(self) -> bool:
        return not self.cues.unspaced

    def supports(self, target: Language) -> bool:
        """A language is never a target of its own speech: the files of the two would be one."""
        if target.code == self.code:
            return False
        return self.targets is None or target.code in self.targets

    def supported_targets(self) -> tuple[Language, ...]:
        """The target languages of this source, in the order of the language table."""
        return tuple(lang for lang in LANGUAGES.values() if self.supports(lang))

    def allowed_targets(self) -> str:
        return ", ".join(lang.code for lang in self.supported_targets())

    def experimental(self, target: Language) -> bool:
        """Whether the translation of this source into `target` is labelled experimental."""
        route = self.routes.get(target.code)
        return route.experimental if route else target.quality == "experimental"

    def toward(self, target: Language) -> SourceLanguage:
        """This language as it is translated into `target`: the rules, checks, terms and notes of
        the target's row. The home target, and a target with no row, is this language itself."""
        route = self.routes.get(target.code)
        return self if route is None else self.under(target.code, route)

    def under(self, target: str, route: TargetRoute) -> SourceLanguage:
        """This language with the fields of `route`, its translation into `target`. Each member of a
        talk in more than one language is taken to `target` by its own route."""
        prompt = SourcePrompt(
            self.prompt.name,
            self.prompt.key,
            self.prompt.entries,
            route.rules,
            route.leftover,
            {target: route.example},
        )
        return replace(
            self,
            prompt=prompt,
            summary_map=route.notes.file,
            density=route.density,
            problem=route.problem,
            clean=route.clean,
            repair=None,
            terms=route.terms,
            fix_from_source=None,
            routes=MappingProxyType({}),
            needs_script=route.needs_script,
            summary_marks=MappingProxyType(route.notes.marks),
            on_failure=route.on_failure,
            against_source=route.against_source,
            clean_from_source=route.clean_from_source,
            kept_note=route.kept_note,
            screen=route.screen,
            members=tuple(member.toward(LANGUAGES[target]) for member in self.members),
        )

    def example(self, target: Language) -> str:
        return self.prompt.examples.get(target.code) or target.prompt.example

    def flat(self, text: str) -> str:
        """The lines of a cue as one line."""
        lines = text.split("\n")
        return " ".join(lines) if self.spaced else unspaced.join(lines)

    def prose(self, texts: Sequence[str]) -> str:
        """The text of several cues as one run of speech."""
        if self.spaced:
            return " ".join(" ".join(text.split()) for text in texts)
        return unspaced.join([self.flat(text) for text in texts])

    def words(self, text: str) -> int:
        if self.mixed:
            japanese = self.of(JAPANESE)
            kana_and_kanji = len(_CJK.findall(text))
            return len(_LATIN_WORD.findall(text)) + -(
                -kana_and_kanji // round(japanese.chars_per_word)
            )
        if self.spaced:
            return len(text.split())
        return -(-len("".join(text.split())) // round(self.chars_per_word))


_ENGLISH_ENTRIES = (
    '{"id": 7, "en": "[[7]]So last month, I did something pretty [[8]]crazy."} '
    'and {"id": 9, "en": "I shipped 2,000 PRs."}'
)
_ENGLISH_RULES = (
    "- Keep the speaker's spoken tone. Be natural and accurate. Do not add or remove "
    'information. Leave out the filler words "uh", "um" and "er"<<FILLER_NOT>>. The phrase '
    '"you know" used as a filler (as in "so, you know, we shipped it") is left out<<YOU_KNOW>>. '
    'A real question such as "do you know the answer?" is still translated. Leave fillers out '
    "only from the cue they are in, and never move words between cues. A cue that holds only a "
    "filler gets <<FILLER_CUE>>.\n"
    "- Keep product names, company names, people's names, code, file names and commands in their "
    "original spelling. A well-known person or place may be written in <<NAME>>.\n"
    "- The English comes from speech recognition and may contain mishearings. Use the context to "
    "pick the most likely meaning."
)
_ENGLISH_LEFTOVER = (
    "- Translate every English word except names, product names and technical terms that are "
    'normally left in English. Do not leave ordinary words like "just" or "here" in the <<NAME>>.'
)

_JAPANESE_ENTRIES = (
    '{"id": 7, "ja": "[[7]]先月、ちょっと[[8]]とんでもないことをやりました。"} '
    'and {"id": 9, "ja": "二千件のPRを出しました。"}'
)
_JAPANESE_LEFTOVER = (
    "- Translate every Japanese word except names, product names and technical terms that are "
    "normally written in Latin letters. Do not leave Japanese words or kana in the <<NAME>>."
)
_JAPANESE_EXAMPLES = {
    "zh-TW": '{"translations": [{"id": 7, "zh": "[[7]]上個月，我做了一件有點[[8]]離譜的事。"}, '
    '{"id": 9, "zh": "我送出了 2,000 個 PR。"}]}'
}


def _no_problem(text: str) -> str | None:
    return None


def _identity(text: str) -> str:
    return text


def is_bare_punctuation(text: str) -> bool:
    """Whether `text` has no letter, digit or ideograph in it, only marks and spaces."""
    return not any(unicodedata.category(char)[0] in "LN" for char in text)


def _japanese_problem(text: str) -> str | None:
    """What a Chinese translation of Japanese speech still has of Japanese in it. Kana and the
    kanji Japanese writes in its own way are the two ways a model leaves the source behind."""
    if kana := sorted(set(_KANA.findall(text)) - {_KATAKANA_MIDDLE_DOT}):
        return (
            f"still holds Japanese kana {''.join(kana)}; write Chinese, or Latin letters for a name"
        )
    if kanji := japanese_only_chars(text):
        return f"uses Japanese kanji forms {''.join(kanji)}; write Traditional Chinese characters"
    return None


def _japanese_clean(text: str) -> str:
    text = traditional_from_japanese(text.replace(_KATAKANA_MIDDLE_DOT, _MIDDLE_DOT))
    return taiwan_terms_from_japanese(text)


_ENGLISH_SENTENCE_END = re.compile(r"[.?!…][\"')\]”]*\Z")
_JAPANESE_FINAL_FORMS = (
    "(?:(?:ます|ました|ません|でした|ください|ましょう|でしょう)(?:ね|よ)?|です(?:よ)?)"
)
_JAPANESE_SENTENCE_END = re.compile(
    rf"(?:[。！？!?…][」』）)\"”]*|{_JAPANESE_FINAL_FORMS}[。！？!?]?)\Z"
)
_JAPANESE_CONTINUES = re.compile(
    "(?:が|けど|けれど|ので|から|し(?!か|ば|ま|っか)|ね[、。]|よ[、。]|で[、は]|て"
    r"|と(?:(?![ぁ-ん])|いう|いっ|おり|です)|も(?:の[のでをがはにと]|[、。]|\Z)|ば|ため|こと)"
)
"""と goes on with the sentence when a kanji, katakana, Latin letter, mark or the end of the cue
follows (とレビュー, と、, と幸い) or one of とおり, という, といった, とです. A hiragana word after と
(とりあえず, とくに, ときどき, とても, ところで, ともに) starts a sentence. も goes on only as ものの,
もので, ものを, ものが, ものは, ものに, ものと or a bare も."""

ENGLISH_SOURCE = SourceLanguage(
    ENGLISH,
    "English",
    "English",
    SourceFiles("subs.en.json", "en.srt"),
    CueRules(),
    SourcePrompt("English", "en", _ENGLISH_ENTRIES, _ENGLISH_RULES, _ENGLISH_LEFTOVER, {}),
    "summarize_map.md",
    3.5,
    5.0,
    _ENGLISH_SENTENCE_END,
    None,
    None,
    _no_problem,
    _identity,
    False,
    None,
    ("Arial",),
)
JAPANESE_SOURCE = SourceLanguage(
    JAPANESE,
    "Japanese",
    "日本語",
    SourceFiles("subs.ja.json", "ja.srt"),
    CueRules(max_line_chars=40, unspaced=True, max_cps=14.0),
    SourcePrompt(
        "Japanese", "ja", _JAPANESE_ENTRIES, HOME_RULES, _JAPANESE_LEFTOVER, _JAPANESE_EXAMPLES
    ),
    "summarize_map_ja.md",
    1.2,
    2.0,
    _JAPANESE_SENTENCE_END,
    Density(1.1, 8, 0.15),
    frozenset({"zh-TW", *ROUTES}),
    _japanese_problem,
    _japanese_clean,
    True,
    romanize_katakana,
    ("Yu Gothic", "Meiryo", "MS Gothic"),
    rejects_bare_punctuation=True,
    sentence_continues=_JAPANESE_CONTINUES,
    terms=JA_TERMS,
    fix_from_source=fix_from_source,
    routes=ROUTES,
)

_CHINESE_SENTENCE_END = re.compile(r"[。！？!?…][」』）)\"”]*\Z")

_CHINESE_BEFORE_ITS_TARGETS = SourceLanguage(
    CHINESE,
    "Chinese",
    "中文",
    SourceFiles("subs.zh.json", "zh.srt"),
    CueRules(max_line_chars=40, unspaced=True, break_words=unspaced.CHINESE, max_cps=14.0),
    SourcePrompt("Chinese", "zh", zh_routes.ENTRIES, "", "", {}),
    "",
    1.3,
    1.7,
    _CHINESE_SENTENCE_END,
    None,
    frozenset(zh_routes.ROUTES),
    _no_problem,
    _identity,
    True,
    None,
    ("Microsoft JhengHei", "Microsoft YaHei"),
    rejects_bare_punctuation=True,
    home=zh_routes.HOME_TARGET,
    script=TRADITIONAL,
    engine="auto",
    reply_tokens=2048,
    echo_limit=1500,
)
"""What a Mandarin talk is whatever it is translated into. Its home target is a row of
`zh_routes` like the others, so the fields that change with the target are filled from there."""
CHINESE_SOURCE = replace(
    _CHINESE_BEFORE_ITS_TARGETS.under(
        zh_routes.HOME_TARGET, zh_routes.ROUTES[zh_routes.HOME_TARGET]
    ),
    routes=MappingProxyType(
        {code: route for code, route in zh_routes.ROUTES.items() if code != zh_routes.HOME_TARGET}
    ),
)

MIXED = "ja+en"
MIXED_SOURCE = replace(
    JAPANESE_SOURCE,
    code=MIXED,
    name="Japanese and English",
    native="日本語と英語",
    files=SourceFiles("subs.src.json", "src.srt"),
    summary_map="summarize_map_ja_en.md",
    members=(JAPANESE_SOURCE, ENGLISH_SOURCE),
    asr_engine="crispasr-qwen3-asr-1.7b",
    targets=frozenset({"zh-TW", *mixed_routes.ROUTES}),
    routes=mixed_routes.ROUTES,
)

SOURCES: Mapping[str, SourceLanguage] = MappingProxyType(
    {
        source.code: source
        for source in (ENGLISH_SOURCE, JAPANESE_SOURCE, MIXED_SOURCE, CHINESE_SOURCE)
    }
)


def default_target(source: str) -> str:
    """The language a job on speech in `source` translates into when it names none."""
    return get_source(source).home


def default_engine(source: str) -> str:
    """The speech recognition engine a job on speech in `source` uses when it names none."""
    return get_source(source).engine


def is_spaced(code: str) -> bool:
    """Whether speech in `code` has spaces between its words. A code that is not a source language
    (an engine can be given any it knows, such as `auto`) is taken to have them."""
    source = SOURCES.get(code)
    return source is None or source.spaced


def get_source(code: str) -> SourceLanguage:
    """The source language with this code, or `UnknownSource` naming the codes that exist."""
    try:
        return SOURCES[code]
    except KeyError:
        raise UnknownSource(
            f"unknown source language {code!r}; choose one of {', '.join(SOURCES)}"
        ) from None


def _check_targets() -> None:
    """Every row can translate into its home, and every other target it allows has a route. A row
    that allows every language has none: the language table describes each of them."""
    for source in SOURCES.values():
        assert source.home in LANGUAGES, f"{source.code} has an unknown home {source.home}"
        assert source.supports(LANGUAGES[source.home]), (
            f"{source.code} cannot translate into its home"
        )
        for code in source.targets or ():
            assert code == source.home or code in source.routes, (
                f"{source.code} allows {code} and has no route for it"
            )
        for code in source.routes:
            assert code in LANGUAGES, f"{source.code} has a route for the unknown language {code}"
            assert source.targets is not None and code in source.targets, (
                f"{source.code} has a route for {code} that its targets do not list"
            )


_check_targets()
