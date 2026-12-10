from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable, Sequence
from typing import TypeVar, cast

from backend.llm import client
from backend.llm.client import LlmConfig, LlmError, Message, ReplyCut

log = logging.getLogger(__name__)

T = TypeVar("T")

MAX_RETRIES = 3
RETRY_TEMPERATURE = 0.3
MAX_BACKOFF_S = 60.0
_REFUSED_FOR_ITS_CONTENT = frozenset({400, 413, 422})
"""The HTTP statuses a server may refuse a request with because of what it holds. A wrong key or
address answers with another, and sending less cannot help there."""

ChatFn = Callable[[Sequence[Message], float], str]

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_FENCE = re.compile(r"\A\s*```[A-Za-z]*\s*\n(.*?)\n\s*```\s*\Z", re.DOTALL)


class ReplyError(ValueError):
    """The model answered, but the reply is not usable for what was asked."""


class RepliesRejected(Exception):
    """Every attempt got an answer that failed validation, or a server error after one that did."""

    def __init__(
        self, reason: str, attempts: int, reply: str = "", replies: Sequence[str] = ()
    ) -> None:
        super().__init__(f"{attempts} attempts: {reason}")
        self.reason = reason
        self.attempts = attempts
        self.reply = reply
        """The last reply the server gave, whatever was wrong with it."""
        self.replies = tuple(replies) if replies else ((reply,) if reply else ())
        """Every reply that `parse` rejected, oldest first, ending with `reply` unless that one
        was cut off or never came."""


def json_chat(config: LlmConfig, max_tokens: int | None = None, *, whole: bool = False) -> ChatFn:
    """The `ChatFn` for an OpenAI-compatible endpoint, asking for a JSON object back of at most
    `max_tokens` tokens. With `whole`, a reply stopped at that limit raises `ReplyCut`."""

    def chat(messages: Sequence[Message], temperature: float) -> str:
        return client.chat(
            config,
            messages,
            temperature=temperature,
            json_mode=True,
            max_tokens=max_tokens,
            whole=whole,
        )

    return chat


def parse_json_reply(text: str) -> object:
    """The JSON value in a reply, after dropping a `<think>` block and a code fence."""
    text = _THINK.sub("", text).strip()
    fenced = _FENCE.match(text)
    try:
        return cast("object", json.loads(fenced.group(1) if fenced else text))
    except json.JSONDecodeError as exc:
        raise ReplyError(f"the reply is not valid JSON ({exc})") from exc


def ask(
    chat: ChatFn,
    messages: Sequence[Message],
    parse: Callable[[str], T],
    *,
    reprompt: Callable[[str], str],
    label: str,
    retries: int = MAX_RETRIES,
    echo_limit: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[T, int]:
    """Ask until `parse` accepts a reply, returning its value and the attempt that succeeded.

    A reply that `parse` rejects with `ReplyError` is sent back with `reprompt(reason)`. A
    retryable `LlmError` waits (`Retry-After` capped at `MAX_BACKOFF_S`) and asks again. A
    non-retryable one raises at once, as does a server that failed every attempt. Otherwise
    `RepliesRejected` says why the last answer failed. A rejected reply longer than `echo_limit`
    characters is not sent back, only the reason, and neither is one that raised `ReplyCut`,
    which also leaves no reply in `RepliesRejected`. A server that refuses a request carrying the
    rejected reply (one that filled the context does not fit a second time) is asked again
    without it, and the refused request does not count as an attempt.
    """
    attempts = retries + 1
    sent: list[Message] = list(messages)
    echoed = False
    """Whether `sent` carries a rejected reply back."""
    reason, text = "", ""
    rejected: list[str] = []
    said_why: Exception | None = None
    """What gave `reason`, so the error raised at the end carries its notice."""
    server_error: LlmError | None = None
    answered = False
    attempt = 0
    while attempt < attempts:
        attempt += 1
        try:
            text = chat(sent, 0.0 if attempt == 1 else RETRY_TEMPERATURE)
        except ReplyCut as exc:
            reason, said_why, text, answered = str(exc), exc, "", True
            log.warning("%s attempt %d rejected: %s", label, attempt, reason)
            sent, echoed = [*messages, Message(role="user", content=reprompt(reason))], False
            continue
        except LlmError as exc:
            if not exc.retryable:
                if not (echoed and exc.status in _REFUSED_FOR_ITS_CONTENT):
                    raise
                log.warning(
                    "%s attempt %d refused with the reply sent back: %s", label, attempt, exc
                )
                sent, echoed = [*messages, sent[-1]], False
                # this ends: only another rejected reply, which counts, sends a reply back again
                attempt -= 1
                continue
            reason, said_why, server_error = str(exc), exc, exc
            log.warning("%s attempt %d failed: %s", label, attempt, reason)
            delay = min(2.0 ** (attempt - 1), 8.0)
            if exc.retry_after_s is not None:
                delay = min(max(delay, exc.retry_after_s), MAX_BACKOFF_S)
            sleep(delay)
            continue
        answered = True
        try:
            return parse(text), attempt
        except ReplyError as exc:
            reason, said_why = str(exc), exc
            rejected.append(text)
            log.warning("%s attempt %d rejected: %s", label, attempt, reason)
            echoed = echo_limit is None or len(text) <= echo_limit
            sent = [
                *messages,
                *([Message(role="assistant", content=text)] if echoed else []),
                Message(role="user", content=reprompt(reason)),
            ]
    if server_error and not answered:
        raise server_error
    raise RepliesRejected(reason, attempts, text, rejected) from said_why
