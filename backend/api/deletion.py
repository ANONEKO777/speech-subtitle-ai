"""Deleting a video from the library (`core/deletion.py`)."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from backend.api.projects import jobs_of, store_of
from backend.api.queue import playlists_of, queue_of
from backend.core.deletion import Library, Refused
from backend.core.notices import UNKNOWN_PROJECT, noticed, notices_of, to_json
from backend.core.projects import UnknownProject

router = APIRouter(prefix="/api/projects", tags=["deletion"])


def _library(request: Request) -> Library:
    return Library(
        store_of(request),
        jobs_of(request),
        queue_of(request),
        request.app.state.burns,
        request.app.state.problems,
        playlists_of(request),
    )


@contextmanager
def _refusals(pid: str) -> Generator[None]:
    try:
        yield
    except UnknownProject:
        said = UNKNOWN_PROJECT(id=repr(pid))
        raise HTTPException(404, said.message) from noticed(ValueError, said)
    except Refused as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/{pid}/deletion")
def ask_deletion(pid: str, request: Request) -> dict[str, Any]:
    """What deleting the video would lose and what it would leave, with the `token` that the
    deletion must give back. Nothing is changed."""
    with _refusals(pid):
        found = _library(request).ask(pid)
    return {**asdict(found), "token": found.token}


@router.delete("/{pid}")
def delete_project(pid: str, seen: str, request: Request) -> dict[str, Any]:
    """Delete what the app keeps for the video. `seen` is the `token` of the answer the person
    confirmed. `unfinished` is null when everything is gone, else why some of it is removed at the
    next start."""
    with _refusals(pid):
        stuck = _library(request).delete(pid, seen)
    left = None
    if stuck is not None:
        left = {"error": str(stuck), "error_notices": to_json(notices_of(stuck))}
    return {"unfinished": left}
