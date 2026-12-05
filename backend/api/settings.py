from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, field_validator

from backend.api.deps import Context
from backend.api.downloads import get_storage
from backend.core import notices
from backend.core.notices import CLOUD_CONSENT_TEXT, noticed, to_json
from backend.llm.client import sendable
from backend.manager.llm_check import test_connection
from backend.manager.secrets import (
    LLM_KEY,
    BoundKey,
    SecretError,
    read_llm_key,
    save_llm_key,
)
from backend.manager.settings import (
    DEFAULT_OLLAMA_URL,
    AppSettings,
    LlmSettings,
    LlmSource,
    SettingsError,
    UiLanguage,
)

router = APIRouter(prefix="/api", tags=["settings"])


class LlmBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: LlmSource
    ollama_url: str = DEFAULT_OLLAMA_URL
    ollama_model: str = ""
    cloud_url: str = ""
    cloud_model: str = ""
    cloud_consent: bool = False
    """Must be true to save a cloud source: the content of your videos leaves this machine."""
    api_key: str | None = None
    """Write only. Omit to keep the saved key, send an empty string to delete it. Spaces and line
    breaks around it are dropped, as a pasted key often carries them and none can be sent."""

    @field_validator("api_key")
    @classmethod
    def _trimmed(cls, key: str | None) -> str | None:
        return key.strip() if key is not None else None

    def sendable_key(self) -> str | None:
        """`api_key`, refused now when no header can carry it, not at the first run."""
        if self.api_key and not sendable(self.api_key):
            raise noticed(SettingsError, notices.LLM_KEY_UNSENDABLE())
        return self.api_key

    def settings(self, *, consent: bool | None = None) -> LlmSettings:
        return LlmSettings(
            source=self.source,
            ollama_url=self.ollama_url,
            ollama_model=self.ollama_model,
            cloud_url=self.cloud_url,
            cloud_model=self.cloud_model,
            cloud_consent=self.cloud_consent if consent is None else consent,
        )


class SettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    llm: LlmBody | None = None
    registry_url: str | None = None
    ui_language: UiLanguage | None = None
    """Omit to keep the saved language of the window."""


def _llm_json(ctx: Context, llm: LlmSettings) -> dict[str, Any]:
    saved = _saved_key(ctx, llm)
    return {
        **asdict(llm),
        "source": llm.source.value,
        "api_key_set": saved is not None,
        "api_key_address": saved.address if saved else "",
    }


def _saved_key(ctx: Context, saved: LlmSettings) -> BoundKey | None:
    """The saved key, or None when there is none or it cannot be read."""
    try:
        return read_llm_key(ctx.secrets, saved)
    except SecretError:
        return None


def view(ctx: Context) -> dict[str, Any]:
    current = ctx.settings.current
    return {
        "llm": _llm_json(ctx, current.llm),
        "registry_url": current.registry_url,
        "ui_language": current.ui_language.value,
        "cloud_consent_text": CLOUD_CONSENT_TEXT,
        "problem": ctx.settings.problem,
        "problem_notices": to_json(ctx.settings.problem_notices),
        "storage": get_storage(ctx),
    }


def _unprocessable(exc: Exception) -> HTTPException:
    return HTTPException(422, str(exc))


@router.get("/settings")
def get_settings(ctx: Context) -> dict[str, Any]:
    return view(ctx)


@router.put("/settings")
def put_settings(body: SettingsBody, ctx: Context) -> dict[str, Any]:
    current = ctx.settings.current
    sent = body.model_fields_set
    try:
        llm = body.llm.settings() if body.llm else current.llm
        registry_url = body.registry_url if "registry_url" in sent else current.registry_url
        ui_language = body.ui_language or current.ui_language
        updated = AppSettings(current.profile, llm, registry_url or None, ui_language)
        key = body.llm.sendable_key() if body.llm else None
        saved = _saved_key(ctx, current.llm)
        if llm.source is LlmSource.CLOUD and not (key or (key is None and saved)):
            raise noticed(SettingsError, notices.SETTINGS_KEY_REQUIRED())
        elsewhere = saved is not None and saved.address != llm.cloud_url
        if body.llm and llm.source is LlmSource.CLOUD and key is None and elsewhere:
            why = notices.SETTINGS_KEY_FOR_NEW_ADDRESS
            if saved and not saved.address:
                why = notices.SETTINGS_KEY_NO_ADDRESS
            raise noticed(SettingsError, why())
        if key:
            save_llm_key(ctx.secrets, key, llm.cloud_url)
        elif key == "":
            ctx.secrets.clear(LLM_KEY)
        elif saved and saved.bare and saved.address:
            # Written down before the settings that it is inferred from can change.
            save_llm_key(ctx.secrets, saved.key, saved.address)
    except (SettingsError, SecretError) as exc:
        raise _unprocessable(exc) from exc
    ctx.settings.save(updated)
    return view(ctx)


def _saved_key_for(ctx: Context, llm: LlmSettings) -> str | None:
    """The saved key goes only to the cloud address it was entered for, and only while the saved
    settings carry consent. A typo or another address gets no key unless the request carries its
    own."""
    saved = ctx.settings.current.llm
    if llm.source is not LlmSource.CLOUD or not saved.cloud_consent:
        return None
    key = _saved_key(ctx, saved)
    return key.key if key and key.address == llm.cloud_url else None


class TestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    llm: LlmBody


@router.post("/llm/test")
def test_llm(body: TestBody, ctx: Context) -> dict[str, Any]:
    """Check that the source answers. Failure is a normal answer with `ok: false` and the URL."""
    try:
        llm = body.llm.settings(consent=True)
        sent = body.llm.sendable_key()
    except SettingsError as exc:
        raise _unprocessable(exc) from exc
    key = sent if sent is not None else _saved_key_for(ctx, llm)
    result = test_connection(llm, key, ctx.registry, ctx.storage)
    return {**asdict(result), "source": result.source.value, "models": list(result.models)}
