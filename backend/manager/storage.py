from __future__ import annotations

import contextlib
import os
import re
import stat
import sys
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import cast

from backend.core import notices
from backend.core.damaged import ProblemLog, copy_aside, set_aside
from backend.core.jsontext import parse_json
from backend.core.notices import noticed, notices_of
from backend.manager.registry import Model, Runtime
from backend.manager.settings import write_json_atomic

USER_DATA_ENV = "VST_USER_DATA"
CONFIG_FILE = "storage.json"
APP_DIR = "video-subtitle-translator"
_SCHEMES = ("https://", "http://")
_USERINFO = re.compile(r"[a-z][a-z0-9+.-]*://[^/?#]*@", re.IGNORECASE)


class StorageError(ValueError):
    pass


def default_user_data(
    env: Mapping[str, str] | None = None, system: str | None = None, home: Path | None = None
) -> Path:
    """`$VST_USER_DATA`, else the folder the platform keeps application data in: `%LOCALAPPDATA%`
    on Windows, `~/Library/Application Support` on a Mac. The desktop shell computes the same
    path, so a change here needs the same change in `app/src-tauri/src/folders.rs`."""
    env = os.environ if env is None else env
    if env.get(USER_DATA_ENV):
        return Path(env[USER_DATA_ENV])
    system = sys.platform if system is None else system
    home = Path.home() if home is None else home
    if system == "darwin":
        return home / "Library" / "Application Support" / APP_DIR
    base = env.get("LOCALAPPDATA") or str(home / ".local" / "share")
    return Path(base) / APP_DIR


@dataclass(frozen=True, slots=True)
class StorageConfig:
    models_dir: Path | None = None
    mirrors: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))


def _usable_folder(value: object) -> bool:
    return isinstance(value, str) and Path(value).is_absolute()


def _names_a_user(url: object) -> bool:
    """Download notes and failures name a host with whatever precedes its "@"."""
    return isinstance(url, str) and _USERINFO.match(url) is not None


def _usable_mirror(origin: object, target: object) -> bool:
    return (
        not _names_a_user(origin)
        and not _names_a_user(target)
        and isinstance(origin, str)
        and isinstance(target, str)
        and origin.startswith("https://")
        and target.startswith(_SCHEMES)
    )


def parse_config(raw: object) -> StorageConfig:
    if not isinstance(raw, dict):
        raise StorageError("storage config must be an object with models_dir and mirrors")
    data = cast(dict[object, object], raw)
    if set(data) - {"models_dir", "mirrors"}:
        raise StorageError("storage config must be an object with models_dir and mirrors")
    models_dir = data.get("models_dir")
    if models_dir is not None and not _usable_folder(models_dir):
        raise noticed(StorageError, notices.STORAGE_NOT_ABSOLUTE())
    mirrors = data.get("mirrors", {})
    if not isinstance(mirrors, dict):
        raise StorageError("mirrors must map an origin prefix to a replacement prefix")
    checked: dict[str, str] = {}
    for origin, target in cast(dict[object, object], mirrors).items():
        if _names_a_user(origin) or _names_a_user(target):
            raise StorageError("bad mirror: an address must not hold a user name or password")
        if not _usable_mirror(origin, target):
            raise StorageError(f"bad mirror {origin!r} -> {target!r}: need https:// -> http(s)://")
        checked[cast(str, origin)] = cast(str, target)
    folder = Path(cast(str, models_dir)) if models_dir else None
    return StorageConfig(folder, MappingProxyType(checked))


@dataclass(frozen=True, slots=True)
class Salvage:
    """What can still be used of a config file that cannot be used as it is."""

    config: StorageConfig = field(default_factory=StorageConfig)
    dropped: tuple[str, ...] = ()
    """The entries left out of `config`, by name."""
    lost_folder: str | None = None
    """The models folder the file names, when `config` could not keep it."""


_NAMED_FOLDER = re.compile(r""""models_dir"\s*:\s*("(?:[^"\\]|\\.)*")""")


def _folder_in_broken_text(text: str) -> str | None:
    found = _NAMED_FOLDER.search(text)
    if not found:
        return None
    try:
        return cast(str, parse_json(found[1])) or None
    except ValueError:
        return None


def salvage(content: bytes) -> Salvage:
    """Keep each entry of a config file that is valid by itself."""
    try:
        raw = parse_json(content.decode("utf-8-sig"))
    except ValueError:
        # A path read from bytes in an unknown encoding is only fit to show.
        return Salvage(lost_folder=_folder_in_broken_text(content.decode("utf-8", "replace")))
    if not isinstance(raw, dict):
        return Salvage()
    data = cast("dict[str, object]", raw)
    dropped = [key for key in data if key not in ("models_dir", "mirrors")]
    folder = data.get("models_dir")
    lost = None
    if folder is not None and not _usable_folder(folder):
        dropped.append("models_dir")
        lost, folder = (folder if isinstance(folder, str) and folder else None), None
    mirrors = data.get("mirrors", {})
    kept: dict[str, str] = {}
    if not isinstance(mirrors, dict):
        dropped.append("mirrors")
    else:
        for origin, target in cast("dict[str, object]", mirrors).items():
            if _usable_mirror(origin, target):
                kept[origin] = cast(str, target)
            else:
                dropped.append("mirrors" if _names_a_user(origin) else f"mirrors: {origin}")
    config = StorageConfig(Path(cast(str, folder)) if folder else None, MappingProxyType(kept))
    return Salvage(config, tuple(dropped), lost)


def _decode(content: bytes) -> StorageConfig:
    """A byte order mark, which some editors write, is not damage."""
    return parse_config(parse_json(content.decode("utf-8-sig")))


def _read_config(path: Path) -> StorageConfig:
    return _decode(path.read_bytes())


def _config_json(config: StorageConfig) -> dict[str, object]:
    return {
        "models_dir": str(config.models_dir) if config.models_dir else None,
        "mirrors": dict(config.mirrors),
    }


def _replace_config(path: Path, config: StorageConfig) -> None:
    try:
        write_json_atomic(path, _config_json(config))
    except PermissionError:
        # Windows replaces no read-only file. A copy of this one is already beside it.
        path.chmod(stat.S_IREAD | stat.S_IWRITE)
        write_json_atomic(path, _config_json(config))


def set_aside_unreadable_config(user_data: Path, problems: ProblemLog) -> None:
    """Before a service opens `Storage`: a config file that cannot be used as it is goes aside
    under another name. The entries that can be used are written back, and the rest take their
    defaults. A file that cannot be opened or moved stays, and `Storage` refuses it."""
    path = user_data / CONFIG_FILE
    if not path.is_file():
        return
    try:
        content = path.read_bytes()
    except OSError:
        return
    try:
        _decode(content)
        return
    except ValueError as exc:
        error = exc
    found = salvage(content)
    partly = found.config != StorageConfig()
    try:
        # A copy, while there is something to write back: the file with the models folder is
        # never absent, however this run ends.
        moved = copy_aside(path) if partly else set_aside(path)
    except OSError:
        return
    if partly:
        said = notices.STORAGE_PARTLY_KEPT(
            file=str(path), moved=str(moved), dropped=list(found.dropped)
        )
        problems.add(said)
    else:
        said = notices.STORAGE_SET_ASIDE(file=str(path), moved=str(moved), error=str(error))
        problems.add(said, *notices_of(error))
    if found.lost_folder:
        problems.add(notices.STORAGE_FOLDER_LOST(file=str(path), folder=found.lost_folder))
    if partly:
        # When even this fails, the file stays and `Storage` refuses it with the reason.
        with contextlib.suppress(OSError):
            _replace_config(path, found.config)


class Storage:
    def __init__(self, user_data: Path) -> None:
        self.user_data = user_data
        self._lock = threading.Lock()
        self._config = self._load()

    @property
    def config(self) -> StorageConfig:
        return self._config

    @property
    def models_root(self) -> Path:
        return self._config.models_dir or self.user_data / "models"

    @property
    def runtimes_root(self) -> Path:
        return self.user_data / "runtimes"

    @property
    def archives_dir(self) -> Path:
        return self.runtimes_root / "_archives"

    def model_file(self, model: Model) -> Path:
        return self.models_root / model.id / model.file

    def runtime_dir(self, runtime: Runtime) -> Path:
        return self.runtimes_root / runtime.id

    def archive_file(self, runtime: Runtime) -> Path:
        return self.archives_dir / runtime.file

    def resolve_url(self, url: str) -> str:
        mirrors = self._config.mirrors
        for origin in sorted(mirrors, key=len, reverse=True):
            if url.startswith(origin):
                return mirrors[origin] + url[len(origin) :]
        return url

    def update(self, config: StorageConfig) -> None:
        with self._lock:
            write_json_atomic(self.user_data / CONFIG_FILE, _config_json(config))
            self._config = config

    def _load(self) -> StorageConfig:
        path = self.user_data / CONFIG_FILE
        if not path.is_file():
            return StorageConfig()
        try:
            return _read_config(path)
        except (OSError, ValueError) as exc:
            said = notices.STORAGE_CANNOT_READ(path=str(path), error=str(exc))
            raise noticed(StorageError, said) from exc
