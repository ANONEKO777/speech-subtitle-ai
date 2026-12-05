"""The speech programs with the data, models and temp folders named in other scripts.

whisper-cli and CrispASR are stood in for by `fixtures/engines/strict_cli.py`, which opens only
what the real ones open (measured on Windows with b5454 and v0.8.49): a file named in plain ASCII,
either whole or below its working folder without a `..`."""

import subprocess
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from backend.core import vc_runtime
from backend.core.vad import Chunk
from backend.engines.base import EngineUnavailableError, SubprocessEngine
from backend.engines.chunks import transcribe_chunks
from backend.engines.crispasr import ENGINE_ID as CRISPASR_ID
from backend.engines.table import create_engine, engine_paths
from backend.engines.whispercpp import ENGINE_ID as WHISPERCPP_ID
from backend.engines.whispercpp import name_languages
from backend.manager import registry, selftest
from backend.manager.profiles import Device
from backend.manager.resolve import Request, SettingsError, resolve
from backend.manager.storage import Storage, StorageConfig

FIXTURES = Path(__file__).parent / "fixtures"
STRICT_CLI = FIXTURES / "engines" / "strict_cli.py"
WAV_15S = FIXTURES / "en_15s.wav"
ENGINES = (WHISPERCPP_ID, CRISPASR_ID)
NAMES = ("王小明", "José", "한글", "王 José 'q' [x] & (1)")


@dataclass(frozen=True)
class Started:
    argv: list[str]
    cwd: str | None


def no_runtime_check(_error: type[Exception]) -> None:
    pass


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Started]]:
    """Runs the stand-in wherever a speech program would be started, and keeps what it was given."""
    seen: list[Started] = []
    real = subprocess.Popen

    class Popen(real):  # type: ignore[type-arg]
        def __init__(self, command: list[str], *args: Any, **kwargs: Any) -> None:
            if Path(command[0]).name in ("whisper-cli.exe", "crispasr.exe"):
                cwd = kwargs.get("cwd")
                seen.append(Started(list(command), None if cwd is None else str(cwd)))
                command = [sys.executable, str(STRICT_CLI), *command[1:]]
            super().__init__(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", Popen)
    monkeypatch.setattr(vc_runtime, "require", no_runtime_check)
    yield seen


def install(storage: Storage, engine_id: str) -> SubprocessEngine:
    """The engine's files where the downloader puts them, as empty files."""
    found = engine_paths(engine_id, storage)
    for path in (found.binary, found.model, found.aligner):
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")
    return create_engine(engine_id, found.binary, found.model, aligner=found.aligner)


def use_temp(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(tempfile, "tempdir", str(folder))


def refuse_the_drive_root(monkeypatch: pytest.MonkeyPatch) -> None:
    """A machine where nothing can be made on the root of the temp folder's drive."""
    real = tempfile.mkdtemp

    def mkdtemp(*args: Any, **kwargs: Any) -> str:
        folder = kwargs.get("dir", args[2] if len(args) > 2 else None)
        if folder is not None and Path(folder) == Path(Path(folder).anchor):
            raise PermissionError(13, "Access is denied", str(folder))
        return real(*args, **kwargs)

    monkeypatch.setattr(tempfile, "mkdtemp", mkdtemp)


def heard(engine: SubprocessEngine, wav: Path = WAV_15S) -> list[str]:
    return [segment.text for segment in engine.transcribe(wav)]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("engine_id", ENGINES)
def test_a_user_folder_in_another_script_transcribes(
    engine_id: str,
    name: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    started: list[Started],
) -> None:
    home = tmp_path / name
    use_temp(monkeypatch, home / "Temp")
    engine = install(Storage(home / "data"), engine_id)
    wav = home / f"{name} 演講.wav"
    wav.write_bytes(WAV_15S.read_bytes())

    assert heard(engine, wav) == ["hello"]


@pytest.mark.parametrize("engine_id", ENGINES)
def test_models_moved_to_another_folder_in_another_script_transcribe(
    engine_id: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, started: list[Started]
) -> None:
    use_temp(monkeypatch, tmp_path / "王小明" / "Temp")
    storage = Storage(tmp_path / "data")
    storage.update(StorageConfig(models_dir=tmp_path / "模型 é" / "models"))

    assert heard(install(storage, engine_id)) == ["hello"]


@pytest.mark.parametrize("engine_id", ENGINES)
def test_chunks_transcribe_when_the_drive_root_cannot_be_written(
    engine_id: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, started: list[Started]
) -> None:
    home = tmp_path / "王小明"
    use_temp(monkeypatch, home / "Temp")
    engine = install(Storage(home / "data"), engine_id)
    refuse_the_drive_root(monkeypatch)

    words = transcribe_chunks(engine, WAV_15S, [Chunk(0, 4000)])

    assert [w.text for w in words] == ["hello"]
    assert list((home / "Temp").iterdir()) == []
    assert [p.name for p in (home / "data" / "models").rglob("vst-asr-*")] == []


@pytest.mark.parametrize("engine_id", ENGINES)
def test_a_non_ascii_temp_folder_alone_needs_no_drive_root(
    engine_id: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, started: list[Started]
) -> None:
    engine = install(Storage(tmp_path / "data"), engine_id)
    use_temp(monkeypatch, tmp_path / "暫存")
    refuse_the_drive_root(monkeypatch)

    assert heard(engine) == ["hello"]


@pytest.mark.parametrize("engine_id", ENGINES)
def test_ascii_folders_give_the_program_the_command_it_always_got(
    engine_id: str, tmp_path: Path, started: list[Started]
) -> None:
    engine = install(Storage(tmp_path / "data"), engine_id)

    heard(engine)

    (run,) = started
    assert run.cwd is None
    work = Path(run.argv[run.argv.index("-of") + 1]).parent
    assert run.argv == engine.command([WAV_15S], [work / "o00000"], "en")


def test_the_video_language_is_named_with_the_model_in_a_chinese_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, started: list[Started]
) -> None:
    home = tmp_path / "王小明"
    use_temp(monkeypatch, home / "Temp")
    install(Storage(home / "data"), WHISPERCPP_ID)
    found = engine_paths(WHISPERCPP_ID, Storage(home / "data"))
    wav = home / "José.wav"
    wav.write_bytes(WAV_15S.read_bytes())

    named = name_languages(
        found.binary, found.model, [wav, WAV_15S], device=Device.CUDA, timeout_s=60
    )

    assert [h.code for h in named] == ["en", "en"]


@pytest.mark.parametrize("device", (Device.CUDA, Device.CPU))
def test_the_self_test_passes_on_a_chinese_data_folder(
    device: Device, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, started: list[Started]
) -> None:
    home = tmp_path / "한글 José"
    use_temp(monkeypatch, home / "Temp")
    install(Storage(home / "data"), WHISPERCPP_ID)
    found = engine_paths(WHISPERCPP_ID, Storage(home / "data"))

    said = selftest.real_probe("asr", found.binary, found.model, device, 60)

    assert "silence" in str(getattr(said, "message", said))


def test_a_model_file_that_cannot_be_given_is_refused_with_what_to_do(
    tmp_path: Path, started: list[Started]
) -> None:
    storage = Storage(tmp_path / "data")
    install(storage, WHISPERCPP_ID)
    binary = engine_paths(WHISPERCPP_ID, storage).binary
    model = tmp_path / "模型.bin"
    model.write_bytes(b"x")
    engine = create_engine(WHISPERCPP_ID, binary, model)

    assert not engine.is_available()
    with pytest.raises(EngineUnavailableError, match="rename") as info:
        engine.transcribe(WAV_15S)

    assert str(model) in str(info.value)
    assert started == []
    with pytest.raises(SettingsError, match="rename"):
        resolve(Request(asr_model=model, user_data=tmp_path / "data"), tmp_path / "project")


def test_such_a_model_file_is_not_refused_on_a_mac(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = Storage(tmp_path / "data")
    install(storage, WHISPERCPP_ID)
    binary = engine_paths(WHISPERCPP_ID, storage).binary
    model = tmp_path / "模型.bin"
    model.write_bytes(b"x")
    engine = create_engine(WHISPERCPP_ID, binary, model)
    monkeypatch.setattr(sys, "platform", "darwin")

    assert engine.is_available()


def test_every_file_the_app_downloads_for_an_engine_has_an_ascii_name() -> None:
    """The app's own layout can always be given to a program only while this holds."""
    listed = registry.load()
    names = [f"{m.id}/{m.file}" for m in listed.models.values()]
    names += [f"{r.id}/{r.executable}" for r in listed.runtimes.values()]

    assert [n for n in names if not n.isascii()] == []
