"""Where Thai words end, from the dictionary of the ICU library the operating system ships.

Thai writes no space between words, so only a dictionary can tell. Windows has had ICU as
`icu.dll` since Windows 10 1903 and macOS has it as `libicucore`, so no package is added for it.
Where neither loads there is no answer, and the caller breaks where the letters allow.
"""

from __future__ import annotations

import ctypes
import functools
import itertools
import os
import sys

_WORD_BREAKS = 1
"""`UBRK_WORD` of ICU's `UBreakIteratorType`."""
_DONE = -1


@functools.cache
def _icu() -> ctypes.CDLL | None:
    if sys.platform == "win32":
        path = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "icu.dll")
    elif sys.platform == "darwin":
        path = "/usr/lib/libicucore.dylib"
    else:
        return None
    try:
        library = ctypes.CDLL(path)
        library.ubrk_open.restype = ctypes.c_void_p
        library.ubrk_open.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_int32,
            ctypes.POINTER(ctypes.c_int),
        ]
        for name in ("ubrk_first", "ubrk_next", "ubrk_close"):
            getattr(library, name).argtypes = [ctypes.c_void_p]
    except (OSError, AttributeError):
        return None
    return library


def word_ends(text: str) -> frozenset[int] | None:
    """The indexes of `text` at which a word, a run of spaces or a mark ends and the next begins,
    or None when this computer has no dictionary to ask."""
    library = _icu()
    if library is None:
        return None
    data = text.encode("utf-16-le")
    status = ctypes.c_int(0)
    # `data` must outlive the iterator, which reads it in place
    iterator = library.ubrk_open(_WORD_BREAKS, b"th", data, len(data) // 2, ctypes.byref(status))
    # a negative status is a warning, such as having used the root rules for the locale
    if not iterator or status.value > 0:
        return None
    try:
        offsets = {library.ubrk_first(iterator)}
        while (offset := library.ubrk_next(iterator)) != _DONE:
            offsets.add(offset)
    finally:
        library.ubrk_close(iterator)
    # ICU counts UTF-16 units, and a character outside the first plane takes two
    units = itertools.accumulate((2 if char > "\uffff" else 1 for char in text), initial=0)
    return frozenset(index for index, unit in enumerate(units) if unit in offsets)
