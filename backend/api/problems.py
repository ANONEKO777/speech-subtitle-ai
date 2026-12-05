"""What went wrong with the data folder at a start, for the window to say until dismissed."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from backend.core.damaged import ProblemLog
from backend.core.notices import to_json

router = APIRouter()


def _log(request: Request) -> ProblemLog:
    return request.app.state.problems


def _view(log: ProblemLog) -> dict[str, Any]:
    return {
        "problems": [
            {"message": problem[0].message, "message_notices": to_json(problem)}
            for problem in log.all()
        ]
    }


@router.get("/api/problems")
def get_problems(request: Request) -> dict[str, Any]:
    return _view(_log(request))


@router.post("/api/problems/dismiss")
def dismiss_problems(request: Request) -> dict[str, Any]:
    log = _log(request)
    log.dismiss()
    return _view(log)
