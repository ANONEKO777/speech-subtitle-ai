"""Cue breaking for a language written without spaces between words (Japanese, Chinese).

Whisper gives Japanese as subword tokens of one or two characters, and no word boundaries, so a
cue may only be cut where a person would cut it. Without a morphological analyser the places are
guessed from the script of the two characters on either side of the cut and from the endings that
end a clause. A cut inside a run of kanji, a run of katakana, or a hiragana run is allowed only at
a high cost, so it happens only when nothing better fits. Widths are display columns: a full-width
character is two, so a line of 20 full-width characters is 40 columns.

The endings and particles below are Japanese. A language with its own words for where a clause
starts or ends passes them as `BreakWords`, which are asked before the Japanese rules. With none,
every cost is the Japanese one.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from backend.core.model import Word

SENTENCE_END = "。！？!?…"
CLAUSE_END = "、，,"
CLOSERS = "」』）〕】）)\"'”’"
OPENERS = "「『（〔【(“‘"
_NO_LINE_START = frozenset(
    "、。，．！？!?:;・…ー」』）〕】)ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ々"
)
_PARTICLES = frozenset("はがをにでともへやてのか")
_ENDINGS = (
    "ます",
    "です",
    "ました",
    "でした",
    "ません",
    "ない",
    "ので",
    "から",
    "けど",
    "けれど",
    "ですが",
    "ますが",
    "ですので",
    "ますので",
    "でして",
    "まして",
    "ており",
    "ている",
    "ですね",
    "ますね",
    "ください",
    "ましょう",
    "ありまして",
    "おりまして",
    "ております",
)
_FORBIDDEN = 50.0
_NUMBER_MARKS = ".,"
_INSIDE_WORD = 9.0

HIRAGANA = "hiragana"
KATAKANA = "katakana"
KANJI = "kanji"
LATIN = "latin"
OTHER = "other"


def script(char: str) -> str:
    code = ord(char)
    if 0x3041 <= code <= 0x309F:
        return HIRAGANA
    if 0x30A1 <= code <= 0x30FF or 0xFF66 <= code <= 0xFF9F:
        return KATAKANA
    if 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF or 0xF900 <= code <= 0xFAFF:
        return KANJI
    if char.isascii() and char.isalnum():
        return LATIN
    return OTHER


def columns(text: str) -> int:
    """Display columns of `text`: two for a full-width character, one for a half-width one."""
    return sum(
        0
        if unicodedata.category(char) in ("Mn", "Me", "Cf")
        else 2
        if unicodedata.east_asian_width(char) in "WF"
        else 1
        for char in text
    )


def joint(before: str, after: str) -> int:
    """Columns of the space two neighbouring words are joined with: a space only between two
    Latin words, at least one of them more than a single letter. Single letters are how an
    aligner gives the characters of one word."""
    both_latin = (
        before[-1:].isascii()
        and before[-1:].isalnum()
        and after[:1].isascii()
        and after[:1].isalnum()
    )
    return 1 if both_latin and (len(before) > 1 or len(after) > 1) else 0


def join(texts: Sequence[str]) -> str:
    out = ""
    previous = ""
    for text in texts:
        out += (" " if previous and joint(previous, text) else "") + text
        previous = text
    return out


def last_char(text: str) -> str:
    return (text.rstrip(CLOSERS) or text)[-1]


def is_sentence_end(text: str) -> bool:
    return last_char(text) in SENTENCE_END


@dataclass(frozen=True, slots=True)
class BreakWords:
    """The words of a language written without spaces that say where a line may be cut. The cues
    of a talk are cut again when any of them changes, so they are part of the cue rules."""

    whole: tuple[str, ...]
    """Common words of two or more characters. A cut does not go through one."""
    opens: tuple[str, ...]
    """Words that start a clause. Cutting before one is good."""
    closes: str
    """Particles that end a clause. Cutting after one is good."""
    modifies: str
    """Particles after which a phrase goes on, a weaker place to cut than the end of a clause."""
    leans_back: str
    """Particles that belong to the word before them. A line seldom starts with one."""
    clause_marks: str
    """Punctuation that ends a clause besides the Japanese commas. A line never starts with one."""
    open_marks: str
    """Opening brackets. A line never ends with one."""
    close_marks: str
    """Closing brackets. A line never starts with one."""

    def cost(self, head: str, tail: str) -> float | None:
        """How bad a cut between `head` and `tail` is, or None when these words say nothing."""
        before, after = head[-1], tail[0]
        if after in self.clause_marks + self.close_marks or before in self.open_marks:
            return _FORBIDDEN
        if before in self.clause_marks:
            return 1.5
        if before in self.close_marks:
            return 3.0
        if any(
            head.endswith(word[:at]) and tail.startswith(word[at:])
            for word in self.whole
            for at in range(1, len(word))
        ):
            return _INSIDE_WORD + 3.0
        if tail.startswith(self.opens):
            return 2.5
        if after in self.leans_back:
            return _INSIDE_WORD + 3.0
        if before in self.closes:
            return 2.5
        if before in self.modifies:
            return 5.0
        if before.isdigit() and script(after) == KANJI:
            return _INSIDE_WORD
        return None


def _both(text: str) -> tuple[str, ...]:
    return tuple(text.split())


CHINESE = BreakWords(
    whole=_both(
        "我们 我們 你们 你們 他们 他們 她们 她們 它们 它們 这个 這個 那个 那個 一个 一個 这些 這些 "
        "那些 这样 這樣 那样 那樣 什么 什麼 怎么 怎麼 为什么 為什麼 因为 因為 所以 但是 可是 不过 "
        "不過 然后 然後 如果 虽然 雖然 而且 或者 还是 還是 就是 只是 于是 於是 因此 并且 並且 同时 "
        "同時 另外 其实 其實 比如 例如 当然 當然 可以 现在 現在 知道 时候 時候 没有 沒有 自己 大家 "
        "问题 問題 一些 一下 一样 一樣 东西 東西 事情 非常 比较 比較 觉得 覺得 开始 開始 已经 已經 "
        "应该 應該 能够 能夠 需要 进行 進行 通过 通過 使用 方式 方面 部分 了解 目的 的话 的話 的确 "
        "的確 为了 為了 之后 之後 之前 以后 以後 以前 这里 這裡 那里 那裡 哪里 哪裡 一起 一直 一定 "
        "可能 喜欢 喜歡 看到 得到 感觉 感覺 时间 時間 地方 工作 公司 技术 技術 内容 內容 设计 設計"
    ),
    opens=_both(
        "但是 可是 不过 不過 所以 因为 因為 因此 如果 虽然 雖然 然后 然後 而且 或者 还是 還是 就是 "
        "于是 於是 并且 並且 同时 同時 另外 其实 其實 比如 例如 当然 當然 那么 那麼 只要 只有 即使 "
        "尽管 儘管 为了 為了 以及 包括 接下来 接下來 首先 最后 最後"
    ),
    closes="吗嗎呢吧啊呀啦哦喔嘛哟喲",
    modifies="的了过過着著地得",
    leans_back="的了吗嗎呢吧啊呀啦哦喔嘛哟喲们們",
    clause_marks="；：",
    open_marks="《〈",
    close_marks="》〉",
)
"""Mandarin, in Simplified and Traditional characters, since a person may keep the recogniser's
script."""


def _boundary(
    before: str, after: str, head: str, tail: str = "", words: BreakWords | None = None
) -> float:
    """How bad it is to end a line with `before` and start the next with `after`. `head` is
    everything up to and including `before`, and `tail` what comes after the cut, which only
    `words` reads."""
    if after in _NO_LINE_START or before in OPENERS:
        return _FORBIDDEN
    if before in _NUMBER_MARKS and after.isdigit() and head[-2:-1].isdigit():
        return _FORBIDDEN
    if before in SENTENCE_END:
        return 0.0
    if before in CLAUSE_END:
        return 1.5
    if words is not None and (cost := words.cost(head, tail)) is not None:
        return cost
    if head.endswith(_ENDINGS):
        return 2.0
    first, second = script(before), script(after)
    if first == HIRAGANA and before in _PARTICLES and second != HIRAGANA:
        return 2.5
    if first == HIRAGANA and second != HIRAGANA:
        return 3.5
    if first == second == HIRAGANA:
        return 5.5 if before in _PARTICLES else 8.0
    if first == second == KATAKANA:
        return _INSIDE_WORD + 3.0
    if first == second and first in (KANJI, LATIN):
        return _INSIDE_WORD
    if first == KANJI and second == HIRAGANA:
        return 7.0
    return 3.0


_LOOKAHEAD = 6
"""Words after a cut that are enough to hold the longest word of `BreakWords`."""


def break_costs(words: Sequence[Word], hints: BreakWords | None = None) -> list[float]:
    """The cost of ending a line after each word, from the script and endings of the text alone,
    and from the words of `hints` for a language that has them (the last entry is the end of the
    run and costs nothing)."""
    costs: list[float] = []
    head = ""
    for index, word in enumerate(words):
        head += (" " if head and joint(words[index - 1].text, word.text) else "") + word.text
        if index + 1 == len(words):
            costs.append(0.0)
        else:
            tail = ""
            if hints is not None:
                tail = join([w.text for w in words[index + 1 : index + 1 + _LOOKAHEAD]])
            costs.append(
                _boundary(last_char(word.text), words[index + 1].text[0], head, tail, hints)
            )
    return costs


LINE_BALANCE = 8
"""Columns of difference between two lines that cost as much as one point of break cost."""


def wrap(words: Sequence[Word], limit: int, costs: Sequence[float] | None = None) -> str:
    """The text of `words` on one line when it fits `limit` columns, else on two lines cut where
    the break costs `costs` (default `break_costs`) are lowest and the lines are about the same
    length."""
    texts = [w.text for w in words]
    whole = join(texts)
    if columns(whole) <= limit:
        return whole
    costs = break_costs(words) if costs is None else costs
    best: tuple[float, int] | None = None
    for cut in range(1, len(texts)):
        left, right = join(texts[:cut]), join(texts[cut:])
        if columns(left) > limit or columns(right) > limit:
            continue
        score = costs[cut - 1] + abs(columns(left) - columns(right)) / LINE_BALANCE
        if best is None or score < best[0]:
            best = (score, cut)
    if best is None:
        return whole
    return join(texts[: best[1]]) + "\n" + join(texts[best[1] :])
