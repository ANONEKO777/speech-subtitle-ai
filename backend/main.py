"""The local service the app talks to: `python -m backend.main`.

It listens on 127.0.0.1 on a port the system picks, makes a token that only this start knows, and
prints `READY port=<n> token=<t>` once it can answer. Every request must carry the token (see
`backend.api.auth`).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import socket
import sqlite3
import sys
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.api import (
    deletion,
    downloads,
    inventory,
    jobs,
    languages,
    models,
    player,
    playlists,
    profile,
    projects,
    queue,
    redo_range,
    runtimes,
    settings,
    term_lists,
)
from backend.api import problems as problems_api
from backend.api.auth import Guard, GuardConfig, app_origins, local_hosts, new_token
from backend.api.deps import files_in_use_response, noticed_http_error, os_error_response
from backend.core import parent_watch, project_folders
from backend.core.audio import probe_duration_s
from backend.core.damaged import ProblemLog
from backend.core.data_lock import DataFolderLock, DataFolderUnusable
from backend.core.jobs import JobBook, JobOptions, OptionsError, Resolver
from backend.core.notices import (
    KEY_FOR_OTHER_ADDRESS,
    RUN_GPU_UNCHECKED,
    RUN_GPU_UNCHECKED_LINUX,
    SAVED_KEY_UNREADABLE,
    notice_lines,
    noticed,
    notices_of,
)
from backend.core.pipeline import Ports, Settings
from backend.core.playlists import PlaylistStore
from backend.core.power import COUNTDOWN_S, PowerExecutor, system_power
from backend.core.process_guard import stop_children_on_signals
from backend.core.projects import ProjectStore
from backend.core.queue_runner import Probe, QueueRunner
from backend.core.queue_store import open_queue
from backend.core.render import BurnBook
from backend.core.term_lists import LibraryUnreadable, TermLibrary, read_choice
from backend.engines.paths import clear_abandoned_work
from backend.manager.active import Compute, compute_for
from backend.manager.context import ManagerContext, build_context
from backend.manager.detect import Detector, real_detector
from backend.manager.platforms import check_platform
from backend.manager.profiles import QWEN3_8B
from backend.manager.secrets import SecretError, default_secret_store, read_llm_key
from backend.manager.settings import LlmSource, load_settings
from backend.manager.storage import StorageError, default_user_data, set_aside_unreadable_config

log = logging.getLogger(__name__)

GRACEFUL_SHUTDOWN_S = 5


@dataclass(frozen=True, slots=True)
class AppConfig:
    user_data: Path
    guard: GuardConfig
    resolver: Resolver
    on_ready: Callable[[], None] | None = None
    manager: ManagerContext | None = field(default=None)
    projects_dir: Path | None = None
    power: PowerExecutor | None = None
    """What sleeps or shuts the machine down. None does nothing, so a test cannot stop the host."""
    countdown_s: float = COUNTDOWN_S
    probe: Probe = probe_duration_s
    detector: Detector | None = None
    """Names the language of a video for the import window. None runs Whisper."""


def _configured_llm(user_data: Path) -> tuple[str, str | None, str]:
    """The LLM source from the settings page, for a job that did not name one itself."""
    source = load_settings(user_data).llm
    if source.source is LlmSource.OLLAMA:
        return f"{source.ollama_url}/v1", source.ollama_model, ""
    if source.source is LlmSource.CLOUD:
        try:
            saved = read_llm_key(default_secret_store(user_data), source)
        except SecretError as exc:
            unreadable = SAVED_KEY_UNREADABLE(error=str(exc))
            raise noticed(OptionsError, unreadable) from exc
        if saved and saved.address != source.cloud_url:
            raise noticed(OptionsError, KEY_FOR_OTHER_ADDRESS(url=source.cloud_url))
        return source.cloud_url, source.cloud_model, saved.key.strip() if saved else ""
    return QWEN3_8B, None, ""


def default_resolver(user_data: Path) -> Resolver:
    """Turn options into settings and ports with the real engines. `backend.manager.resolve` is
    imported on first use because it loads onnxruntime, which takes seconds the service should not
    spend before it says READY."""

    def resolve_options(options: JobOptions, folder: Path) -> tuple[Settings, Ports]:
        from backend.manager import resolve as r

        llm, llm_model, llm_key = options.llm, options.llm_model, ""
        if options.llm == QWEN3_8B and options.llm_model is None:
            llm, llm_model, llm_key = _configured_llm(user_data)
        compute = Compute(True) if options.cpu else compute_for(user_data)
        try:
            terms = options.terms if options.terms is not None else read_choice(folder)
            glossary = TermLibrary(user_data).entries_for(terms, options.target_lang)
        except LibraryUnreadable as exc:
            raise OptionsError(str(exc)) from exc
        request = r.Request(
            engine=options.engine,
            cpu=compute.cpu,
            llm=llm,
            llm_model=llm_model,
            llm_key=llm_key,
            user_data=user_data,
            glossary=glossary,
            summary_en=options.summary_en,
            batch_size=options.batch_size,
            target_lang=options.target_lang,
            source_lang=options.source_lang,
            keep_script=options.keep_script,
        )
        try:
            settings, ports = r.resolve(request, folder)
        except (r.SettingsError, ValueError) as exc:
            raise OptionsError(str(exc)) from exc
        if compute.unchecked_gpu:
            unchecked = (
                RUN_GPU_UNCHECKED_LINUX if sys.platform.startswith("linux") else RUN_GPU_UNCHECKED
            )
            ports = replace(ports, warnings=(unchecked(),))
        return settings, ports

    return resolve_options


def create_app(config: AppConfig) -> FastAPI:
    """The service on `config.user_data`, which it holds until it stops. Raises `DataFolderInUse`
    before it touches anything there when another service holds the folder, and
    `DataFolderUnusable` or `StorageError` when the folder cannot be used."""
    held = DataFolderLock.acquire(config.user_data)
    clear_abandoned_work()
    problems = ProblemLog(config.user_data)
    jobs_book = JobBook()
    projects_store = ProjectStore(config.projects_dir or config.user_data / "projects", problems)
    queue_store = open_queue(config.user_data / "queue.db", problems)
    playlists_store = PlaylistStore(config.user_data, problems)
    # Before `recover`, which finishes these deletions and then no longer says which they were.
    rows_stay: set[str] = set()
    for pid in project_folders.being_deleted(projects_store.root):
        problems.forget(projects_store.root / pid)
        try:
            playlists_store.forget(pid)
        except OSError:
            log.warning("the playlists still list the deleted %s as missing", pid, exc_info=True)
        try:
            queue_store.drop_project(pid)
        except sqlite3.Error:
            log.warning("the batch rows of the deleted %s stay", pid, exc_info=True)
            rows_stay.add(pid)
    for stuck in project_folders.recover(projects_store.root, frozenset(rows_stay)):
        problems.add(*notices_of(stuck))
    for pid in projects_store.settle_interrupted_runs():
        log.warning("project %s: a run was cut off, its steps wait to be taken up again", pid)
    set_aside_unreadable_config(config.user_data, problems)
    burns = BurnBook(config.user_data / "unfinished-burns")
    runner = QueueRunner(
        queue_store,
        projects_store,
        jobs_book,
        config.resolver,
        executor=config.power,
        countdown_s=config.countdown_s,
        probe=config.probe,
        on_done=playlists_store.finished,
        on_problem=problems.add,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        runner.start()
        if config.on_ready:
            config.on_ready()
        yield
        await asyncio.to_thread(runner.stop)
        await asyncio.to_thread(burns.shutdown)
        await asyncio.to_thread(jobs_book.shutdown)
        queue_store.close()
        held.release()

    app = FastAPI(
        title="video-subtitle-translator",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_exception_handler(OSError, os_error_response)
    app.add_exception_handler(sqlite3.Error, os_error_response)
    app.add_exception_handler(project_folders.FilesInUse, files_in_use_response)
    app.add_exception_handler(StarletteHTTPException, noticed_http_error)
    app.state.manager = config.manager or build_context(config.user_data)
    app.state.detector = config.detector or real_detector(app.state.manager, config.user_data)
    app.state.projects = projects_store
    app.state.burns = burns
    app.state.user_data = config.user_data
    app.state.probe = config.probe
    app.state.problems = problems
    app.state.jobs = jobs_book
    app.state.queue = runner
    app.state.playlists = playlists_store
    app.state.resolver = config.resolver
    for module in (
        deletion,
        downloads,
        models,
        runtimes,
        inventory,
        profile,
        settings,
        projects,
        player,
        playlists,
        jobs,
        redo_range,
        queue,
        languages,
        term_lists,
        problems_api,
    ):
        app.include_router(module.router)

    @app.get("/api/health")
    def health() -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        return {"status": "ok"}

    app.add_middleware(Guard, config=config.guard)
    return app


def serve(user_data: Path, projects_dir: Path | None, extra_origins: Sequence[str]) -> None:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    port: int = listener.getsockname()[1]
    token = new_token()
    guard = GuardConfig(token, local_hosts(port), app_origins() | frozenset(extra_origins))

    def ready() -> None:
        print(f"READY port={port} token={token}", flush=True)

    app = create_app(
        AppConfig(
            user_data,
            guard,
            default_resolver(user_data),
            ready,
            projects_dir=projects_dir,
            power=system_power,
        )
    )
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S)
    )
    watched = parent_watch.parent_pid(os.environ)
    if watched is not None:
        parent_watch.watch(watched, lambda: setattr(server, "should_exit", True))
    server.run(sockets=[listener])


def _refuse(why: Exception) -> int:
    """Say on stderr, for a person and for the window, why the service does not start."""
    for line in notice_lines(notices_of(why)):
        print(line, file=sys.stderr)
    print(f"error: {why}", file=sys.stderr)
    return 2


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m backend.main",
        description="Serve the local API on 127.0.0.1 and print READY port=<n> token=<t>.",
    )
    parser.add_argument(
        "--user-data",
        type=Path,
        metavar="DIR",
        help="folder for projects, runtimes and models "
        "(default: $VST_USER_DATA, else %%LOCALAPPDATA%%/video-subtitle-translator on Windows, "
        "~/Library/Application Support/video-subtitle-translator on a Mac "
        "or ~/.local/share/video-subtitle-translator on Linux)",
    )
    parser.add_argument(
        "--projects",
        type=Path,
        metavar="DIR",
        help="folder for project folders (default: projects inside the user data folder)",
    )
    parser.add_argument(
        "--origin",
        action="append",
        default=[],
        metavar="ORIGIN",
        help="one more page origin allowed to call the service, such as a dev server",
    )
    args = parser.parse_args(argv)
    unsupported = check_platform()
    if unsupported:
        return _refuse(unsupported)
    stop_children_on_signals()
    try:
        serve(args.user_data or default_user_data(), args.projects, args.origin)
    except (DataFolderUnusable, StorageError) as exc:
        return _refuse(exc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
