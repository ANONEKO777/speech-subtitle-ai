from __future__ import annotations

import os
import shutil
import uuid
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from backend.core.audio import HOMEBREW_DIRS
from backend.core.bundle import bundled_runtime_program
from backend.core.notices import ADD_ON, LOCAL_BUILD, Notice, noticed
from backend.manager.download import Item, Plan, old_of, part_of, recover_swap, staging_of
from backend.manager.registry import Registry, Runtime
from backend.manager.storage import Storage

TRASH_MARK = ".trash-"


class NotInstallable(ValueError):
    pass


def local_build_notice(runtime: Runtime, storage: Storage) -> Notice:
    """What to tell a person whose runtime is built on the machine and is not there yet."""
    assert runtime.build is not None and runtime.executable is not None
    return LOCAL_BUILD(
        engine=runtime.engine,
        script=runtime.build.script,
        program=Path(runtime.executable).name,
        folder=str(storage.runtime_dir(runtime)),
    )


class Origin(StrEnum):
    """Whose a program with no published download is. Only an `OWN` one may be deleted."""

    OWN = "own"
    """In the app's runtimes folder, where the build script puts it."""
    BUNDLED = "bundled"
    """Inside the packaged app."""
    SYSTEM = "system"
    """On PATH or in a Homebrew folder."""


@dataclass(frozen=True, slots=True)
class LocalProgram:
    path: Path
    origin: Origin


def _find_local_build(runtime: Runtime, storage: Storage) -> LocalProgram | None:
    """The program of a runtime nobody publishes a download of: the one built into the runtimes
    folder first (somebody built it on purpose), then the one inside the app, then one on PATH,
    then one in the Homebrew folders."""
    assert runtime.executable is not None
    own = storage.runtime_dir(runtime) / runtime.executable
    if own.is_file():
        return LocalProgram(own, Origin.OWN)
    inside = bundled_runtime_program(runtime.id, runtime.executable)
    if inside is not None:
        return LocalProgram(inside, Origin.BUNDLED)
    name = Path(runtime.executable).name
    found = shutil.which(name) or shutil.which(name, path=os.pathsep.join(HOMEBREW_DIRS))
    return LocalProgram(Path(found), Origin.SYSTEM) if found else None


def local_program(runtime: Runtime, storage: Storage) -> LocalProgram | None:
    """`_find_local_build` for a runtime that is built on the machine, None for a download."""
    return _find_local_build(runtime, storage) if runtime.is_local_build else None


def program_of(runtime: Runtime, storage: Storage) -> Path:
    """Where the runtime's program is, or where it would be: nothing is checked for a download,
    so a runtime that is not installed yet reports its own missing path."""
    if runtime.is_local_build:
        found = _find_local_build(runtime, storage)
        if found is not None:
            return found.path
    return storage.runtime_dir(runtime) / (runtime.executable or "")


def runtime_bundle(runtime_id: str, registry: Registry, storage: Storage) -> tuple[Runtime, ...]:
    runtime = registry.runtimes[runtime_id]
    if runtime.is_local_build:
        raise noticed(NotInstallable, local_build_notice(runtime, storage))
    if runtime.executable is None:
        raise noticed(NotInstallable, ADD_ON(asset=runtime_id))
    return (runtime, *(registry.runtimes[need] for need in runtime.needs))


def runtime_plan(runtime_id: str, registry: Registry, storage: Storage) -> Plan:
    runtime, *addons = runtime_bundle(runtime_id, registry, storage)
    items = tuple(
        Item(r.url, storage.archive_file(r), r.sha256, r.size_bytes) for r in (runtime, *addons)
    )
    return Plan(
        runtime_id, items, unpack_to=storage.runtime_dir(runtime), entry_point=runtime.executable
    )


def recover_runtime(runtime: Runtime, storage: Storage) -> None:
    """Finish a swap that a kill stopped halfway (see `recover_swap`)."""
    recover_swap(storage.runtime_dir(runtime), runtime.executable)


def recover_runtimes(registry: Registry, storage: Storage) -> None:
    """Settle half-done swaps and finish deletes that stopped after the folder was renamed."""
    root = storage.runtimes_root
    if root.is_dir():
        for leftover in root.glob(f"*{TRASH_MARK}*"):
            shutil.rmtree(leftover, ignore_errors=True)
    for runtime in registry.runtimes.values():
        if runtime.executable is not None:
            recover_runtime(runtime, storage)


def runtime_executable(runtime_id: str, registry: Registry, storage: Storage) -> Path | None:
    runtime = registry.runtimes[runtime_id]
    if runtime.executable is None:
        return None
    if runtime.is_local_build:
        found = _find_local_build(runtime, storage)
        return found.path if found else None
    recover_runtime(runtime, storage)
    path = storage.runtime_dir(runtime) / runtime.executable
    return path if path.is_file() else None


def _rename_to_trash(folders: list[Path]) -> list[Path]:
    """Rename each folder to a trash name beside it. A rename fails while any file inside is
    locked, so a failure puts back what was renamed and leaves every folder as it was."""
    moved: list[tuple[Path, Path]] = []
    try:
        for folder in folders:
            trash = folder.with_name(f"{folder.name}{TRASH_MARK}{uuid.uuid4().hex[:8]}")
            os.replace(folder, trash)
            moved.append((folder, trash))
    except BaseException:
        for folder, trash in reversed(moved):
            os.replace(trash, folder)
        raise
    return [trash for _, trash in moved]


def delete_runtime(runtime_id: str, registry: Registry, storage: Storage) -> None:
    """All or nothing for the user: the runtime folder is renamed away first, which fails (and
    changes nothing) while a program holds any file in it. The renamed folder is then deleted;
    what a locked file leaves behind is swept at the next start by `recover_runtimes`."""
    if registry.runtimes[runtime_id].is_local_build:
        folder = storage.runtime_dir(registry.runtimes[runtime_id])
        for trash in _rename_to_trash([folder] if folder.exists() else []):
            shutil.rmtree(trash, ignore_errors=True)
        return
    plan = runtime_plan(runtime_id, registry, storage)
    if plan.unpack_to is not None:
        folders = [
            folder
            for folder in (plan.unpack_to, old_of(plan.unpack_to), staging_of(plan.unpack_to))
            if folder.exists()
        ]
        for trash in _rename_to_trash(folders):
            shutil.rmtree(trash, ignore_errors=True)
    for item in plan.items:
        item.dest.unlink(missing_ok=True)
        part_of(item.dest).unlink(missing_ok=True)
