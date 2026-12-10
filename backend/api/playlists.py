"""Playlists: create, rename, delete, fill, order, and remember the video last opened from one."""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from backend.api.projects import store_of
from backend.api.queue import playlists_of, queue_of
from backend.core import project_folders
from backend.core.notices import UNKNOWN_PROJECT, noticed
from backend.core.playlists import NAME_LIMIT, NameTaken, Playlist, UnknownPlaylist, to_json
from backend.core.projects import UnknownProject

router = APIRouter(prefix="/api/playlists", tags=["playlists"])


def _name(text: str) -> str:
    text.encode("utf-8")
    if not text.strip():
        raise ValueError("a playlist needs a name")
    return text.strip()


Name = Annotated[str, Field(max_length=NAME_LIMIT), AfterValidator(_name)]


class NameBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name


class EntryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1)


class OrderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_ids: list[str]


@contextmanager
def _refusals() -> Generator[None]:
    try:
        yield
    except UnknownPlaylist as exc:
        raise HTTPException(404, str(exc)) from exc
    except NameTaken as exc:
        raise HTTPException(409, str(exc)) from exc


def _answer(change: Callable[[], Playlist]) -> dict[str, Any]:
    with _refusals():
        return to_json(change())


@router.get("")
def list_playlists(request: Request) -> dict[str, Any]:
    """Every list in the order they were made, each with its videos in their order. An entry names
    its video by project id; the library says whether that video can still be played."""
    return {"playlists": [to_json(p) for p in playlists_of(request).all()]}


@router.post("", status_code=201)
def create_playlist(body: NameBody, request: Request) -> dict[str, Any]:
    return _answer(lambda: playlists_of(request).create(body.name))


@router.patch("/{list_id}")
def rename_playlist(list_id: str, body: NameBody, request: Request) -> dict[str, Any]:
    return _answer(lambda: playlists_of(request).rename(list_id, body.name))


@router.delete("/{list_id}")
def delete_playlist(list_id: str, request: Request) -> dict[str, bool]:
    """The videos stay in the library."""
    with _refusals():
        playlists_of(request).delete(list_id)
    return {"ok": True}


@router.post("/{list_id}/entries")
def add_entry(list_id: str, body: EntryBody, request: Request) -> dict[str, Any]:
    """Put a library video at the end of the list. One the list holds stays where it is."""
    store = store_of(request)
    # Under the lock a deletion holds, so a video deleted meanwhile is not put in the list.
    with project_folders.LOCK:
        try:
            video = store.info(body.project_id).project.video_path
        except UnknownProject:
            said = UNKNOWN_PROJECT(id=repr(body.project_id))
            raise HTTPException(404, said.message) from noticed(ValueError, said)
        answer = _answer(lambda: playlists_of(request).add(list_id, body.project_id, video))
    queue_of(request).settle_playlist(list_id, body.project_id)
    return answer


@router.delete("/{list_id}/entries/{project_id}")
def remove_entry(list_id: str, project_id: str, request: Request) -> dict[str, Any]:
    answer = _answer(lambda: playlists_of(request).remove(list_id, project_id))
    queue_of(request).settle_playlist(list_id, project_id)
    return answer


@router.put("/{list_id}/order")
def reorder(list_id: str, body: OrderBody, request: Request) -> dict[str, Any]:
    """The listed videos first, in this order; any the request does not name follow in theirs."""
    return _answer(lambda: playlists_of(request).reorder(list_id, body.project_ids))


@router.put("/{list_id}/last")
def opened(list_id: str, body: EntryBody, request: Request) -> dict[str, Any]:
    """Remember the video opened from the list, so that continuing the list opens it again."""
    return _answer(lambda: playlists_of(request).played(list_id, body.project_id))
