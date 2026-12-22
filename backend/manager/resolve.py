"""Turn what a user typed (CLI options, later an API body) into pipeline `Settings` and `Ports`.

This is the boundary: files are looked up and checked here, and what the pipeline keys on is
reduced to identity strings. The pipeline itself never sees a path to a model."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from backend.core import audio, notices, vad
from backend.core.languages import UnknownLanguage
from backend.core.languages import get as get_language
from backend.core.model import DEFAULT_SOURCE, Word
from backend.core.notices import Template, noticed
from backend.core.pipeline import LLM_LOG, LlmSession, Ports, ProgressCb, Settings
from backend.core.source_langs import UnknownSource, default_engine, default_target, get_source
from backend.core.summarize import summary_chat
from backend.core.translate import BATCH_SIZE, GlossaryEntry, glossary_for, reply_limit
from backend.core.vad import Chunk
from backend.engines.chunks import transcribe_chunks
from backend.engines.crispasr import ENGINE_ID as CRISPASR_ID
from backend.engines.mixed import transcribe_mixed
from backend.engines.paths import unopenable
from backend.engines.table import (
    AUTO_ENGINE,
    create_engine,
    engine_paths,
    missing_files,
    spec_for,
    spec_for_model,
)
from backend.engines.whispercpp import ENGINE_ID as WHISPERCPP_ID
from backend.llm.ask import ChatFn, json_chat
from backend.llm.client import LLM_SEED, LlmConfig
from backend.llm.local_server import ALL_LAYERS, NO_THINK, LlamaServer
from backend.manager import registry as registry_module
from backend.manager.active import resolve_active
from backend.manager.hardware import Hardware, detect
from backend.manager.profiles import (
    ALL_PROFILES,
    LLM_CONTEXT,
    QWEN3_8B,
    VAD_MODEL,
    Device,
    runtime_set,
)
from backend.manager.registry import Model, Registry, Runtime
from backend.manager.runtimes import local_build_notice, recover_runtimes
from backend.manager.settings import load_settings
from backend.manager.storage import Storage, default_user_data

ENGINE_ALIASES = {"whispercpp": WHISPERCPP_ID, "crispasr": CRISPASR_ID}
DEFAULT_KEY_ENV = "VST_LLM_API_KEY"


class SettingsError(ValueError):
    """An option names something that does not exist or cannot be used."""


@dataclass(frozen=True, slots=True)
class Request:
    engine: str = ""
    """Empty takes the source's own default, so after construction it is always a name."""
    asr_bin: Path | None = None
    asr_model: Path | None = None
    aligner: Path | None = None
    cpu: bool = False
    llm: str = QWEN3_8B
    llm_model: str | None = None
    llm_key_env: str | None = None
    """The environment variable the key is read from when `llm_key` is empty. Only the command line
    names one: the service sends a source the key saved for it, or none."""
    llm_key: str = ""
    llama_server: Path | None = None
    vad_model: Path | None = None
    ffmpeg_dir: Path | None = None
    user_data: Path | None = None
    glossary: tuple[GlossaryEntry, ...] = ()
    summary_en: bool = False
    batch_size: int = BATCH_SIZE
    target_lang: str = ""
    """Empty takes the source's own default, so after construction it is always a code."""
    source_lang: str = DEFAULT_SOURCE
    keep_script: bool = False
    """Leave the characters of the talk, and of the glossary, as they are."""

    def __post_init__(self) -> None:
        if not self.engine:
            object.__setattr__(self, "engine", default_engine(self.source_lang))
        if not self.target_lang:
            object.__setattr__(self, "target_lang", default_target(self.source_lang))


def _file_id(path: Path) -> str:
    return f"file:{path.name}:{path.stat().st_size}"


def _registry_id(model: Model, runtime: Runtime | None = None) -> str:
    text = f"{model.id}@{model.version}:{model.sha256[:16]}"
    return text if runtime is None else f"{text}|{runtime.id}"


def _need_file(path: Path, missing: Template, **params: str) -> Path:
    """`path`, or a refusal that says `missing` about it."""
    if not path.is_file():
        raise noticed(SettingsError, missing(path=str(path), **params))
    return path


Transcribe = Callable[[Path, Sequence[Chunk], ProgressCb, threading.Event], list[Word]]


def _auto_engine(
    request: Request,
    storage: Storage,
    registry: Registry,
    detect_hardware: Callable[[], Hardware],
) -> str:
    """whisper.cpp, or the second engine of the active profile when the profile says it does
    better on this source and its files are on disk. The hardware is only looked at for a source
    some profile says that about."""
    source = request.source_lang
    if request.cpu or not any(source in p.fallback_first for p in ALL_PROFILES.values()):
        return WHISPERCPP_ID
    settings = load_settings(storage.user_data)
    profile = resolve_active(settings, detect_hardware(), registry).selection.profile
    if source not in profile.fallback_first or profile.asr_fallback is None:
        return WHISPERCPP_ID
    engine_id = spec_for_model(profile.asr_fallback.model).id
    return WHISPERCPP_ID if missing_files(engine_id, storage, registry=registry) else engine_id


def _asr(
    request: Request,
    storage: Storage,
    registry: Registry,
    detect_hardware: Callable[[], Hardware] = detect,
) -> tuple[str, str, Transcribe]:
    source = get_source(request.source_lang)
    if source.asr_engine:
        engine_id = source.asr_engine
    elif request.engine == AUTO_ENGINE:
        engine_id = _auto_engine(request, storage, registry, detect_hardware)
    else:
        engine_id = ENGINE_ALIASES.get(request.engine, request.engine)
    if source.asr_engine and request.cpu:
        raise noticed(SettingsError, notices.MIXED_HAS_NO_CPU_BUILD())
    try:
        spec = spec_for(engine_id)
    except ValueError as exc:
        raise SettingsError(str(exc)) from exc
    cpu_runtime = runtime_set().whisper_cpu if request.cpu and engine_id == WHISPERCPP_ID else None
    found = engine_paths(engine_id, storage, registry=registry, runtime_id=cpu_runtime)
    found_runtime = cpu_runtime or spec.runtime_id
    runtime = registry.runtimes[found_runtime]
    if runtime.is_local_build and not request.asr_bin and not found.binary.is_file():
        raise noticed(SettingsError, local_build_notice(runtime, storage))
    try:
        binary = _need_file(
            request.asr_bin or found.binary, notices.ASR_PROGRAM_NOT_FOUND, engine=engine_id
        )
        model = _need_file(
            request.asr_model or found.model, notices.ASR_MODEL_NOT_FOUND, engine=engine_id
        )
    except SettingsError as exc:
        if source.asr_engine:
            needed = notices.MIXED_NOT_INSTALLED(detail=str(exc))
            raise noticed(SettingsError, needed) from exc
        raise
    aligner = request.aligner or found.aligner
    if spec.needs_aligner:
        aligner = _need_file(
            aligner or Path("aligner"), notices.ASR_ALIGNER_NOT_FOUND, engine=engine_id
        )
    if blocked := unopenable([model, aligner] if aligner else [model]):
        refused = notices.ENGINE_UNOPENABLE_PATH(engine=engine_id, path=str(blocked))
        raise noticed(SettingsError, refused)
    model_entry = registry.models[spec.model_id]
    parts = [
        _file_id(request.asr_model) if request.asr_model else _registry_id(model_entry),
        _file_id(request.asr_bin) if request.asr_bin else f"runtime:{runtime.id}",
    ]
    if aligner is not None:
        aligner_entry = next(
            registry.models[n]
            for n in model_entry.needs
            if registry.models[n].kind is registry_module.ModelKind.ALIGNER
        )
        parts.append(_file_id(request.aligner) if request.aligner else _registry_id(aligner_entry))
    device = Device.CPU if request.cpu else _gpu_device(runtime)

    def transcribe(
        wav: Path, chunks: Sequence[Chunk], progress: ProgressCb, cancel: threading.Event
    ) -> list[Word]:
        engine = create_engine(
            engine_id, binary, model, aligner=aligner, device=device, strict=not source.mixed
        )
        if source.mixed:
            return transcribe_mixed(engine, wav, chunks, progress, cancel)
        return transcribe_chunks(engine, wav, chunks, request.source_lang, progress, cancel)

    return engine_id, "|".join(parts), transcribe


def _gpu_device(runtime: Runtime) -> Device:
    return {"metal": Device.METAL, "vulkan": Device.VULKAN}.get(runtime.backend, Device.CUDA)


def _vad_model(request: Request, storage: Storage, registry: Registry) -> tuple[Path, str]:
    if request.vad_model:
        return _need_file(request.vad_model, notices.VAD_NOT_FOUND), _file_id(request.vad_model)
    model = registry.models[VAD_MODEL]
    path = _need_file(storage.model_file(model), notices.VAD_NOT_FOUND_HINT)
    return path, _registry_id(model)


def _remote_config(request: Request) -> LlmConfig:
    if not request.llm_model:
        raise SettingsError("--llm-model is required when --llm is a URL")
    key = request.llm_key
    if not key and request.llm_key_env:
        key = os.environ.get(request.llm_key_env, "")
    try:
        return LlmConfig(
            request.llm.rstrip("/"), request.llm_model, key, extra_body={"seed": LLM_SEED}
        )
    except ValueError as exc:
        raise SettingsError(str(exc)) from exc


def _local_llm(request: Request, storage: Storage, registry: Registry) -> tuple[Path, Path, str]:
    twins = runtime_set()
    runtime = registry.runtimes[twins.llama_cpu if request.cpu else twins.llama]
    server = request.llama_server or storage.runtime_dir(runtime) / (runtime.executable or "")
    server = _need_file(server, notices.LLAMA_SERVER_NOT_FOUND)
    as_path = Path(request.llm)
    if as_path.suffix.lower() == ".gguf" or as_path.is_file():
        gguf = _need_file(as_path, notices.LLM_FILE_NOT_FOUND)
        model_id = _file_id(gguf)
    else:
        model = registry.models.get(request.llm)
        if model is None or model.kind is not registry_module.ModelKind.LLM:
            known = sorted(m.id for m in registry.models.values() if m.kind.value == "llm")
            raise SettingsError(
                f"--llm {request.llm!r} is not a URL, a .gguf file or a known LLM {known}"
            )
        gguf = _need_file(storage.model_file(model), notices.LLM_MODEL_NOT_FOUND, model=model.id)
        model_id = _registry_id(model)
    runtime_id = _file_id(request.llama_server) if request.llama_server else runtime.id
    return server, gguf, f"{model_id}|{runtime_id}"


def _glossary(request: Request) -> tuple[GlossaryEntry, ...]:
    """The glossary of the run. The terms a person typed are also given the ways the rewritten
    talk may write them, so that a term typed in the other script is still found."""
    source = get_source(request.source_lang)
    user = request.glossary
    if (script := source.script) and not request.keep_script:
        user = tuple(
            replace(entry, term=term) for entry in user for term in script.spellings(entry.term)
        )
    return glossary_for(source.code, user)


def resolve(
    request: Request, folder: Path, detect_hardware: Callable[[], Hardware] = detect
) -> tuple[Settings, Ports]:
    storage = Storage(request.user_data or default_user_data())
    registry = registry_module.load()
    recover_runtimes(registry, storage)
    engine_id, asr_identity, transcribe = _asr(request, storage, registry, detect_hardware)
    vad_path, vad_identity = _vad_model(request, storage, registry)
    ffmpeg_dir = request.ffmpeg_dir

    def extract_audio(video: Path, wav: Path, cancel: threading.Event) -> None:
        audio.extract(video, wav, tool_dir=ffmpeg_dir, cancel=cancel)

    mixed = get_source(request.source_lang).mixed

    def split_vad(wav: Path) -> list[Chunk]:
        return vad.split_at_pauses(wav, vad_path) if mixed else vad.split(wav, vad_path)

    reply_tokens = get_source(request.source_lang).reply_tokens
    opener: Callable[[threading.Event], AbstractContextManager[LlmSession]]
    if request.llm.startswith(("http://", "https://")):
        config = _remote_config(request)
        llm_identity = f"remote:{config.base_url}#{config.model}"

        def remote(seed: int) -> LlmSession:
            seeded = replace(config, extra_body={**config.extra_body, "seed": seed})
            return LlmSession(json_chat(seeded, reply_tokens), summary_chat(seeded), reseed=remote)

        @contextmanager
        def open_remote(cancel: threading.Event) -> Generator[LlmSession]:
            yield remote(LLM_SEED)

        opener = open_remote
    else:
        server, gguf, llm_identity = _local_llm(request, storage, registry)
        cpu_on_metal = request.cpu and registry.runtimes[runtime_set().llama_cpu].backend == "metal"
        gpu_layers = 0 if cpu_on_metal else ALL_LAYERS

        @contextmanager
        def open_local(cancel: threading.Event) -> Generator[LlmSession]:
            log_path = folder / LLM_LOG
            with LlamaServer(
                server,
                gguf,
                log_path=log_path,
                ctx=LLM_CONTEXT,
                gpu_layers=gpu_layers,
                cancel=cancel,
            ) as running:

                def local(seed: int) -> LlmSession:
                    config = LlmConfig(
                        running.base_url,
                        "local",
                        running.api_key,
                        extra_body={**NO_THINK, "seed": seed},
                    )

                    def translate_for(cues: int) -> ChatFn:
                        return json_chat(config, reply_tokens or reply_limit(cues), whole=True)

                    return LlmSession(
                        json_chat(config, reply_tokens), summary_chat(config), translate_for, local
                    )

                yield local(LLM_SEED)

        opener = open_local
    try:
        target = get_language(request.target_lang)
        source = get_source(request.source_lang)
        settings = Settings(
            asr_engine=engine_id,
            asr_identity=asr_identity,
            vad_identity=vad_identity,
            llm_identity=llm_identity,
            source_lang=source.code,
            glossary=_glossary(request),
            keep_script=request.keep_script,
            target_lang=target.code,
            summary_en=request.summary_en,
            batch_size=request.batch_size,
        )
    except (UnknownLanguage, UnknownSource, ValueError) as exc:
        raise SettingsError(str(exc)) from exc
    return settings, Ports(extract_audio, split_vad, transcribe, opener)
