"""What a translation into a language written in words needs, whatever the talk was spoken in.

A source language's routes (`ja_routes`, `zh_routes`) build one `TargetRoute` per target from a row
of `WIDE_TARGETS`: how the listeners are addressed, the linking phrases a translation must not add,
the reply to the prompt's worked example (the same two sentences in every source), the fonts and
summary limits, and the check of the target's own text. What the source adds is its own: the rules
about its speech, its length limits, its terms and the check for its own script left in the reply.

The translation of an unspaced source in a script written in words is about twice as wide as the
cue was cut for, so these routes cut their subtitles into screens of two lines of `LINE_COLUMNS`.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cache
from types import MappingProxyType

from backend.core.languages import LANGUAGES
from backend.core.latin_words import other_language

LINE_COLUMNS = 42
"""A line of a translation written in words. It is the length subtitle style guides commonly give
for Latin and Cyrillic text, a little over the 40 columns of an unspaced cue."""

_ENGLISH_RUN = re.compile(r"(?<![A-Za-z'])(?:[A-Za-z][A-Za-z']*[.,;:!?]? ){3,}[A-Za-z][A-Za-z']*")
_MIN_ENGLISH_WORDS = 3
_LOWERCASE_WORD = re.compile("(?<![A-Za-z'])[a-z]{3,}(?![A-Za-z'])")
_LATIN_IN_HANGUL = re.compile("[가-힣][a-z]")
_LATIN_IN_CYRILLIC = re.compile("[Ѐ-ӿ][a-z]|[a-z][Ѐ-ӿ]")
_VIETNAMESE_MARKS = re.compile(
    "[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]", re.IGNORECASE
)
_MIN_PLAIN_WORDS = 5

_MARKS = "[,，、.。…—–]+"
_ALONE = rf"(?:{_MARKS}|-)(?:\s+|\Z)"
_NOT_ASKED = "(?![?!:;？！：；])"
"""A sound with one of these after it says something ("Euh ?" is "what?"), and without the sound the
mark would open the cue."""
_AFTER_A_SOUND = rf"(?>(?:{_MARKS}\s*|\s+)(?:{_ALONE})?){_NOT_ASKED}"
_AFTER_A_WORD = rf"(?>{_MARKS}\s*|\s+{_ALONE}){_NOT_ASKED}"
_THAI_PARTICLE = re.compile(r"(?<!\s)(?<!นะ)(?<!ว่า)\s*(?:ครับ|ค่ะ)(?=[\s.…!?]*\Z)")
"""A polite particle that ends a cue. คะ is not one of them, because without a dictionary it cannot
be told from the end of a word such as โยคะ (yoga) or of a name such as ฮารุคะ (Haruka). After ว่า
(says that) a particle is what somebody said. After นะ it stays too: นะ alone is familiar, and นะครับ
cannot be told from a word that ends in นะ, such as ชนะ (win) or สถานะ (status)."""
_FIRST_WORD = re.compile(r"[\"'«“‘¿¡(\[]*([^\W\d_]+)")
_NOTHING_SAID = re.compile(r"[\s,，、.。…—–\-?!？！\"'»”’)]*")

Problem = Callable[[str], str | None]


def english_tail(text: str) -> str | None:
    """A run of four or more English words, three of them plain lowercase words, is a sentence the
    model left in English, not a product name (Visual Studio Code, Model Context Protocol)."""
    for run in _ENGLISH_RUN.finditer(text):
        if len(_LOWERCASE_WORD.findall(run.group())) >= _MIN_ENGLISH_WORDS:
            return f"has English text {run.group()[:30]!r} left in it; translate all of it"
    return None


def _latin_problem(code: str) -> Problem:
    name = LANGUAGES[code].name

    def problem(text: str) -> str | None:
        if other := other_language(text, code):
            return f"is written in {other}; translate it into {name}"
        return None

    return problem


def _vietnamese_problem(text: str) -> str | None:
    if found := _latin_problem("vi")(text):
        return found
    if len(_LOWERCASE_WORD.findall(text)) >= _MIN_PLAIN_WORDS and not _VIETNAMESE_MARKS.search(
        text
    ):
        return "has no Vietnamese diacritics; write Vietnamese with every diacritic"
    return None


def _russian_problem(text: str) -> str | None:
    if _LATIN_IN_CYRILLIC.search(text):
        return "has Latin letters inside a Russian word; write the whole word in Cyrillic"
    return english_tail(text)


def _korean_problem(text: str) -> str | None:
    if _LATIN_IN_HANGUL.search(text):
        return "has Latin letters inside a Hangul word; write the whole word in Hangul"
    return english_tail(text)


@cache
def _opening(hesitations: tuple[str, ...]) -> re.Pattern[str]:
    """One or more of the sounds at the start of a text, with the marks and spaces after them."""
    sounds = "|".join(
        re.escape(sound.removesuffix(","))
        + (_AFTER_A_WORD if sound.endswith(",") else _AFTER_A_SOUND)
        for sound in hesitations
    )
    return re.compile(rf"\s*(?:{sounds})+", re.IGNORECASE)


def _opened(text: str) -> str:
    """`text` with a capital at its start, unless its first word has its own (iPhone)."""
    first = _FIRST_WORD.match(text)
    if first is None or not first.group(1).islower():
        return text
    at = first.start(1)
    return text[:at] + text[at].upper() + text[at + 1 :]


@dataclass(frozen=True, slots=True)
class WideTarget:
    """One target language. `style` is how the listeners are addressed and the register, with
    `{source}` for the name of the spoken language. `link` is the pair of linking phrases a
    translation must not add and `said` the two translations of the prompt's worked example.
    `script` names the target's own script, or is empty for Latin letters. `problem` is what is
    wrong with a text of this language whatever it was translated from. `called` is the name of
    the language in the rule about its wording, when it is not the language table's.
    `hesitations` are the sounds of the language for "uh", in lower case. One that is also a word
    of the language, or part of a phrase, is written with a comma and counts only before a mark.
    `particle` is a politeness the style rules out, found at the end of a cue."""

    code: str
    style: str
    link: str
    said: tuple[str, str]
    problem: Problem
    script: str = ""
    fonts: tuple[str, ...] = ()
    point_limit: str = "35 words"
    topic_limit: str = "12 words"
    called: str = ""
    hesitations: tuple[str, ...] = ()
    particle: re.Pattern[str] | None = None

    @property
    def name(self) -> str:
        return LANGUAGES[self.code].name

    @property
    def spoken_name(self) -> str:
        return self.called or self.name

    def style_for(self, source: str) -> str:
        return self.style.format(source=source)

    def without_hesitation(self, text: str) -> str:
        """`text` without the hesitation sounds it starts with, unless it holds nothing else."""
        sounds = _opening(self.hesitations).match(text)
        if sounds is None:
            return text
        said = text[sounds.end() :]
        if _NOTHING_SAID.fullmatch(said):
            return text
        return _opened(said) if sounds.group().lstrip()[0].isupper() else said

    def without_particle(self, text: str) -> str:
        """`text` without the polite particle it ends with, unless it holds nothing else."""
        said = self.particle.sub("", text) if self.particle else text
        return text if _NOTHING_SAID.fullmatch(said) else said

    def clean_from_source(self, hesitates: re.Pattern[str]) -> Callable[[str, str], str]:
        """The clean-up of a route whose source `hesitates` at the start of a cue. A sound goes only
        when the speaker made one there, so a word that looks like one stays. A polite particle goes
        whatever the source says."""

        def clean(text: str, said: str) -> str:
            text = self.without_hesitation(text) if hesitates.match(said) else text
            return self.without_particle(text)

        return clean

    @property
    def example(self) -> str:
        first, second = self.said
        return (
            f'{{"translations": [{{"id": 7, "text": "{first}"}}, {{"id": 9, "text": "{second}"}}]}}'
        )


WIDE_TARGETS: Mapping[str, WideTarget] = MappingProxyType(
    {
        row.code: row
        for row in (
            WideTarget(
                "ko",
                "Use the polite 합니다 endings only, never the 해요 endings, and keep that style "
                "in every cue.",
                "이 문제를 해결하기 위해 or 그래서",
                ("[[7]]지난달에 저는 조금 [[8]]엉뚱한 일을 했습니다.", "PR을 2,000개 올렸습니다."),
                _korean_problem,
                script="Hangul",
                point_limit="60 Korean characters",
                topic_limit="20 Korean characters",
                hesitations=("음,", "아,"),
            ),
            WideTarget(
                "es",
                "Address the listeners formally throughout, as usted or ustedes, never as tú or "
                "vosotros.",
                '"para resolver este problema" or "por eso"',
                ("[[7]]El mes pasado hice algo un poco [[8]]descabellado.", "Envié 2.000 PR."),
                _latin_problem("es"),
                hesitations=("eh",),
            ),
            WideTarget(
                "fr",
                "Address the listeners as vous throughout, never as tu. Put a space before ?, !, : "
                "and ;.",
                '"pour résoudre ce problème" or "donc"',
                (
                    "[[7]]Le mois dernier, j'ai fait un truc un peu [[8]]fou.",
                    "J'ai soumis 2 000 PR.",
                ),
                _latin_problem("fr"),
                hesitations=("euh", "heu", "eh,"),
            ),
            WideTarget(
                "de",
                "Address the listeners as Sie throughout, never as du or ihr.",
                '"um dieses Problem zu lösen" or "deshalb"',
                (
                    "[[7]]Letzten Monat habe ich etwas ziemlich [[8]]Verrücktes gemacht.",
                    "Ich habe 2.000 PRs eingereicht.",
                ),
                _latin_problem("de"),
                hesitations=("äh", "ähm"),
            ),
            WideTarget(
                "pt",
                "Address the listeners as você or vocês throughout, never as tu or vós.",
                '"para resolver esse problema" or "por isso"',
                ("[[7]]No mês passado, eu fiz uma coisa meio [[8]]absurda.", "Enviei 2.000 PRs."),
                _latin_problem("pt"),
                called="Brazilian Portuguese",
                hesitations=("hum,", "eh,"),
            ),
            WideTarget(
                "it",
                "Address the listeners as voi throughout, never as tu or Lei.",
                '"per risolvere questo problema" or "quindi"',
                (
                    "[[7]]Il mese scorso ho fatto una cosa un po' [[8]]assurda.",
                    "Ho inviato 2.000 PR.",
                ),
                _latin_problem("it"),
                hesitations=("ehm", "eh,"),
            ),
            WideTarget(
                "ru",
                "Address the listeners as вы throughout, never as ты.",
                '"чтобы решить эту проблему" or "поэтому"',
                ("[[7]]В прошлом месяце я сделал нечто [[8]]безумное.", "Я отправил 2000 PR."),
                _russian_problem,
                script="Cyrillic",
                fonts=("Arial",),
                hesitations=("эм", "эмм"),
            ),
            WideTarget(
                "vi",
                "Write every diacritic. Address the listeners as bạn or các bạn throughout. Write "
                "an English term with exactly its English letters or translate it; never add or "
                "change a letter of it.",
                '"để giải quyết vấn đề này" or "vì vậy"',
                ("[[7]]Tháng trước, tôi đã làm một việc hơi [[8]]khó tin.", "Tôi đã gửi 2.000 PR."),
                _vietnamese_problem,
                fonts=("Arial", "Segoe UI", "Tahoma"),
                hesitations=("ừm", "à,"),
            ),
            WideTarget(
                "th",
                "Keep one neutral register with no polite particles such as ครับ, ค่ะ or คะ. Never "
                "add an apology, a thank-you or a courtesy phrase that the {source} does not say. "
                "Separate phrases with spaces.",
                '"เพื่อแก้ปัญหานี้" or "ดังนั้น"',
                ("[[7]]เดือนที่แล้ว ฉันได้ทำสิ่งที่ค่อนข้าง[[8]]เหลือเชื่อ", "ฉันส่ง PR ไป 2,000 รายการ"),
                english_tail,
                script="Thai script",
                fonts=("Leelawadee UI", "Tahoma"),
                point_limit="90 Thai characters",
                topic_limit="30 Thai characters",
                hesitations=("เอ่อ", "อืม", "อ๋อ"),
                particle=_THAI_PARTICLE,
            ),
            WideTarget(
                "id",
                "Address the listeners as Anda throughout, never as kamu.",
                '"untuk mengatasi masalah ini" or "oleh karena itu"',
                (
                    "[[7]]Bulan lalu, saya melakukan sesuatu yang agak [[8]]gila.",
                    "Saya mengirim 2.000 PR.",
                ),
                _latin_problem("id"),
                hesitations=("eh",),
            ),
        )
    }
)
