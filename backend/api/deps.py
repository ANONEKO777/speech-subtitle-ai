from __future__ import annotations

import errno
import functools
import logging
import sqlite3
from dataclasses import asdict, replace
from typing import Annotated, Any, cast

from fastapi import Depends, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.core import notices
from backend.core.notices import Notice, Template, noticed, notices_of, to_json
from backend.manager.context import ManagerContext
from backend.manager.download import JobStatus, is_locked, os_error_said
from backend.manager.maintain import Refused

log = logging.getLogger(__name__)


def get_context(request: Request) -> ManagerContext:
    """The manager for one request. The hardware is probed at most once in it, so one answer of
    nvidia-smi decides every part of the reply."""
    shared: ManagerContext = request.app.state.manager
    return replace(shared, detect_hardware=functools.cache(shared.detect_hardware))


Context = Annotated[ManagerContext, Depends(get_context)]


def job_json(status: JobStatus) -> dict[str, Any]:
    return asdict(status)


def unknown(kind: str, asset_id: str) -> HTTPException:
    return HTTPException(404, f"unknown {kind} {asset_id!r}")


def pipeline_busy(request: Request) -> bool:
    """Whether a pipeline job is running, so models and runtimes must not change under it."""
    jobs = getattr(request.app.state, "jobs", None)
    return jobs is not None and jobs.busy()


def refuse_while_busy(request: Request, busy: Template) -> None:
    """`busy` says what waits for the job, as `BUSY_REPAIR` does."""
    if pipeline_busy(request):
        raise refused(409, busy())


def refused(status: int, notice: Notice, *quoted: Notice) -> HTTPException:
    """A refusal whose `detail` is the notice's English sentence, which may quote the sentences in
    `quoted`. `noticed_http_error` sends the notices beside it."""
    made = HTTPException(status, notice.message)
    link: BaseException = made
    for one in (notice, *quoted):
        link.__cause__ = noticed(ValueError, one)
        link = link.__cause__
    return made


def refusal(exc: Refused) -> HTTPException:
    detail = {
        "message": str(exc),
        "blockers": list(exc.blockers),
        "blockers_notices": to_json(exc.blockers_notices),
        "can_force": exc.status == 409,
    }
    return HTTPException(exc.status, detail)


async def noticed_http_error(request: Request, exc: Exception) -> Response:
    """The one place an HTTP refusal gets its notices: a route raises `HTTPException ... from
    exc`, and the notices of `exc` go beside `detail`, which stays as it was."""
    assert isinstance(exc, StarletteHTTPException)
    detail: object = exc.detail
    if isinstance(detail, dict):
        detail = cast("dict[str, object]", detail).get("message")
    notices = notices_of(exc.__cause__, str(detail))
    if not notices:
        return await http_exception_handler(request, exc)
    body = {"detail": exc.detail, "notices": to_json(notices)}
    return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)


_WINDOWS_DISK_FULL = frozenset({39, 112})
_SQLITE_FULL = "SQLITE_FULL"


def _is_disk_full(exc: Exception) -> bool:
    if isinstance(exc, sqlite3.Error):
        return getattr(exc, "sqlite_errorname", None) == _SQLITE_FULL
    return isinstance(exc, OSError) and (
        exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) in _WINDOWS_DISK_FULL
    )


def files_in_use_response(_: Request, exc: Exception) -> JSONResponse:
    """A request that could not move a project folder, such as a save while a swap that stopped
    cannot be set aside. 409 with the notice that names the folder."""
    return _said_response(409, str(exc), notices_of(exc))


def os_error_response(_: Request, exc: Exception) -> JSONResponse:
    """The one mapping for a file, system or database operation that failed in any route. A file
    that is read-only or that another program holds is a 409 that names the path, a full disk is a
    507 and anything else is a 500. Each has a body the window can read: an error with no handler
    is answered outside the CORS layer, and the window then says that it cannot reach the
    service."""
    if isinstance(exc, OSError) and is_locked(exc):
        text, found = os_error_said(exc)
        return _said_response(409, text, found)
    log.error("a request failed on the system", exc_info=exc)
    sentence = notices.SERVICE_DISK_FULL if _is_disk_full(exc) else notices.SERVICE_SYSTEM_FAILED
    said = sentence(error=str(exc))
    return _said_response(507 if _is_disk_full(exc) else 500, said.message, (said,))


def _said_response(status: int, text: str, found: tuple[Notice, ...]) -> JSONResponse:
    body = {"detail": {"message": text}, "notices": to_json(found)}
    return JSONResponse(body, status_code=status)
