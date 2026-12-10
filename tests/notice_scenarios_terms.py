"""The sentences of term lists, with their notices.

`app/src/i18n/notices.terms.fixture.json` holds, for each scenario, the text and notices this
module produces now (`tests/test_notices_terms.py` keeps them equal) and `zh`, what a window in
Traditional Chinese shows.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from notice_scenarios_f1 import Entry, _raised  # pyright: ignore[reportPrivateUsage]

from backend.core import notices, term_lists
from backend.core.languages import get
from backend.core.notices import Notice, noticed


def _said(made: Callable[[], Notice], tmp: Path) -> Entry:
    def refuse() -> None:
        raise noticed(ValueError, made())

    return _raised(refuse, tmp)


def _bad_file() -> Notice:
    try:
        term_lists.import_text("word,zh-TW\nカービィ,卡比\n", "Kirby")
    except term_lists.TermListError as exc:
        return notices.TERMS_INVALID(reason=str(exc))
    raise AssertionError("the file was taken")


def collect(tmp: Path) -> dict[str, Entry]:
    zh = get("ja")
    return {
        "terms.noneOn": _said(notices.TERMS_NONE_ON, tmp),
        "terms.noneForLanguage": _said(lambda: notices.TERMS_NONE_FOR_LANGUAGE(lang=zh), tmp),
        "terms.invalid": _said(_bad_file, tmp),
        "terms.unreadable": _said(
            lambda: notices.TERMS_UNREADABLE(error="term-lists.json: not valid JSON"), tmp
        ),
        "terms.unknownList": _said(lambda: notices.TERMS_UNKNOWN_LIST(id="'0f3a'"), tmp),
        "terms.noReport": _said(lambda: notices.TERMS_NO_REPORT(lang=zh), tmp),
    }
