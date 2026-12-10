from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from test_api import Client, open_client
from test_queue import QueueRig, add, make_app, video, wait_for

from backend.core import playlists as playlists_module
from backend.core.damaged import ProblemLog
from backend.core.playlists import (
    PLAYLISTS_FILE,
    Entry,
    NameTaken,
    PlaylistStore,
    UnknownPlaylist,
)


@pytest.fixture
def rig() -> QueueRig:  # pyright: ignore[reportIncompatibleVariableOverride]
    return QueueRig()


@pytest.fixture
def client(tmp_path: Path, rig: QueueRig) -> Generator[Client]:
    with open_client(make_app(tmp_path, rig, None)) as c:
        yield c


def store(tmp_path: Path) -> PlaylistStore:
    return PlaylistStore(tmp_path, ProblemLog(tmp_path))


def ids(store: PlaylistStore, list_id: str) -> list[str]:
    return [e.project_id for e in store.get(list_id).entries]


def test_lists_hold_ordered_videos_and_survive_a_new_start(tmp_path: Path) -> None:
    s = store(tmp_path)
    talks = s.create("  Game dev talks ")
    kirby = s.create("Kirby")
    for pid in ("a", "b", "c"):
        s.add(talks.id, pid, f"D:/{pid}.mp4")
    s.add(talks.id, "a", "D:/a.mp4")
    s.add(kirby.id, "b", "D:/b.mp4")
    s.reorder(talks.id, ["c", "a"])
    s.played(talks.id, "a")
    again = store(tmp_path)
    assert [p.name for p in again.all()] == ["Game dev talks", "Kirby"]
    assert ids(again, talks.id) == ["c", "a", "b"]
    assert ids(again, kirby.id) == ["b"]
    assert again.get(talks.id).last == "a"


def test_an_order_naming_unknown_videos_or_leaving_some_out_loses_none(tmp_path: Path) -> None:
    s = store(tmp_path)
    one = s.create("one")
    for pid in ("a", "b", "c", "d"):
        s.add(one.id, pid, pid)
    assert [e.project_id for e in s.reorder(one.id, ["d", "x", "b", "d"]).entries] == [
        "d",
        "b",
        "a",
        "c",
    ]


def test_names_are_unique_whatever_the_case_and_a_list_keeps_its_own(tmp_path: Path) -> None:
    s = store(tmp_path)
    kirby = s.create("Kirby")
    other = s.create("other")
    with pytest.raises(NameTaken):
        s.create(" kirby")
    with pytest.raises(NameTaken):
        s.rename(other.id, "KIRBY")
    assert s.rename(kirby.id, "kirby").name == "kirby"


def test_deleting_a_list_keeps_the_others_and_unknown_lists_are_refused(tmp_path: Path) -> None:
    s = store(tmp_path)
    one, two = s.create("one"), s.create("two")
    s.add(two.id, "a", "a")
    s.delete(one.id)
    assert [p.id for p in s.all()] == [two.id]
    for change in (
        lambda: s.delete(one.id),
        lambda: s.add(one.id, "a", "a"),
        lambda: s.played(one.id, "a"),
    ):
        with pytest.raises(UnknownPlaylist):
            change()


def test_last_names_only_a_video_of_the_list_and_goes_with_it(tmp_path: Path) -> None:
    s = store(tmp_path)
    one = s.create("one")
    s.add(one.id, "a", "a")
    assert s.played(one.id, "elsewhere").last is None
    assert s.played(one.id, "a").last == "a"
    assert s.remove(one.id, "a").last is None


def test_a_deleted_video_leaves_every_list(tmp_path: Path) -> None:
    s = store(tmp_path)
    one, two = s.create("one"), s.create("two")
    for list_id in (one.id, two.id):
        s.add(list_id, "a", "a")
        s.add(list_id, "b", "b")
        s.played(list_id, "a")
    s.forget("a")
    assert ids(s, one.id) == ids(s, two.id) == ["b"]
    assert s.get(one.id).last is None


def test_videos_the_queue_finishes_out_of_order_stand_in_the_order_they_were_added(
    tmp_path: Path,
) -> None:
    s = store(tmp_path)
    one = s.create("one")
    s.add(one.id, "by-hand", "h")
    for pid, queued in (("c", 3), ("a", 1), ("b", 2), ("a", 1)):
        s.finished(one.id, Entry(pid, pid, queued))
    assert ids(s, one.id) == ["by-hand", "a", "b", "c"]
    s.finished("gone", Entry("d", "d", 4))


def test_a_video_the_queue_finishes_late_stands_after_those_a_hand_reorder_placed(
    tmp_path: Path,
) -> None:
    s = store(tmp_path)
    one = s.create("one")
    s.finished(one.id, Entry("b", "b", 2))
    s.finished(one.id, Entry("c", "c", 3))
    s.reorder(one.id, ["c", "b"])
    s.finished(one.id, Entry("a", "a", 1))
    assert ids(s, one.id) == ["c", "b", "a"]
    s.finished(one.id, Entry("e", "e", 5))
    s.finished(one.id, Entry("d", "d", 4))
    assert ids(store(tmp_path), one.id) == ["c", "b", "a", "d", "e"]


def test_a_damaged_file_is_set_aside_said_and_the_lists_start_empty(tmp_path: Path) -> None:
    path = tmp_path / PLAYLISTS_FILE
    for damage in ('{"playlists": [{"id": 1}]}', "not json", '{"playlists": null}'):
        path.write_text(damage, encoding="utf-8")
        problems = ProblemLog(tmp_path)
        s = PlaylistStore(tmp_path, problems)
        assert s.all() == ()
        assert not path.exists()
        assert any(p[0].code == "playlists.setAside" for p in problems.all())
    kept = sorted(
        p.read_text(encoding="utf-8") for p in tmp_path.glob(f"{PLAYLISTS_FILE}.damaged-*")
    )
    assert len(kept) == 3
    s.create("fresh")
    assert [p["name"] for p in json.loads(path.read_text("utf-8"))["playlists"]] == ["fresh"]


def names(client: Client) -> dict[str, list[str]]:
    lists = client.get("/api/playlists").json()["playlists"]
    return {p["name"]: [Path(e["video_path"]).stem for e in p["entries"]] for p in lists}


def create(client: Client, name: str) -> dict[str, Any]:
    made = client.post("/api/playlists", json={"name": name})
    assert made.status_code == 201, made.text
    return made.json()


def test_the_queue_puts_finished_videos_in_the_chosen_list_in_the_order_they_were_added(
    client: Client, tmp_path: Path
) -> None:
    talks = create(client, "talks")
    client.post("/api/queue/pause")
    added = add(
        client, *(video(tmp_path, n) for n in ("one", "bad", "two", "three")), playlist=talks["id"]
    )
    assert {i["playlist"] for i in added["added"]} == {talks["id"]}
    last = next(i["id"] for i in added["added"] if Path(i["video_path"]).stem == "three")
    client.put("/api/queue/order", json={"ids": [last]})
    client.post("/api/queue/resume")
    wait_for(client, {"one": "done", "bad": "failed", "two": "done", "three": "done"})
    assert names(client) == {"talks": ["one", "two", "three"]}


def test_a_queue_add_naming_no_list_or_an_unknown_one(client: Client, tmp_path: Path) -> None:
    refused = client.post(
        "/api/queue/items",
        json={"items": [{"path": str(video(tmp_path, "x"))}], "playlist": "nope"},
    )
    assert refused.status_code == 404
    assert refused.json()["notices"][0]["code"] == "playlists.unknown"
    assert client.get("/api/queue").json()["items"] == []
    create(client, "talks")
    add(client, video(tmp_path, "free"))
    wait_for(client, {"free": "done"})
    assert names(client) == {"talks": []}


def test_the_routes_edit_lists_and_refuse_what_they_cannot_do(
    client: Client, tmp_path: Path
) -> None:
    add(client, video(tmp_path, "a"), video(tmp_path, "b"))
    wait_for(client, {"a": "done", "b": "done"})
    pid = {
        Path(i["video_path"]).stem: i["project_id"]
        for i in client.get("/api/queue").json()["items"]
    }
    one = create(client, "one")
    assert client.post("/api/playlists", json={"name": " ONE "}).status_code == 409
    assert client.post("/api/playlists", json={"name": "  "}).status_code == 422
    assert client.post("/api/playlists", json={"name": "x" * 101}).status_code == 422
    base = f"/api/playlists/{one['id']}"
    for name in ("b", "a"):
        reply = client.post(f"{base}/entries", json={"project_id": pid[name]})
        assert reply.status_code == 200, reply.text
    assert client.post(f"{base}/entries", json={"project_id": "nope"}).status_code == 404
    assert client.put(f"{base}/order", json={"project_ids": [pid["a"]]}).status_code == 200
    assert client.put(f"{base}/last", json={"project_id": pid["b"]}).json()["last"] == pid["b"]
    assert client.patch(base, json={"name": "renamed"}).json()["name"] == "renamed"
    assert names(client) == {"renamed": ["a", "b"]}
    assert (
        client.delete(f"{base}/entries/{pid['a']}").json()["entries"][0]["project_id"] == pid["b"]
    )
    assert client.delete(base).status_code == 200
    assert client.delete(base).status_code == 404
    assert client.patch(base, json={"name": "x"}).status_code == 404
    assert names(client) == {}
    assert len(client.get("/api/projects").json()["projects"]) == 2


def test_deleting_a_video_from_the_library_takes_it_out_of_every_list(
    client: Client, tmp_path: Path
) -> None:
    add(client, video(tmp_path, "a"), video(tmp_path, "b"))
    wait_for(client, {"a": "done", "b": "done"})
    client.delete("/api/queue/finished")
    pid = {
        Path(p["video_path"]).stem: p["id"] for p in client.get("/api/projects").json()["projects"]
    }
    for name in ("one", "two"):
        made = create(client, name)
        for video_name in ("a", "b"):
            client.post(
                f"/api/playlists/{made['id']}/entries", json={"project_id": pid[video_name]}
            )
    token = client.get(f"/api/projects/{pid['a']}/deletion").json()["token"]
    assert client.delete(f"/api/projects/{pid['a']}", params={"seen": token}).status_code == 200
    assert names(client) == {"one": ["b"], "two": ["b"]}
    one = client.get("/api/playlists").json()["playlists"][0]["id"]
    again = client.post(f"/api/playlists/{one}/entries", json={"project_id": pid["a"]})
    assert again.status_code == 404
    assert names(client) == {"one": ["b"], "two": ["b"]}


def test_a_list_that_cannot_be_written_is_said_and_the_video_joins_it_at_the_next_start(
    tmp_path: Path, rig: QueueRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = playlists_module.write_text_file

    def full_disk(path: Path, text: str) -> None:
        raise OSError("disk full")

    with open_client(make_app(tmp_path, rig, None)) as c:
        talks = create(c, "talks")
        monkeypatch.setattr(playlists_module, "write_text_file", full_disk)
        add(c, video(tmp_path, "one"), playlist=talks["id"])
        wait_for(c, {"one": "done"})
        assert names(c) == {"talks": []}
        [problem] = c.get("/api/problems").json()["problems"]
        assert problem["message_notices"][0]["code"] == "playlists.notJoined"
        assert "disk full" in problem["message"]
        waiting = c.get("/api/queue").json()["items"]
        assert [i["playlist"] for i in waiting] == [talks["id"]]
        monkeypatch.setattr(playlists_module, "write_text_file", real)
    with open_client(make_app(tmp_path, rig, None)) as c:
        assert names(c) == {"talks": ["one"]}
        assert [i["playlist"] for i in c.get("/api/queue").json()["items"]] == [None]
    with open_client(make_app(tmp_path, rig, None)) as c:
        c.delete(
            f"/api/playlists/{talks['id']}/entries/{c.get('/api/projects').json()['projects'][0]['id']}"
        )
        assert names(c) == {"talks": []}
    with open_client(make_app(tmp_path, rig, None)) as c:
        assert names(c) == {"talks": []}


def test_clearing_finished_items_keeps_one_that_still_owes_its_video_to_an_unwritable_list(
    tmp_path: Path, rig: QueueRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = playlists_module.write_text_file

    def full_disk(path: Path, text: str) -> None:
        raise OSError("disk full")

    with open_client(make_app(tmp_path, rig, None)) as c:
        talks = create(c, "talks")
        monkeypatch.setattr(playlists_module, "write_text_file", full_disk)
        add(c, video(tmp_path, "one"), playlist=talks["id"])
        wait_for(c, {"one": "done"})
        [stays] = [i["id"] for i in c.get("/api/queue").json()["items"]]
        for _ in range(3):
            cleared = c.delete("/api/queue/finished").json()
            assert (cleared["removed"], cleared["kept"]) == ([], [stays])
        assert [i["playlist"] for i in c.get("/api/queue").json()["items"]] == [talks["id"]]
        assert len(c.get("/api/problems").json()["problems"]) == 1
        monkeypatch.setattr(playlists_module, "write_text_file", real)
        cleared = c.delete("/api/queue/finished").json()
        assert (cleared["removed"], cleared["kept"]) == ([stays], [])
        assert names(c) == {"talks": ["one"]}
        assert c.get("/api/queue").json()["items"] == []


def test_a_video_taken_out_of_a_list_by_hand_is_not_put_back_by_the_next_start(
    tmp_path: Path, rig: QueueRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = playlists_module.write_text_file

    def full_disk(path: Path, text: str) -> None:
        raise OSError("disk full")

    with open_client(make_app(tmp_path, rig, None)) as c:
        talks = create(c, "talks")
        monkeypatch.setattr(playlists_module, "write_text_file", full_disk)
        add(c, video(tmp_path, "one"), playlist=talks["id"])
        wait_for(c, {"one": "done"})
        monkeypatch.setattr(playlists_module, "write_text_file", real)
        pid = c.get("/api/projects").json()["projects"][0]["id"]
        assert c.post(f"/api/playlists/{talks['id']}/entries", json={"project_id": pid}).is_success
        assert c.delete(f"/api/playlists/{talks['id']}/entries/{pid}").is_success
        assert [i["playlist"] for i in c.get("/api/queue").json()["items"]] == [None]
    with open_client(make_app(tmp_path, rig, None)) as c:
        assert names(c) == {"talks": []}
