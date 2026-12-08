"""A service with fake engines for the tests of running speech recognition again."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from test_api import GUARD, Client, events, open_client, start_job, wait_status
from test_chinese import ChineseTalk, words
from test_pipeline import SETTINGS, Fakes, talk_words

from backend.core.jobs import JobOptions, OptionsError
from backend.core.model import Word
from backend.core.pipeline import LlmSession, Ports, Settings
from backend.core.vad import Chunk
from backend.llm.client import LlmError, Message
from backend.main import AppConfig, create_app

MARKS = {"zh-TW": "譯", "ko": "한", "ja": "あ", "en": "e"}


class ChineseIntoJapanese(ChineseTalk):
    def translate(self, messages: Sequence[Message], temperature: float) -> str:
        answer = ChineseTalk.translate(self, messages, temperature)
        return answer.replace("we talk about the software", "ソフトウェアについて話します")


@dataclass
class Engines:
    """One set of fake engines behind every job. `spoken` is what recognition hears now, so a
    test tells the words of one recognition from those of the next."""

    spoken: list[Word] | None = None
    asr_identity: str = "whisper@1"
    llm_identity: str = "llm-a"
    transcribed: int = 0
    translated: list[str] = field(default_factory=list[str])
    asked: list[JobOptions] = field(default_factory=list[JobOptions])
    asr_error: Exception | None = None
    extract_error: Exception | None = None
    missing: str | None = None
    fail_translation_into: str | None = None
    fail_summary_into: str | None = None
    hold_asr: bool = False
    in_asr: threading.Event = field(default_factory=threading.Event)

    def hears_new_words(self) -> None:
        self.spoken, self.asr_identity = talk_words(2), "whisper@2"

    def resolve(self, options: JobOptions, folder: Path) -> tuple[Settings, Ports]:
        self.asked.append(options)
        if self.missing:
            raise OptionsError(self.missing)
        settings = Settings(
            SETTINGS.asr_engine,
            self.asr_identity,
            SETTINGS.vad_identity,
            self.llm_identity,
            source_lang=options.source_lang,
            target_lang=options.target_lang,
            keep_script=options.keep_script,
            summary_en=options.summary_en,
        )
        base = Fakes()
        return settings, Ports(
            partial(self._extract, base),
            base.split_vad,
            partial(self._transcribe, options.source_lang),
            partial(self._open_llm, options.target_lang, options.source_lang),
        )

    def _extract(self, base: Fakes, video: Path, wav: Path, cancel: threading.Event) -> None:
        if self.extract_error:
            raise self.extract_error
        base.extract_audio(video, wav, cancel)

    def _transcribe(
        self,
        source: str,
        wav: Path,
        chunks: Sequence[Chunk],
        progress: Callable[[float], None],
        cancel: threading.Event,
    ) -> list[Word]:
        self.in_asr.set()
        while self.hold_asr:
            progress(0.5)
            time.sleep(0.005)
        if self.asr_error:
            raise self.asr_error
        self.transcribed += 1
        if source == "zh":
            return words("我们开发软件。")
        return self.spoken or Fakes().transcribe(wav, chunks, progress, cancel)

    @contextmanager
    def _open_llm(self, target: str, source: str, cancel: threading.Event) -> Generator[LlmSession]:
        talk = Fakes(mark=MARKS[target])
        if source == "zh":
            talk = ChineseTalk() if target == "en" else ChineseIntoJapanese()

        def translate(messages: Sequence[Message], temperature: float) -> str:
            if target == self.fail_translation_into:
                raise LlmError("the server went away", retryable=False)
            self.translated.append(target)
            answer = talk.translate(messages, temperature)
            if source != "zh" and target != "zh-TW":
                answer = answer.replace('"zh":', '"text":')
            return answer

        def summarize(messages: Sequence[Message], temperature: float) -> str:
            if target == self.fail_summary_into:
                raise LlmError("the server went away", retryable=False)
            return talk.summarize(messages, temperature)

        yield LlmSession(translate, summarize)


@dataclass
class Studio:
    """The running service over one video, and the folders it keeps for it."""

    client: Client
    engines: Engines
    video: Path
    pid: str = ""

    @property
    def root(self) -> Path:
        return self.video.parent / "data" / "projects"

    @property
    def live(self) -> Path:
        return self.root / self.pid

    def beside(self, suffix: str) -> Path:
        return self.root / f"{self.pid}.{suffix}"

    def folders(self) -> list[str]:
        """What stands for the video under the projects root: `live`, and the suffixes."""
        return sorted(
            p.name.removeprefix(self.pid).lstrip(".") or "live" for p in self.root.iterdir()
        )

    def project(self) -> dict[str, Any]:
        response = self.client.get(f"/api/projects/{self.pid}")
        assert response.status_code == 200, response.text
        return response.json()

    def translate(self, **body: Any) -> None:
        job = start_job(self.client, self.pid, **body)
        assert events(self.client, job["id"])[-1][0] == "done"

    def rerun(self, **body: Any) -> dict[str, Any]:
        response = self.client.post(f"/api/projects/{self.pid}/rerecognize", json=body)
        assert response.status_code == 202, response.text
        return response.json()

    def rerun_to_end(self, **body: Any) -> tuple[str, dict[str, Any]]:
        """The last event of one rerun: its kind and its data."""
        return events(self.client, self.rerun(**body)["id"])[-1]

    def cancel(self, job_id: str) -> None:
        self.client.post(f"/api/jobs/{job_id}/cancel")
        self.engines.hold_asr = False
        wait_status(self.client, job_id, "cancelled")

    def edit_first_cue(self, text: str, target: str = "zh-TW") -> None:
        url = f"/api/projects/{self.pid}/subtitles?target_lang={target}"
        cues = self.client.get(f"{url}&format=json").json()["cues"]
        cues[0]["zh"] = text
        response = self.client.put(url, json={"cues": cues})
        assert response.status_code == 200, response.text


@contextmanager
def studio(tmp_path: Path, engines: Engines | None = None) -> Generator[Studio]:
    """A service on `tmp_path/data` with the video imported. Opening it again on the same path is
    a restart of the service."""
    video = tmp_path / "talk.mp4"
    if not video.is_file():
        video.write_bytes(b"not a real video")
    engines = engines or Engines()
    app = create_app(AppConfig(tmp_path / "data", GUARD, engines.resolve, probe=lambda _: 15.0))
    with open_client(app) as client:
        made = Studio(client, engines, video)
        response = client.post("/api/projects", json={"video_path": str(video)})
        assert response.status_code in (200, 201), response.text
        made.pid = response.json()["id"]
        yield made


def contents(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


def without(files: dict[str, bytes], *names: str) -> dict[str, bytes]:
    return {name: data for name, data in files.items() if name not in names}


def codes(response: Any) -> list[str]:
    return [notice["code"] for notice in response.json()["notices"]]
