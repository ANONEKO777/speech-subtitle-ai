"""A throwaway Ed25519 signer (RFC 8032 section 6) that writes Tauri .sig and pubkey strings.

Its point arithmetic is its own, so a test signature does not lean on the code it checks.
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass

P = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, P - 2, P) % P
_GX = 15112221349535400772501151409588531511454012693041857206046113283949847762202
_GY = 46316835694926478169428394003475163141307993866256225615783033603165251855960
_Point = tuple[int, int, int, int]


def _add(a: _Point, b: _Point) -> _Point:
    x1, y1, z1, t1 = a
    x2, y2, z2, t2 = b
    e = (y1 - x1) * (y2 - x2) % P
    f = (y1 + x1) * (y2 + x2) % P
    g = 2 * t1 * t2 * _D % P
    h = 2 * z1 * z2 % P
    e, f, g, h = f - e, h - g, h + g, f + e
    return (e * f % P, g * h % P, f * g % P, e * h % P)


def _times(n: int, point: _Point) -> _Point:
    out: _Point = (0, 1, 1, 0)
    while n:
        if n & 1:
            out = _add(out, point)
        point = _add(point, point)
        n >>= 1
    return out


def _encode(point: _Point) -> bytes:
    x, y, z, _ = point
    inverse = pow(z, P - 2, P)
    x, y = x * inverse % P, y * inverse % P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


_BASE: _Point = (_GX, _GY, 1, _GX * _GY % P)


def _hash(*parts: bytes) -> int:
    return int.from_bytes(hashlib.sha512(b"".join(parts)).digest(), "little")


class Signer:
    def __init__(self, seed: bytes) -> None:
        digest = hashlib.sha512(seed).digest()
        self._scalar = (int.from_bytes(digest[:32], "little") & ((1 << 254) - 8)) | (1 << 254)
        self._prefix = digest[32:]
        self.public = _encode(_times(self._scalar, _BASE))

    def sign(self, message: bytes) -> bytes:
        r = _hash(self._prefix, message) % L
        big_r = _encode(_times(r, _BASE))
        s = (r + _hash(big_r, self.public, message) * self._scalar) % L
        return big_r + s.to_bytes(32, "little")


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


KEY_ID = bytes.fromhex("1122334455667788")


def pubkey(public: bytes, key_id: bytes = KEY_ID) -> str:
    """The updater pubkey string tauri.conf.json holds for this key."""
    inner = f"untrusted comment: minisign public key: X\n{b64(b'Ed' + key_id + public)}\n"
    return b64(inner.encode("utf-8"))


@dataclass(frozen=True)
class Sig:
    """The four lines of a minisign signature, each line before it is base64 or joined."""

    untrusted: str
    sig: bytes
    trusted: str
    global_sig: bytes
    sig_line: str | None = None
    global_line: str | None = None

    def text(self, sep: str = "\n", tail: str = "\n") -> str:
        """The .sig string: the lines joined, then base64 as Tauri writes it."""
        lines = [
            self.untrusted,
            self.sig_line or b64(self.sig),
            self.trusted,
            self.global_line or b64(self.global_sig),
        ]
        return b64((sep.join(lines) + tail).encode("utf-8"))


def sign(signer: Signer, data: bytes, comment: str, key_id: bytes = KEY_ID) -> Sig:
    """A prehashed (ED) signature of `data`, as `tauri signer sign` makes one."""
    sig = signer.sign(hashlib.blake2b(data).digest())
    return Sig(
        untrusted="untrusted comment: signature from tauri secret key",
        sig=b"ED" + key_id + sig,
        trusted=f"trusted comment: {comment}",
        global_sig=signer.sign(sig + comment.encode("utf-8")),
    )
