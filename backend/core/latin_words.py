"""Which language a line in Latin letters is written in, from its small words.

A model asked for Spanish sometimes writes English, Portuguese or Indonesian, and a check of the
script cannot tell them apart. Each language here has some of its most common function words,
none of which another language of the table uses.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType

_WORD = re.compile(r"[^\W\d_]+")
_MIN_FOREIGN = 2
"""A line is in another language when it has this many of that language's words and none of its
own: a name or a quoted term brings in one."""

_WORDS: Mapping[str, tuple[str, frozenset[str]]] = MappingProxyType(
    {
        code: (name, frozenset(words.split()))
        for code, name, words in (
            (
                "en",
                "English",
                "the and is are this that with of you we they have it be not can your there",
            ),
            (
                "es",
                "Spanish",
                "el los las pero muy esto también más hay tiene ustedes usted cuando ahora "
                "entonces puede pueden vamos hacer así",
            ),
            (
                "fr",
                "French",
                "les est une vous nous avec dans pas cette sont aussi très pour je ça donc "
                "peut faire sur",
            ),
            (
                "de",
                "German",
                "und ist nicht wir mit für auch eine ein ich der werden sich wird zu von den",
            ),
            (
                "pt",
                "Portuguese",
                "não você vocês uma isso também muito mas então são tem ao pode fazer essa "
                "esse agora",
            ),
            (
                "it",
                "Italian",
                "gli sono che anche questo della nel perché molto abbiamo delle voi è più "
                "fare possiamo adesso dei alla",
            ),
            (
                "id",
                "Indonesian",
                "yang dan ini itu dengan untuk kami adalah tidak juga akan bisa ada kita ke "
                "pada sudah dari",
            ),
            (
                "vi",
                "Vietnamese",
                "và của các không một những được chúng này trong cho tôi bạn khi để đã",
            ),
        )
    }
)


def _shared() -> frozenset[str]:
    seen: set[str] = set()
    twice: set[str] = set()
    for _, words in _WORDS.values():
        twice |= seen & words
        seen |= words
    return frozenset(twice)


_SHARED = _shared()
assert not _SHARED, f"a word marks two languages: {sorted(_SHARED)}"


def other_language(text: str, own: str) -> str | None:
    """The name of the language `text` is written in when that is clearly not `own` (a language
    code of this table), or None."""
    found = _WORD.findall(text.lower())
    counts = {code: sum(w in words for w in found) for code, (_, words) in _WORDS.items()}
    if counts[own]:
        return None
    code = max(counts, key=lambda c: counts[c])
    return _WORDS[code][0] if counts[code] >= _MIN_FOREIGN else None
