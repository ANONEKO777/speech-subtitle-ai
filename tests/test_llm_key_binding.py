"""The saved cloud key is bound to the address it was entered for and is released to that address
only, whatever was saved in between. Every key here is invented."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from manage_support import FakeServer, Rig

from backend import main as app_main
from backend.core.jobs import OptionsError
from backend.core.notices import notices_of
from backend.manager.secrets import LLM_KEY, SecretStore, read_llm_key

KEY = "good-key"
OTHER_KEY = "sk-INVENTED-for-the-other-address"


@pytest.fixture
def other_server() -> Iterator[FakeServer]:
    server = FakeServer()
    yield server
    server.close()


def put(rig: Rig, source: str, url: str, key: str | None = None) -> Any:
    llm: dict[str, Any] = {
        "source": source,
        "cloud_url": url,
        "cloud_model": "gpt-x",
        "ollama_model": "m",
        "cloud_consent": True,
    }
    if key is not None:
        llm["api_key"] = key
    return rig.client.put("/api/settings", json={"llm": llm})


def probe(rig: Rig, url: str) -> dict[str, Any]:
    llm = {"source": "cloud", "cloud_url": url, "cloud_model": "gpt-x"}
    return rig.client.post("/api/llm/test", json={"llm": llm}).json()


def job_llm(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str | None, str]:
    """What a job started now would send, and where."""

    def the_store(_data: Path) -> SecretStore:
        return rig.secrets

    monkeypatch.setattr(app_main, "default_secret_store", the_store)
    return app_main._configured_llm(rig.data)  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize("between", ["builtin", "ollama"])
def test_a_save_of_another_source_does_not_move_the_key_to_the_address_it_carried(
    rig: Rig, fake_server: FakeServer, other_server: FakeServer, between: str
) -> None:
    mine, theirs = f"{fake_server.url}/v1", f"{other_server.url}/v1"
    assert put(rig, "cloud", mine, KEY).status_code == 200

    assert put(rig, between, theirs).status_code == 200
    back = put(rig, "cloud", theirs)
    tried = probe(rig, theirs)

    assert back.status_code == 422, back.text
    assert back.json()["notices"][0]["code"] == "settings.keyForNewAddress"
    assert tried["ok"] is False and other_server.auth in ([], [None])
    assert rig.client.get("/api/settings").json()["llm"]["source"] == between


def test_the_key_still_works_for_its_own_address_after_another_source_was_saved(
    rig: Rig, fake_server: FakeServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = f"{fake_server.url}/v1"
    put(rig, "cloud", mine, KEY)
    put(rig, "builtin", "https://elsewhere.invalid/v1")

    back = put(rig, "cloud", mine)

    assert back.status_code == 200, back.text
    assert probe(rig, mine)["ok"] is True
    assert job_llm(rig, monkeypatch) == (mine, "gpt-x", KEY)


def test_the_connection_test_sends_no_saved_key_while_the_consent_is_withdrawn(
    rig: Rig, fake_server: FakeServer
) -> None:
    mine = f"{fake_server.url}/v1"
    put(rig, "cloud", mine, KEY)
    withdrawn = {"source": "builtin", "cloud_url": mine, "cloud_model": "gpt-x"}
    assert rig.client.put("/api/settings", json={"llm": withdrawn}).status_code == 200

    assert probe(rig, mine)["ok"] is False
    assert fake_server.auth in ([], [None])


def test_the_settings_say_which_address_the_key_is_for_and_never_the_key(rig: Rig) -> None:
    put(rig, "cloud", "https://mine.invalid/v1", OTHER_KEY)
    put(rig, "builtin", "https://elsewhere.invalid/v1")

    reply = rig.client.get("/api/settings")

    assert reply.json()["llm"]["api_key_address"] == "https://mine.invalid/v1"
    assert reply.json()["llm"]["api_key_set"] is True
    assert OTHER_KEY not in reply.text


def test_a_key_written_before_a_failed_save_of_the_address_is_not_sent_to_the_old_one(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(rig, "cloud", "https://a.invalid/v1", "sk-INVENTED-for-a")

    def locked(_settings: object) -> None:
        raise PermissionError(13, "locked", str(rig.data / "settings.json"))

    monkeypatch.setattr(rig.ctx.settings, "save", locked)
    failed = put(rig, "cloud", "https://b.invalid/v1", OTHER_KEY)
    assert failed.status_code >= 400

    with pytest.raises(OptionsError) as refused:
        job_llm(rig, monkeypatch)

    assert notices_of(refused.value)[0].code == "refuse.keyForOtherAddress"
    assert "https://a.invalid/v1" in str(refused.value)
    assert OTHER_KEY not in str(refused.value)


def test_a_key_saved_before_keys_had_an_address_belongs_to_the_consented_cloud_address(
    rig: Rig, fake_server: FakeServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = f"{fake_server.url}/v1"
    put(rig, "cloud", mine, KEY)
    rig.secrets.set(LLM_KEY, KEY)  # as an earlier version stored it

    assert rig.client.get("/api/settings").json()["llm"]["api_key_address"] == mine
    assert probe(rig, mine)["ok"] is True
    assert job_llm(rig, monkeypatch)[2] == KEY
    # Another source saved over it keeps the key with that address.
    put(rig, "builtin", "https://elsewhere.invalid/v1")
    assert put(rig, "cloud", "https://elsewhere.invalid/v1").status_code == 422
    assert put(rig, "cloud", mine).status_code == 200


def test_a_key_of_an_earlier_version_with_no_cloud_source_saved_goes_nowhere(
    rig: Rig, fake_server: FakeServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    theirs = f"{fake_server.url}/v1"
    put(rig, "builtin", theirs)
    rig.secrets.set(LLM_KEY, KEY)

    assert rig.client.get("/api/settings").json()["llm"]["api_key_address"] == ""
    assert probe(rig, theirs)["ok"] is False
    assert put(rig, "cloud", theirs).status_code == 422
    assert fake_server.auth in ([], [None])

    assert put(rig, "cloud", theirs, KEY).status_code == 200
    assert job_llm(rig, monkeypatch)[2] == KEY
    stored = read_llm_key(rig.secrets, rig.ctx.settings.current.llm)
    assert stored is not None and (stored.key, stored.address) == (KEY, theirs)


@pytest.mark.parametrize("saved_as", ["builtin", "ollama"])
def test_a_key_with_no_recorded_address_is_not_said_to_have_moved(
    rig: Rig, fake_server: FakeServer, saved_as: str
) -> None:
    mine = f"{fake_server.url}/v1"
    assert put(rig, saved_as, mine).status_code == 200
    rig.secrets.set(LLM_KEY, KEY)  # as an earlier version stored it, with no address

    refused = put(rig, "cloud", mine)

    assert refused.status_code == 422, refused.text
    assert [n["code"] for n in refused.json()["notices"]] == ["settings.keyNoAddress"]
    assert "changed" not in refused.json()["detail"]
    assert probe(rig, mine)["ok"] is False and fake_server.auth in ([], [None])
    assert put(rig, "cloud", mine, KEY).status_code == 200
    assert probe(rig, mine)["ok"] is True
