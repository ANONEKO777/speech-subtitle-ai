"""What a translated line of a summary must keep from the line it was translated from.

A summary must not say something false, so a translation of one line is refused when a rule can see
that it changed what the line says: a number, a weekday, a month, a currency or a negation. The
rules read Chinese, Japanese and English, so only those languages are translated into.

No rule here can see a wrong word (one false friend, 退社, is listed by hand), a wrong name or
title, a swapped cause and effect, a negation that moved to another clause or a unit that changed
beside a number that did not.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

TRANSLATABLE = frozenset({"zh-TW", "zh-CN", "ja", "en"})
"""The languages these rules can read."""

_HAN = re.compile("[㐀-䶿一-鿿]")
_KANA = re.compile("[ぁ-ゖァ-ヺㇰ-ㇿｦ-ﾟ]")
_HANGUL = re.compile("[ᄀ-ᇿ㄰-㆏가-힯]")
_JAPANESE_WORDS = re.compile("曜|々|大丈夫|受付|手続|切手|退社|出社|御社|弊社|貴社")
"""Japanese words written with characters Chinese also has."""
_MIN_HAN_OF_A_KANJI_RICH_LINE = 4
_HAN_FOR_ONE_KEPT = 4
"""A Japanese line with fewer than one kanji for every this many of the note's is the note spelled
out in kana."""

_DIGITS_IN_CHARACTERS = {
    **{char: value for value, char in enumerate("〇一二三四五六七八九")},
    "零": 0,
    "兩": 2,
    "两": 2,
}
_SMALL_UNITS = {"十": 10, "百": 100, "千": 1000}
_BIG_UNITS = {"万": 10**4, "萬": 10**4, "億": 10**8, "亿": 10**8, "兆": 10**12}
_NUMERALS = "".join((*_DIGITS_IN_CHARACTERS, *_SMALL_UNITS, *_BIG_UNITS))
_NUMBER_TOKEN = re.compile(rf"\d+(?:\.\d+)?|[{_NUMERALS}]")

_NOT_A_NUMBER = re.compile(
    "百分之|百分比|万が一|万一|萬一|千萬別|千万别|一人ひとり|一人一人|一つ一つ|一個一個|一人暮らし"
    "|一成不變|一成不变|八百屋|兩者|两者|唯一|統一|统一|单一|單一|同一|之一"
    f"|(?<![0-9{_NUMERALS}])十分(?![鐘钟間间])"
    "|一(?:些|起|直|定|般|樣|样|切|律|旦|邊|边|面|方|致|向|再|同|時|时|步|部|番|緒|层|層|応|体|気|瞬"
    "|目|併|并|经|經|來|来|半)"
)
"""Words written with a numeral that count nothing."""
_PER_ONE = re.compile(
    "(?<=[每毎])[1一](?![0-9十百千万萬])"
    "|[1一](?=(?:人|名|台|日|週|周|回|件|店|社|校|個|个|戸|つ|匹|本|枚|年|月)?(?:あたり|当たり|当り|につき))"
)
"""The one of "per person", which another language says with a word for "each"."""
_COUNTED_AFTER_A_WEEK = (
    "次回天個个小節节堂年位名人場场種种項项件台部本條条張张篇首"
    "道杯碗度遍趟號号家間间筆笔批組组份段点點鐘钟分"
)
"""A character after "週三" that makes it a count (three times a week), not Wednesday."""
_WEEKDAYS = {
    **{char: day for day, char in enumerate("月火水木金土日", 1)},
    **{char: day for day, char in enumerate("一二三四五六日", 1)},
    "天": 7,
    **{
        name: day
        for day, name in enumerate(
            ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"), 1
        )
    },
}
_WEEKDAY = re.compile(
    "(?P<ja>[月火水木金土日])曜日?"
    f"|(?:週|周|星期|禮拜|礼拜)(?P<zh>[一二三四五六日天])(?![{_COUNTED_AFTER_A_WEEK}])"
    r"|\b(?P<en>(?:mon|tues|wednes|thurs|fri|satur|sun)day)s?\b",
    re.IGNORECASE,
)

_MONTH_NAMES: tuple[str, ...] = (
    *("january", "february", "march", "april", "may", "june", "july", "august"),
    *("september", "october", "november", "december"),
)
_ENGLISH_MONTH = re.compile(
    r"\b(?:(?i:january|february|march|april|june|july|august|september|october|november"
    r"|december)|May(?= \d))\b"
)
_CJK_MONTH = re.compile(rf"(\d+|[{_NUMERALS}]{{1,3}})月(?!曜)")

_ONES = "two three four five six seven eight nine".split()
_ENGLISH_NUMBERS = {
    **{word: value for value, word in enumerate(_ONES, 2)},
    **{
        word: value
        for value, word in enumerate(
            (
                "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
            ).split(),
            10,
        )
    },
    **{
        word: value * 10
        for value, word in enumerate(
            "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2
        )
    },
    "twice": 2,
}
_SCALES = {"hundred": 10**2, "thousand": 10**3, "million": 10**6, "billion": 10**9}
_NUMBER = re.compile(
    rf"(?:(?P<run>(?:\d+(?:\.\d+)?|[{_NUMERALS}])+)"
    rf"|\b(?P<word>{'|'.join(_ENGLISH_NUMBERS)})(?:-(?P<one>one|{'|'.join(_ONES)}))?\b)"
    rf"(?P<scales>(?:[ -](?:{'|'.join(_SCALES)})\b)*)",
    re.IGNORECASE,
)
_TENTHS = re.compile("割|成(?![功果長长員员分立人年熟本為为])")

_NOT_A_NEGATION = re.compile(
    "非常|不過|不过|不僅|不仅|不但|不只|不少|不斷|不断|不錯|不错|不論|不论|不管|不同|無料|無線|无线"
)
_NEGATION = re.compile(
    r"(?<![少危])な(?:い|く|かった|し)|ません|(?<![必まわみはら])ず(?![つっ])"
    r"|[不無无未非否勿沒没禁]|\b(?:not|no|never|none|nobody|nothing|neither|nor|without|cannot)\b"
    r"|n['’]t\b",
    re.IGNORECASE,
)
_PERIODS = {
    "week": re.compile(
        r"週|周(?![圍围邊边到遭知密])|星期|禮拜|礼拜|\bweek(?:s|ly|end|ends)?\b", re.IGNORECASE
    ),
    "month": re.compile(r"月(?!曜)|\bmonth(?:s|ly)?\b", re.IGNORECASE),
}
_EVERY_WEEK = re.compile(
    r"[每毎](?:個|个)?(?:週|周|星期|禮拜|礼拜|[月火水木金土日]曜)|\b(?:every|each) \w+day\b",
    re.IGNORECASE,
)
"""A week said with a weekday ("every Monday"), so another language may say "every week"."""
_QUIT = re.compile(r"離職|辭職|离职|辞职|\b(?:quit|resign)", re.IGNORECASE)
_SAYS_QUIT = re.compile("退職|離職|辞")
"""退社 is going home for the day. The model has read it as leaving the company."""
_CURRENCIES = {
    "dollar": re.compile(r"美元|美金|ドル|\$|\bdollars?\b", re.IGNORECASE),
    "yen": re.compile(r"円|日圓|日元|日幣|日币|¥|\byen\b", re.IGNORECASE),
    "yuan": re.compile(r"人民幣|人民币|\byuan\b|\bRMB\b", re.IGNORECASE),
    "taiwan dollar": re.compile(r"台幣|臺幣|台币|\bNT\$"),
}


def _plain(text: str) -> str:
    return re.sub(r"(?<=\d),(?=\d{3})", "", unicodedata.normalize("NFKC", text))


def _value(run: str) -> float:
    total, section = 0.0, 0.0
    current: float | None = None
    for token in _NUMBER_TOKEN.findall(run):
        if token[0].isdecimal():
            current = float(token)
        elif token in _DIGITS_IN_CHARACTERS:
            digit = _DIGITS_IN_CHARACTERS[token]
            current = digit if current is None else current * 10 + digit
        elif token in _SMALL_UNITS:
            section += (1 if current is None else current) * _SMALL_UNITS[token]
            current = None
        else:
            section += current or 0
            total += (section or 1) * _BIG_UNITS[token]
            section, current = 0, None
    return total + section + (current or 0)


def numbers(text: str) -> list[float]:
    """The numbers `text` states, in order, however each is written. A share in tenths (三割, 3成)
    is given as its percentage. A weekday, a "per one" and a word that counts nothing give none."""
    text = _PER_ONE.sub("·", _NOT_A_NUMBER.sub("·", _WEEKDAY.sub("·", _plain(text))))
    text = _ENGLISH_MONTH.sub(lambda m: f" {_MONTH_NAMES.index(m.group().lower()) + 1} ", text)
    found: list[float] = []
    for match in _NUMBER.finditer(text):
        if run := match["run"]:
            before, after = text[: match.start()][-1:], text[match.end() :][:1]
            if (before and before in "数數幾几何") or (after and after in "数數幾几"):
                continue
            value = _value(run)
        else:
            value = float(_ENGLISH_NUMBERS[match["word"].lower()])
            if one := match["one"]:
                value += 1 if one.lower() == "one" else _ENGLISH_NUMBERS[one.lower()]
        for scale in re.findall("[a-z]+", match["scales"].lower()):
            value *= _SCALES[scale]
        if _TENTHS.match(text, match.end()):
            value *= 10
        found.append(value)
    return found


def _weekdays(text: str) -> set[int]:
    return {
        _WEEKDAYS[(match["ja"] or match["zh"] or match["en"]).lower()]
        for match in _WEEKDAY.finditer(_plain(text))
    }


def _months(text: str) -> set[int]:
    plain = _plain(text)
    return {int(_value(m)) for m in _CJK_MONTH.findall(plain)} | {
        _MONTH_NAMES.index(m.lower()) + 1 for m in _ENGLISH_MONTH.findall(plain)
    }


def _named(patterns: dict[str, re.Pattern[str]], text: str) -> set[str]:
    return {name for name, pattern in patterns.items() if pattern.search(text)}


def _periods(text: str) -> set[str]:
    found = _named(_PERIODS, _WEEKDAY.sub("·", text))
    return found | {"week"} if _EVERY_WEEK.search(text) else found


def _negated(text: str) -> bool:
    return _NEGATION.search(_NOT_A_NEGATION.sub("·", text)) is not None


def _bare(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text) if c.isalnum()).lower()


def _untranslated(
    original: str,
    new: str,
    lang: str,
    title: bool,
    against_source: Callable[[str, str], str | None] | None,
) -> str | None:
    if _bare(new) == _bare(original):
        return "is the note as it was; translate it"
    if lang == "ja":
        rich = len(_HAN.findall(original)) >= _MIN_HAN_OF_A_KANJI_RICH_LINE
        if rich and len(_HAN.findall(new)) * _HAN_FOR_ONE_KEPT < len(_HAN.findall(original)):
            return "has too few kanji to be a Japanese translation of this note"
        if not title and not _KANA.search(new):
            return "has no kana, so it is not a Japanese sentence"
        if against_source and (problem := against_source(new, original)):
            return problem
    elif lang != "en":
        if not _HAN.search(new) or _KANA.search(new) or _HANGUL.search(new):
            return "is not written in Chinese"
        if word := _JAPANESE_WORDS.search(new):
            return f"still holds the Japanese word {word.group()}"
    return None


def translation_problem(
    original: str,
    new: str,
    lang: str,
    *,
    title: bool = False,
    against_source: Callable[[str, str], str | None] | None = None,
) -> str | None:
    """What is wrong with `new` as the translation of `original` into `lang`, one of
    `TRANSLATABLE`, or None."""
    if problem := _untranslated(original, new, lang, title, against_source):
        return problem
    if numbers(original) != numbers(new):
        return "must keep every number of the note, in the same order, and add none"
    if not _weekdays(new) <= _weekdays(original):
        return "names a day of the week the note does not name"
    if not _months(new) <= _months(original):
        return "names a month the note does not name"
    if not _periods(new) <= _periods(original):
        return "speaks of a week or a month where the note does not"
    if not _named(_CURRENCIES, new) <= _named(_CURRENCIES, original):
        return "names a currency the note does not name"
    if "退社" in original and not _SAYS_QUIT.search(original) and _QUIT.search(new):
        return "says someone quit the job; 退社 here is leaving work for the day"
    if _negated(original) != _negated(new):
        return "must say not, no or never exactly when the note does"
    return None
