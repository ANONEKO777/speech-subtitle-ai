"""scripts/check_release_files.py on folders shaped like installer/build/release."""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from minisign_support import L, P, Signer, b64, pubkey, sign

from scripts import check_release_files
from scripts.check_release_files import TAURI_CONF, _point, main, problems  # pyright: ignore[reportPrivateUsage]

INSTALLER = "Yimu_1.2.3_x64-setup.exe"
URL = f"https://github.com/o/r/releases/download/v1.2.3/{INSTALLER}"
PUB_DATE = "2026-11-28T00:00:00Z"

# A throwaway key made with `tauri signer generate` (id A9FC6B1B00809096), and its `tauri signer
# sign --app-version 1.2.3` signature of CONTENT. The private half was deleted.
CONTENT = b"hello\n"
THROWAWAY_KEY = (
    "dW50cnVzdGVkIGNvbW1lbnQ6IG1pbmlzaWduIHB1YmxpYyBrZXk6IEE5RkM2QjFCMDA4MDkwOTYKUldTV2tJQUFHMnY"
    "4cVMzcXBoTERCZURwb1Y4MzQvSGZBWHF6ZG1KenhRY0ZUYVFRYkJpZG1OTjcK"
)
SIGNATURE = (
    "dW50cnVzdGVkIGNvbW1lbnQ6IHNpZ25hdHVyZSBmcm9tIHRhdXJpIHNlY3JldCBrZXkKUlVTV2tJQUFHMnY4cVplNmR"
    "jOHNFV2xSY0hpTWJNVS9HNThhc0p5RDBRTzROYzJzNkpqZitlWGlKVHJqakFJZHZranVKTGl6bVVBVTNhNk1Td3FlQX"
    "kvTHgxdURDMnFiNFFRPQp0cnVzdGVkIGNvbW1lbnQ6IHRpbWVzdGFtcDoxNzk2NDY0MTUyCWZpbGU6c21hbGwuYmluC"
    "XZlcnNpb246MS4yLjMKbENoSDlCM3ZVZ2dtdnUwYTk2SUdUQThhcU9zZ29INlFadWtpYlJTdzBYalBBM2gyUm5MZnJK"
    "RGJQdTViYXcxaDZnbHdzQUJ6MmV2K1dDVC9Wd1VzQVE9PQo="
)


def _write_sums(folder: Path) -> None:
    lines = [
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}"
        for p in sorted(folder.iterdir())
        if p.name != "SHA256SUMS.txt"
    ]
    (folder / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _sign(folder: Path, signature: str) -> None:
    (folder / f"{INSTALLER}.sig").write_text(signature, encoding="utf-8")
    latest = {
        "version": "1.2.3",
        "notes": "",
        "pub_date": PUB_DATE,
        "platforms": {"windows-x86_64": {"signature": signature, "url": URL}},
    }
    (folder / "latest.json").write_text(json.dumps(latest), encoding="utf-8")
    _write_sums(folder)


def _damaged(line: int, flip: int) -> str:
    """SIGNATURE with one bit changed in the decoded byte `flip` of its line `line`."""
    lines = base64.b64decode(SIGNATURE).decode().splitlines()
    raw = bytearray(base64.b64decode(lines[line]))
    raw[flip] ^= 1
    lines[line] = base64.b64encode(raw).decode()
    return base64.b64encode(("\n".join(lines) + "\n").encode()).decode()


@pytest.fixture
def signed(tmp_path: Path) -> Path:
    (tmp_path / INSTALLER).write_bytes(CONTENT)
    _sign(tmp_path, SIGNATURE)
    return tmp_path


def test_a_folder_signed_with_the_trusted_key_passes(signed: Path) -> None:
    assert problems(signed, "1.2.3", trusted_key=THROWAWAY_KEY) == []


def test_a_signature_from_another_key_names_both_keys(signed: Path) -> None:
    app_key = json.loads(TAURI_CONF.read_text(encoding="utf-8"))["plugins"]["updater"]["pubkey"]
    assert problems(signed, "1.2.3", trusted_key=app_key) == [
        f"{INSTALLER}.sig was made with key A9FC6B1B00809096, but tauri.conf.json trusts key"
        " 501D2BFE8D7BD4B3: every installed copy would refuse this update"
    ]


def test_the_command_checks_against_the_key_in_tauri_conf(
    signed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(signed), "1.2.3"]) == 1
    assert "tauri.conf.json trusts key 501D2BFE8D7BD4B3" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("line", "flip"),
    [(1, 20), (1, 73), (3, 0)],
    ids=["signature", "signature-last-byte", "global-signature"],
)
def test_a_damaged_signature_fails(signed: Path, line: int, flip: int) -> None:
    _sign(signed, _damaged(line, flip))
    assert problems(signed, "1.2.3", trusted_key=THROWAWAY_KEY) == [
        f"{INSTALLER}.sig does not verify against key A9FC6B1B00809096:"
        " the signature or file is damaged"
    ]


def test_an_installer_changed_after_signing_fails(signed: Path) -> None:
    (signed / INSTALLER).write_bytes(b"hellp\n")
    _write_sums(signed)
    assert problems(signed, "1.2.3", trusted_key=THROWAWAY_KEY) == [
        f"{INSTALLER}.sig does not verify against key A9FC6B1B00809096:"
        " the signature or file is damaged"
    ]


def test_a_sig_that_is_not_minisign_fails(signed: Path) -> None:
    _sign(signed, "c2lnbmF0dXJl")
    assert problems(signed, "1.2.3", trusted_key=THROWAWAY_KEY) == [
        f"{INSTALLER}.sig is not a minisign signature"
    ]


def test_an_unsigned_folder_passes_without_sig_and_latest_json(signed: Path) -> None:
    (signed / f"{INSTALLER}.sig").unlink()
    (signed / "latest.json").unlink()
    _write_sums(signed)
    assert problems(signed, "1.2.3", trusted_key=None) == []
    assert problems(signed, "1.2.3", trusted_key=THROWAWAY_KEY) != []


def test_the_command_can_check_against_a_key_in_a_file(
    signed: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    key = tmp_path_factory.mktemp("key") / "throwaway.pub"
    key.write_text(THROWAWAY_KEY + "\n", encoding="utf-8")
    assert main([str(signed), "1.2.3", "--pubkey", str(key)]) == 0
    with pytest.raises(SystemExit):
        main([str(signed), "1.2.3", "--pubkey", str(key), "--unsigned"])


def test_a_changed_file_fails_its_checksum(signed: Path) -> None:
    (signed / "latest.json").write_text("{}", encoding="utf-8")
    assert "latest.json: its SHA-256 is not the one in SHA256SUMS.txt" in problems(
        signed, "1.2.3", trusted_key=THROWAWAY_KEY
    )


def test_latest_json_must_match_the_version_and_signature(signed: Path) -> None:
    latest = signed / "latest.json"
    data = json.loads(latest.read_text("utf-8"))
    data["platforms"]["windows-x86_64"]["signature"] = _damaged(1, 20)
    latest.write_text(json.dumps(data), encoding="utf-8")
    _write_sums(signed)
    assert problems(signed, "1.2.3", trusted_key=THROWAWAY_KEY) == [
        f"latest.json holds a signature other than {INSTALLER}.sig"
    ]
    latest.write_text(latest.read_text("utf-8").replace('"1.2.3"', '"1.2.4"'), encoding="utf-8")
    _write_sums(signed)
    assert "latest.json names version '1.2.4', not 1.2.3" in problems(
        signed, "1.2.3", trusted_key=THROWAWAY_KEY
    )


def test_an_installer_name_with_spaces_is_refused(signed: Path) -> None:
    (signed / f"{INSTALLER}.sig").unlink()
    (signed / "latest.json").unlink()
    (signed / INSTALLER).rename(signed / "Yimu Setup_1.2.3_x64-setup.exe")
    _write_sums(signed)
    assert any("spaces" in p for p in problems(signed, "1.2.3", trusted_key=None))


def test_a_file_github_would_refuse_for_its_size_is_refused(
    signed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert check_release_files.ASSET_LIMIT == 2 * 1024**3
    monkeypatch.setattr(check_release_files, "ASSET_LIMIT", len(CONTENT))
    refused = "GitHub refuses a release file of 2 GiB or more"
    assert problems(signed, "1.2.3", trusted_key=THROWAWAY_KEY) == [
        f"{p.name} is {p.stat().st_size} bytes: {refused}"
        for p in sorted(signed.iterdir(), key=lambda p: p.name)
    ]
    monkeypatch.setattr(check_release_files, "ASSET_LIMIT", len(CONTENT) + 1)
    assert f"{INSTALLER} is {len(CONTENT)} bytes: {refused}" not in problems(
        signed, "1.2.3", trusted_key=THROWAWAY_KEY
    )


def test_latest_json_with_a_byte_order_mark_is_a_problem_line(signed: Path) -> None:
    latest = signed / "latest.json"
    latest.write_bytes(b"\xef\xbb\xbf" + latest.read_bytes())
    _write_sums(signed)
    found = problems(signed, "1.2.3", trusted_key=THROWAWAY_KEY)
    assert len(found) == 1
    assert found[0].startswith("latest.json is not JSON the updater can read: Unexpected UTF-8 BOM")


# The cases below are signed with minisign_support's own signer, so each one can be made the
# way the updater (tauri-plugin-updater 2.14.1 over minisign-verify 0.3.0) refuses it.
SIGNER = Signer(b"\x01" * 32)
OUR_KEY = pubkey(SIGNER.public)
GOOD = "timestamp:1\tfile:x\tversion:1.2.3"
NOT_MINISIGN = [f"{INSTALLER}.sig is not a minisign signature"]
DAMAGED = [
    f"{INSTALLER}.sig does not verify against key 8877665544332211:"
    " the signature or file is damaged"
]


def _ours(folder: Path, text: str, key: str = OUR_KEY) -> list[str]:
    _sign(folder, text)
    return problems(folder, "1.2.3", trusted_key=key)


def _spare_bits(line: str) -> str:
    """The same bytes in base64 with a spare bit set, which only a lax decoder ignores."""
    body = line.rstrip("=")
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    return body[:-1] + alphabet[alphabet.index(body[-1]) | 1] + line[len(body) :]


@pytest.mark.parametrize(
    "comment",
    [GOOD, "timestamp:1\tfile:x\tversion:v1.2.3"],
    ids=["version", "v-prefixed-version"],
)
def test_a_signature_the_updater_accepts_passes(signed: Path, comment: str) -> None:
    assert _ours(signed, sign(SIGNER, CONTENT, comment).text()) == []


def test_a_signature_that_names_no_version_is_refused(signed: Path) -> None:
    text = sign(SIGNER, CONTENT, "timestamp:1\tfile:x").text()
    assert _ours(signed, text) == [
        f"{INSTALLER}.sig names no version, which the app requires of an update:"
        " every installed copy would refuse this update"
    ]


def test_the_app_requires_the_version_in_the_signature_of_an_update() -> None:
    updater = json.loads(TAURI_CONF.read_text(encoding="utf-8"))["plugins"]["updater"]
    assert updater["requireSignedVersion"] is True


@pytest.mark.parametrize("signed_for", ["1.2.4", "1.2.3+build", "1.2.3 "])
def test_a_signature_made_for_another_version_is_refused(signed: Path, signed_for: str) -> None:
    text = sign(SIGNER, CONTENT, f"timestamp:1\tfile:x\tversion:{signed_for}").text()
    assert _ours(signed, text) == [
        f"{INSTALLER}.sig was signed for version {signed_for}, but latest.json announces 1.2.3:"
        " every installed copy would refuse this update"
    ]


def _not_minisign() -> dict[str, str]:
    good = sign(SIGNER, CONTENT, GOOD)
    lines = [good.untrusted, b64(good.sig), good.trusted, b64(good.global_sig)]
    outer = good.text(tail="")
    return {
        "global-signature-65-bytes": replace(good, global_sig=good.global_sig + b"\0").text(),
        "signature-75-bytes": replace(good, sig=good.sig + b"\0").text(),
        "trusted-comment-without-prefix": replace(good, trusted=GOOD).text(),
        "signature-line-spare-bits": replace(good, sig_line=_spare_bits(b64(good.sig))).text(),
        "global-line-spare-bits": replace(
            good, global_line=_spare_bits(b64(good.global_sig))
        ).text(),
        "outer-base64-spare-bits": _spare_bits(outer) if outer.endswith("=") else outer + "x",
        "lone-cr-between-lines": good.text(sep="\r", tail="\r"),
        "form-feed-hides-a-line": b64(
            (f"untrusted comment: x\f{lines[1]}\n{lines[2]}\n{lines[3]}\n").encode()
        ),
    }


@pytest.mark.parametrize("name", list(_not_minisign()))
def test_a_signature_the_updater_cannot_decode_is_refused(signed: Path, name: str) -> None:
    assert _ours(signed, _not_minisign()[name]) == NOT_MINISIGN


@pytest.mark.parametrize("field", ["sig", "global_sig"])
def test_a_scalar_above_the_group_order_is_refused(signed: Path, field: str) -> None:
    good = sign(SIGNER, CONTENT, GOOD)
    raw: bytes = getattr(good, field)
    head, s = raw[:-32], int.from_bytes(raw[-32:], "little")
    stretched = replace(good, **{field: head + (s + L).to_bytes(32, "little")})
    assert _ours(signed, stretched.text()) == DAMAGED


@pytest.mark.parametrize(
    ("key", "found"),
    [
        (OUR_KEY + "\n", "is not a minisign public key"),
        (" " + OUR_KEY, "is not a minisign public key"),
        (pubkey((1).to_bytes(32, "little")), "is a key minisign-verify refuses"),
        (pubkey(bytes(32)), "is a key minisign-verify refuses"),
    ],
    ids=["trailing-newline", "leading-space", "identity-point", "all-zero"],
)
def test_a_pubkey_the_updater_refuses_is_named(signed: Path, key: str, found: str) -> None:
    text = sign(SIGNER, CONTENT, GOOD).text()
    assert _ours(signed, text, key) == [f"the updater pubkey in tauri.conf.json {found}"]


def test_a_y_with_no_curve_point_does_not_decode() -> None:
    """RFC 8032 section 5.1.3: decoding fails when no x satisfies the curve equation."""
    d = -121665 * pow(121666, P - 2, P) % P

    def x_squared(y: int) -> int:
        return (y * y - 1) * pow(d * y * y + 1, P - 2, P) % P

    off_curve = next(y for y in range(2, 100) if pow(x_squared(y), (P - 1) // 2, P) == P - 1)
    assert _point(off_curve, 0) is None  # pyright: ignore[reportPrivateUsage]
    assert _point(4 * pow(5, P - 2, P) % P, 0) is not None  # pyright: ignore[reportPrivateUsage]


def _problems_of_release(folder: Path, version: str, signed_for: str | None = None) -> list[str]:
    installer = f"Yimu_{version}_x64-setup.exe"
    (folder / installer).write_bytes(CONTENT)
    comment = f"timestamp:1\tfile:x\tversion:{signed_for or version}"
    text = sign(SIGNER, CONTENT, comment).text()
    (folder / f"{installer}.sig").write_text(text, encoding="utf-8")
    windows = {"signature": text, "url": f"https://x/{installer}"}
    platforms = {"windows-x86_64": windows}
    latest = {"version": version, "notes": "", "pub_date": PUB_DATE, "platforms": platforms}
    (folder / "latest.json").write_text(json.dumps(latest), encoding="utf-8")
    _write_sums(folder)
    return problems(folder, version, trusted_key=OUR_KEY)


def _unread(version: str) -> str:
    return f"latest.json names version {version!r}, which the updater does not read as a version"


def test_a_version_that_is_not_semver_must_match_letter_for_letter(tmp_path: Path) -> None:
    installer = "Yimu_1.2_x64-setup.exe"
    assert _problems_of_release(tmp_path, "1.2", signed_for="v1.2") == [
        f"{installer}.sig was signed for version v1.2, but latest.json announces 1.2:"
        " every installed copy would refuse this update",
        _unread("1.2"),
    ]


@pytest.mark.parametrize(
    "version",
    ["1.2", "01.2.3", "1.2.3-01", "1.2.3+", "1.2.3-", "2024-01-01", "v1.2.3"]
    + ["1.2.99999999999999999999"],
)
def test_an_announced_version_the_updater_cannot_read_is_refused(
    tmp_path: Path, version: str
) -> None:
    assert _problems_of_release(tmp_path, version) == [_unread(version)]


@pytest.mark.parametrize("version", ["1.2.3-rc.1", "1.2.3+build.7", "1.2.3-0.x", "10.0.0"])
def test_an_announced_semver_passes(tmp_path: Path, version: str) -> None:
    assert _problems_of_release(tmp_path, version) == []


def _latest_with(folder: Path, change: Callable[[dict[str, Any]], object]) -> list[str]:
    latest = folder / "latest.json"
    data = json.loads(latest.read_text("utf-8"))
    change(data)
    latest.write_text(json.dumps(data), encoding="utf-8")
    _write_sums(folder)
    return problems(folder, "1.2.3", trusted_key=THROWAWAY_KEY)


@pytest.mark.parametrize(
    "pub_date",
    [
        "yesterday",
        "",
        None,
        5,
        "2026-11-28",
        "2026-11-28 00:00:00Z",
        "2026-11-28T00:00:00",
        "2026-11-28T00:00:00.Z",
        "2026-02-30T00:00:00Z",
        "2026-11-28T24:00:00Z",
        "2026-11-28T00:00:60Z",
        "2026-11-28T00:00:00+24:00",
        "2026-11-28T00:00:00+0800",
        "0000-01-01T00:00:00Z",
        "2026-11-28T00:00:00Z ",
    ],
)
def test_a_pub_date_that_is_not_rfc_3339_is_refused(signed: Path, pub_date: object) -> None:
    assert _latest_with(signed, lambda d: d.update(pub_date=pub_date)) == [
        f"latest.json pub_date is {pub_date!r}, not an RFC 3339 time"
    ]


@pytest.mark.parametrize("pub_date", ["2026-11-28T23:59:59.1234567Z", "2028-02-29T08:00:00+08:00"])
def test_an_rfc_3339_pub_date_passes(signed: Path, pub_date: str) -> None:
    assert _latest_with(signed, lambda d: d.update(pub_date=pub_date)) == []


@pytest.mark.parametrize("notes", [5, None, ["x"], "half a pair \ud800"])
def test_notes_that_are_not_text_are_refused(signed: Path, notes: object) -> None:
    assert _latest_with(signed, lambda d: d.update(notes=notes)) == [
        f"latest.json notes are {notes!r}, not text"
    ]


TOP = ["notes", "platforms", "pub_date", "version"]
ENTRY = ["signature", "url"]


def _keys(where: str, held: list[str], wanted: list[str]) -> str:
    return f"latest.json{where} holds the keys {held}, not {wanted}"


@pytest.mark.parametrize(
    ("key", "value"), [("name", "9.9.9"), ("url", "not a url"), ("signature", 5), ("extra", 1)]
)
def test_a_top_level_key_the_build_does_not_write_is_refused(
    signed: Path, key: str, value: object
) -> None:
    assert _latest_with(signed, lambda d: d.update({key: value})) == [
        _keys("", sorted([*TOP, key]), TOP)
    ]


@pytest.mark.parametrize("target", ["windows-x86_64-nsis", "darwin-aarch64"])
def test_a_platform_the_build_does_not_write_is_refused(signed: Path, target: str) -> None:
    other = {"signature": sign(SIGNER, CONTENT, GOOD).text(), "url": URL}
    assert _latest_with(signed, lambda d: d["platforms"].update({target: other})) == [
        _keys(" platforms", sorted(["windows-x86_64", target]), ["windows-x86_64"])
    ]


def test_a_platform_entry_with_another_key_is_refused(signed: Path) -> None:
    assert _latest_with(signed, lambda d: d["platforms"]["windows-x86_64"].update(sha=1)) == [
        _keys(" platforms.windows-x86_64", ["sha", *ENTRY], ENTRY)
    ]


@pytest.mark.parametrize(
    "url",
    [
        f"x/{INSTALLER}",
        f"http://x/{INSTALLER}",
        f"https:///{INSTALLER}",
        f"https://[bad/{INSTALLER}",
        f"https://a b/{INSTALLER}",
        f"https://foo.1/{INSTALLER}",
        f"https://xn--a/{INSTALLER}",
        f"https://x:99999/{INSTALLER}",
        f"https://user@x/{INSTALLER}",
    ],
)
def test_an_address_the_updater_might_not_read_is_refused(signed: Path, url: str) -> None:
    assert _latest_with(signed, lambda d: d["platforms"]["windows-x86_64"].update(url=url)) == [
        f"latest.json url {url!r} is not a plain https address"
    ]


@pytest.mark.parametrize(
    "url", [URL, f"https://example.com:8443/a%20b/{INSTALLER}", f"https://localhost/{INSTALLER}"]
)
def test_a_plain_https_address_passes(signed: Path, url: str) -> None:
    assert _latest_with(signed, lambda d: d["platforms"]["windows-x86_64"].update(url=url)) == []


@pytest.mark.parametrize("url", [5, f"https://x/{INSTALLER}?token=1", "https://x/other.exe"])
def test_an_address_of_something_else_is_refused(signed: Path, url: object) -> None:
    found = _latest_with(signed, lambda d: d["platforms"]["windows-x86_64"].update(url=url))
    assert f"latest.json points at {url!r}, not at {INSTALLER}" in found


@pytest.mark.parametrize("text", ["[]", "null", '"x"', '{"platforms": []}'])
def test_a_latest_json_of_another_shape_is_a_problem_line(signed: Path, text: str) -> None:
    (signed / "latest.json").write_text(text, encoding="utf-8")
    _write_sums(signed)
    found = problems(signed, "1.2.3", trusted_key=THROWAWAY_KEY)
    assert found[0].startswith("latest.json holds the keys ")


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('"notes": ""', '"version": "9.9.9", "notes": ""'),
        ('"notes": ""', '"notes": NaN, "notes": ""'),
        ('"url": ', '"url": 5, "url": '),
        ('"notes": ""', '"notes": Infinity'),
    ],
    ids=["version-twice", "nan-then-text", "url-twice", "infinity"],
)
def test_json_with_a_repeated_key_or_a_non_json_number_is_refused(
    signed: Path, before: str, after: str
) -> None:
    latest = signed / "latest.json"
    text = latest.read_text("utf-8")
    assert text.count(before) == 1
    latest.write_text(text.replace(before, after), encoding="utf-8")
    _write_sums(signed)
    found = problems(signed, "1.2.3", trusted_key=THROWAWAY_KEY)
    assert len(found) == 1
    assert found[0].startswith("latest.json is not JSON the updater can read: ")
