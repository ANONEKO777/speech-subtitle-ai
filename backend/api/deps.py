from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any, cast

from fastapi import Depends, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.core.notices import Notice, Template, noticed, notices_of, to_json
from backend.manager.context import ManagerContext
from backend.manager.download import JobStatus, is_locked, os_error_said
from backend.manager.maintain import Refused


def get_context(request: Request) -> ManagerContext:
    return request.app.state.manager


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


def locked_path_response(_: Request, exc: Exception) -> JSONResponse:
    """The one mapping for a file that is read-only or that another program holds: a readable 409
    naming the path. Any route that touches files gets it. Other OS errors stay a server error."""
    if not (isinstance(exc, OSError) and is_locked(exc)):
        raise exc
    text, found = os_error_said(exc)
    body = {"detail": {"message": text}, "notices": to_json(found)}
    return JSONResponse(body, status_code=409)
