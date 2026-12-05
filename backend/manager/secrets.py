"""Where the cloud API key lives: encrypted for the current Windows user, in the user data folder.

The key never goes into `settings.json`, a log line, an API response or a project folder."""

from __future__ import annotations

import ctypes
import json
import sys
import threading
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from backend.core.notices import (
    CLOUD_KEY_UNAVAILABLE,
    SECRETS_DPAPI_FAILED,
    SECRETS_NEED_DPAPI,
    noticed,
)
from backend.core.subtitle_io import write_bytes_file
from backend.manager.platforms import WIN_X64, detect_platform
from backend.manager.settings import LlmSettings, LlmSource

SECRETS_DIR = "secrets"
LLM_KEY = "llm_api_key"
_ENTROPY = b"video-subtitle-translator/v1"
_UI_FORBIDDEN = 0x1


class SecretError(RuntimeError):
    pass


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...
    def clear(self, name: str) -> None: ...


@dataclass(frozen=True, slots=True)
class BoundKey:
    """The saved cloud key with the one address it may be sent to."""

    key: str
    address: str
    """The cloud address it was entered for. Empty when nothing says which that was."""
    bare: bool = False
    """Stored by an earlier version without its address, which `address` only infers."""


def save_llm_key(store: SecretStore, key: str, address: str) -> None:
    """Keep the key and its address as one value, so that neither is ever written alone."""
    store.set(LLM_KEY, json.dumps({"v": 1, "address": address, "key": key}))


def read_llm_key(store: SecretStore, saved: LlmSettings) -> BoundKey | None:
    """The saved cloud key. A bare one, from an earlier version, belongs to the address of the
    saved settings when they are a cloud source the person consented to, else to none."""
    value = store.get(LLM_KEY)
    if not value:
        return None
    try:
        stored: object = json.loads(value)
    except ValueError:
        stored = None
    match stored:
        case {"v": 1, "key": str(key), "address": str(address)}:
            return BoundKey(key, address)
        case _:
            pass
    consented = saved.source is LlmSource.CLOUD and saved.cloud_consent
    return BoundKey(value, saved.cloud_url if consented else "", bare=True)


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob_of(data: bytes) -> tuple[_Blob, ctypes.Array[ctypes.c_char]]:
    buffer = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer


def _transform(data: bytes, *, protect: bool) -> bytes:
    if sys.platform != "win32":
        raise noticed(SecretError, SECRETS_NEED_DPAPI())
    source, _keep = _blob_of(data)
    entropy, _keep_entropy = _blob_of(_ENTROPY)
    out = _Blob()
    crypt32 = ctypes.windll.crypt32
    call = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = call(
        ctypes.byref(source),
        None,
        ctypes.byref(entropy),
        None,
        None,
        _UI_FORBIDDEN,
        ctypes.byref(out),
    )
    if not ok:
        raise noticed(SecretError, SECRETS_DPAPI_FAILED(code=str(ctypes.GetLastError())))
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


class DpapiSecretStore:
    def __init__(self, user_data: Path) -> None:
        self._dir = user_data / SECRETS_DIR
        self._lock = threading.Lock()

    def _path(self, name: str) -> Path:
        return self._dir / f"{name}.dpapi"

    def get(self, name: str) -> str | None:
        with self._lock:
            try:
                blob = self._path(name).read_bytes()
            except FileNotFoundError:
                return None
            return _transform(blob, protect=False).decode("utf-8")

    def set(self, name: str, value: str) -> None:
        with self._lock:
            self._dir.mkdir(parents=True, exist_ok=True)
            write_bytes_file(self._path(name), _transform(value.encode("utf-8"), protect=True))

    def clear(self, name: str) -> None:
        with self._lock:
            self._path(name).unlink(missing_ok=True)


class MemorySecretStore:
    """For tests, and for a machine without DPAPI."""

    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        return self._values.get(name)

    def set(self, name: str, value: str) -> None:
        self._values[name] = value

    def clear(self, name: str) -> None:
        self._values.pop(name, None)


class UnavailableSecretStore:
    """For a platform with no key store yet (macOS): nothing is saved and saving says so in plain
    words, so the settings page shows a refusal and not an error. Reading finds no key."""

    def get(self, name: str) -> str | None:
        return None

    def set(self, name: str, value: str) -> None:
        raise noticed(SecretError, CLOUD_KEY_UNAVAILABLE())

    def clear(self, name: str) -> None:
        return None


def default_secret_store(user_data: Path, platform: str | None = None) -> SecretStore:
    """The key store of `platform` (this machine's when None): DPAPI on Windows, none on a Mac."""
    platform = detect_platform() if platform is None else platform
    if platform == WIN_X64:
        return DpapiSecretStore(user_data)
    return UnavailableSecretStore()
