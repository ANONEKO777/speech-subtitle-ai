"""Use the built Mac app the way an installed copy is used, and write down what happened.

For the GitHub Apple-silicon runner (.github/workflows/mac-bundle.yml), not for a person's Mac: it
downloads the speech model (1.6 GB), opens the app's window and photographs the screen.

    python prove_bundle.py inputs --ffmpeg <any ffmpeg with libx264> --out <dir>
    uv run python scripts/mac/prove_bundle.py app --dmg <dmg>
        --inputs <dir> --work <dir> --out <dir>

`inputs` makes the test videos with speech from `say`. `app` copies the app out of the disk image,
starts the backend inside it with the environment the window gives it and an empty data folder, and:
reads the Models page and licence answers, downloads the speech model through the app, runs a whole
job (the bundled whisper-cli transcribes; a stand-in on this machine plays the translator, so no
translation quality is judged), burns Traditional Chinese and Japanese subtitles with the bundled
FFmpeg, decodes AV1, VP9 and HEVC, downloads llama.cpp and CrispASR through the app and reads the
oldest macOS their files ask for, runs whisper-cli on its own with Metal and on the processor,
opens the window, reads the first-run page from a photograph of the screen, and ends the window.
`--out` receives report.txt and the pictures. Exit status 1 when a required check failed.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import plistlib
import re
import shutil
import signal
import socketserver
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

from build_media_tools import load_pins
from check_bundle import check_minimums

ROOT = Path(__file__).resolve().parents[2]
SPEECH = (
    "This sentence tests the subtitles that are burned into a video on this computer. "
    "The weather is nice today, and we are going to read a long book in the library. "
    "After lunch we will walk home slowly and talk about the music we heard last night."
)
SPOKEN_WORDS = ("subtitles", "weather", "library", "music")
WHISPER_RUNS = (
    # name, options, the line whisper.cpp writes about the backend it took
    ("Metal", (), "whisper_backend_init_gpu: using MTL0 backend"),
    ("processor", ("-ng",), "whisper_backend_init_gpu: no GPU found"),
)
# `wizard.title` of the English catalog: the heading of the page a first start shows.
FIRST_RUN_HEADING = "Set up the models you need to translate"
# A subtitle changes part of the bottom third of the 1280x720 picture. Another picture, such as a
# black or broken frame, changes most of it.
SUBTITLE_PIXELS = range(2001, 1280 * 240 // 2)
STAND_IN = {
    "zh-TW": "這是燒錄在影片上的繁體中文字幕測試，今天天氣很好，我們一起讀書聽音樂。",
    "ja": "これは動画に焼き込んだ日本語字幕のテストです。今日はいい天気なので、本を読みます。",
}
OTHER_CODECS = {
    "av1.mp4": ["-c:v", "libsvtav1", "-preset", "10", "-c:a", "aac"],
    "vp9.webm": ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-c:a", "libopus"],
    "hevc.mp4": ["-c:v", "libx265", "-preset", "ultrafast", "-tag:v", "hvc1", "-c:a", "aac"],
}
FONT_SAMPLES = {
    # name: spoken language, its line, target language, its line
    "zh-TW": ("en", "A font test.", "zh-TW", "這是燒錄在影片上的繁體中文字幕，臺灣讀者看得懂。"),
    "zh-CN": ("en", "A font test.", "zh-CN", "这是烧录在视频上的简体中文字幕，读者看得懂。"),
    "ja": ("en", "A font test.", "ja", "これは日本語字幕のテストです。漢字と仮名を読みます。"),
    "ja-spoken": ("ja", "これは日本語の音声です。漢字と仮名。", "zh-TW", "這是日文語音。"),
    "ko": ("en", "A font test.", "ko", "이것은 한국어 자막 시험입니다."),
    "ru": ("en", "A font test.", "ru", "Это проверка русских субтитров."),
    "th": ("en", "A font test.", "th", "นี่คือการทดสอบคำบรรยายภาษาไทย"),
    "vi": (
        "en",
        "A font test.",
        "vi",
        "Tiếng Việt: Đây ĂăÂâÊêÔôƠơƯư ắằẳẵặ ấầẩẫậ ếềểễệ ốồổỗộ ớờởỡợ",
    ),
    "vi-2": ("en", "A font test.", "vi", "ứừửữự ỳýỷỹỵ ảãạ ẻẽẹ ỉĩị ỏõọ ủũụ ẮẰẲẴẶ ẤẦẨẪẬ ẾỀỂỄỆ ỚỜỞỠỢ"),
    "es": ("en", "A font test.", "es", "¿Dónde está el niño? ¡Qué pingüino! ÁÉÍÓÚÑ"),
    "fr": ("en", "A font test.", "fr", "L’été, où ça ? « Cœur, naïf, prêt » ÀÂÇÈÉÊËÎÏÔÙÛŒ"),
    "de": ("en", "A font test.", "de", "Über die Straße: „Äpfel“ und Öl – schön. ÄÖÜ"),
    "pt": ("en", "A font test.", "pt", "Ação e informações: você à tarde, pêssego. ÃÕÂÊÔÇ"),
    "it": ("en", "A font test.", "it", "Perché è così? Città, più, però, lunedì. ÀÈÌÒÙ"),
    "id": ("en", "A font test.", "id", "Ini adalah uji coba takarir bahasa Indonesia."),
    "en": ("en", "A font test.", "en", "A plain English line: “quotes” – done…"),
    # Arial has no wide space of Japanese text, so these go to Heiti TC.
    "en-wide-space": ("en", "A font test.", "en", "A wide\u3000space."),
    "vi-wide-space": ("en", "A font test.", "vi", "Tiếng Việt:\u3000Đây ắằẳẵặ ớờởỡợ"),
    "ru-wide-space": ("en", "A font test.", "ru", "Это\u3000проверка."),
    # Arial has no kanji, so the app keeps this English line in Heiti TC, which has them.
    "en-kanji": ("ja", "東京に着きました。", "en", "We reached 東京 at noon."),
}
# The samples whose every line is in Arial and in letters Arial has.
ARIAL_ALONE = ("ru", "vi", "vi-2", "es", "fr", "de", "pt", "it", "id", "en")
ARIAL_FACES = frozenset({"ArialMT", "Arial-BoldMT", "Arial-ItalicMT", "Arial-BoldItalicMT"})
"""The PostScript names of Arial. `ArialUnicodeMS` is another font."""
PLAIN = ["-f", "lavfi", "-i", "color=c=0x24344e:s=1280x720:r=30:d=1"]
MODELS = ("whisper-large-v3-turbo", "silero-vad-onnx-v6.2.3")
WHISPER = "whispercpp-b5454-macos-metal"
DOWNLOADED_RUNTIMES = ("llama.cpp-b12068-macos-metal", "crispasr-v0.8.49-macos-metal")
_MARKER = re.compile(r"\[\[(\d+)\]\]")


def stand_in_text(english: str, sentence: str) -> str:
    """Characters of the target language, as many as a translation of `english` may have."""
    wanted = max(2, round(len(english.strip()) / 2.5))
    return (sentence * (wanted // len(sentence) + 1))[:wanted]


def stand_in_reply(messages: list[Mapping[str, str]]) -> str:
    """The reply of a translator that keeps every marker and writes fixed text of the target
    language, so the app's own checks accept it. Raises for any other request."""
    system, user = messages[0]["content"], messages[-1]["content"]
    shape = re.search(r'\{"translations": \[\{"id": 12, "(\w+)"', system)
    if shape is None:
        raise ValueError("not a translation request")
    key = shape.group(1)
    sentence = STAND_IN["ja" if "into Japanese" in system else "zh-TW"]
    entries: list[dict[str, object]] = []
    for entry in json.loads(user)["translate"]:
        text = next(v for k, v in entry.items() if k != "id")
        parts = _MARKER.split(text)
        if len(parts) == 1:
            said = stand_in_text(text, sentence)
        else:
            said = "".join(
                f"[[{mark}]]{stand_in_text(piece, sentence)}"
                for mark, piece in zip(parts[1::2], parts[2::2], strict=True)
            )
        entries.append({"id": entry["id"], key: said})
    return json.dumps({"translations": entries}, ensure_ascii=False)


class _Translator(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        try:
            reply = stand_in_reply(body["messages"])
        except (ValueError, KeyError, StopIteration):
            self.send_error(400, "the stand-in only translates")
            return
        out = json.dumps({"choices": [{"message": {"content": reply}}]}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


class _Loopback(ThreadingHTTPServer):
    def server_bind(self) -> None:
        # The base class looks its own name up, which makes macOS ask to search the local network.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "localhost", self.server_address[1]


@contextmanager
def translator() -> Generator[str]:
    server = _Loopback(("127.0.0.1", 0), _Translator)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    finally:
        server.shutdown()


class Report:
    def __init__(self, out: Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        self.out, self.failed = out, 0
        self.file = (out / "report.txt").open("w", encoding="utf-8")

    def say(self, line: str) -> None:
        print(line, flush=True)
        self.file.write(line + "\n")
        self.file.flush()

    def check(self, what: str, passed: bool, detail: object = "") -> bool:
        self.failed += not passed
        self.say(f"{'PASS' if passed else 'FAIL'}  {what}" + (f"  [{detail}]" if detail else ""))
        return passed

    def step(self, name: str, work: Callable[[], None]) -> None:
        """One group of checks. A crash fails it and the next group still runs."""
        self.say(f"\n== {name}")
        started = time.monotonic()
        try:
            work()
        except Exception:
            self.check(f"{name} ran to its end", False)
            self.say(traceback.format_exc())
        self.say(f"-- {name}: {time.monotonic() - started:.0f} s")


def run(
    command: list[str], timeout: float = 600, **kwargs: Any
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        command, capture_output=True, text=True, errors="replace", timeout=timeout, **kwargs
    )


def must(command: list[str], timeout: float = 600) -> str:
    done = run(command, timeout)
    if done.returncode != 0:
        raise RuntimeError(f"{command[0]} exited {done.returncode}: {done.stderr[-2000:]}")
    return done.stdout


def words_heard(text: str) -> list[str]:
    return [word for word in SPOKEN_WORDS if word in text.lower()]


def make_inputs(ffmpeg: str, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    voice = out / "speech.aiff"
    must(["say", "-v", "Samantha", "-r", "165", "-o", str(voice), SPEECH])
    picture = ["-f", "lavfi", "-i", "color=c=0x24344d:s=1280x720:r=30"]
    must(
        [ffmpeg, "-y", "-v", "error", *picture, "-i", str(voice), "-shortest", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", "-c:a", "aac", str(out / "speech.mp4")]
    )  # fmt: skip
    short = ["-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=3",
             "-f", "lavfi", "-i", "sine=d=3"]  # fmt: skip
    for name, codec in OTHER_CODECS.items():
        must([ffmpeg, "-y", "-v", "error", *short, *codec, "-pix_fmt", "yuv420p", str(out / name)])
    print("\n".join(f"{p.name} {p.stat().st_size} bytes" for p in sorted(out.iterdir())))


class Api:
    def __init__(self, port: str, token: str) -> None:
        self.base, self.token = f"http://127.0.0.1:{port}/api", token
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def raw(self, method: str, path: str, body: object = None) -> bytes:
        request = urllib.request.Request(  # noqa: S310
            self.base + path,
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={"authorization": f"Bearer {self.token}", "content-type": "application/json"},
        )
        try:
            with self.opener.open(request, timeout=180) as reply:
                return reply.read()
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"{method} {path}: {exc.code} {exc.read()[:800]!r}") from exc

    def call(self, method: str, path: str, body: object = None) -> Any:
        return json.loads(self.raw(method, path, body) or b"null")

    def wait(self, path: str, finished: tuple[str, ...], timeout: float, key: str = "state") -> Any:
        until = time.monotonic() + timeout
        while True:
            now = self.call("GET", path)
            if now[key] in finished:
                return now
            if time.monotonic() > until:
                raise TimeoutError(f"{path} was still {now[key]} after {timeout:.0f} s")
            time.sleep(2)


def shell_environment(resources: Path, home: Path) -> dict[str, str]:
    """What an app opened from Finder gets: a bare PATH, plus what the shell adds."""
    return {
        "HOME": os.environ["HOME"],
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),  # noqa: S108
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "LANG": "en_US.UTF-8",
        "VST_BUNDLE_DIR": str(resources),
        "VST_FFMPEG_DIR": str(resources / "ffmpeg"),
        "VST_USER_DATA": str(home / "data"),
    }


@contextmanager
def backend(resources: Path, work: Path, log: Path) -> Generator[Api]:
    with log.open("w", encoding="utf-8") as errors:
        process = subprocess.Popen(  # noqa: S603
            [str(resources / "backend" / "vst-backend")],
            env=shell_environment(resources, work),
            cwd=resources / "backend",
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=errors,
            text=True,
        )
        try:
            assert process.stdout is not None
            watchdog = threading.Timer(120, process.kill)
            watchdog.start()
            ready = re.match(r"READY port=(\d+) token=(\S+)", process.stdout.readline())
            watchdog.cancel()
            if ready is None:
                raise RuntimeError(f"the backend did not say READY; see {log.name}")
            yield Api(ready.group(1), ready.group(2))
        finally:
            process.send_signal(signal.SIGTERM)
            try:
                process.wait(30)
            except subprocess.TimeoutExpired:
                process.kill()


def copy_out_of_dmg(report: Report, dmg: Path, work: Path) -> Path:
    mount = work / "mount"
    mount.mkdir(parents=True)
    must(["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mount), str(dmg)])
    try:
        [inside] = list(mount.glob("*.app"))
        app = work / "Applications" / inside.name
        must(["ditto", str(inside), str(app)])
    finally:
        run(["hdiutil", "detach", str(mount)])
    size = must(["du", "-sk", str(app)]).split()[0]
    report.say(f"disk image {dmg.stat().st_size} bytes; app {int(size) * 1024} bytes on disk")
    for folder in sorted((app / "Contents" / "Resources").iterdir()):
        if folder.is_dir():
            report.say(f"  Resources/{folder.name}: {must(['du', '-sh', str(folder)]).split()[0]}")
    return app


def libass_draws(
    report: Report,
    ffmpeg: str,
    video: list[str],
    script: str,
    folder: Path,
    label: str,
    picture: Path | None = None,
    only_arial: bool = False,
) -> None:
    """Draws one frame of `video` with the subtitle file `script` and checks from libass's own log
    that it found a glyph for every character, and, with `only_arial`, that no font but Arial was
    needed for one."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sub.ass").write_text(script, encoding="utf-8")
    out = [str(picture)] if picture else ["-f", "null", "-"]
    done = run(
        [ffmpeg, "-y", "-v", "verbose", "-nostdin", *video, "-vf", "ass=sub.ass",
         "-frames:v", "1", *out],
        cwd=folder,
    )  # fmt: skip
    (report.out / f"libass.{label}.log").write_text(done.stderr, encoding="utf-8")
    said = [line.split("] ", 1)[-1] for line in done.stderr.splitlines() if "Parsed_ass" in line]
    chosen = list(dict.fromkeys(line for line in said if line.startswith("fontselect:")))
    missing = list(dict.fromkeys(line for line in chosen if "failed to find any fallback" in line))
    for line in [line for line in chosen if line not in missing][:12]:
        report.say(f"  {line}")
    report.check(
        f"libass found a glyph for every {label} character",
        done.returncode == 0 and bool(chosen) and not missing,
        missing[:3] or done.stderr[-300:] * (done.returncode != 0),
    )
    # A font that libass cannot open is replaced by Helvetica without any error.
    replaced = [
        line for line in chosen
        if "Helvetica" in line.partition("->")[2] and "(Helvetica" not in line
    ]  # fmt: skip
    report.check(f"libass opened every font the {label} subtitle names", not replaced, replaced[:3])
    if only_arial:
        others = [line for line in chosen if line.rsplit(", ", 1)[-1] not in ARIAL_FACES]
        report.check(
            f"Arial alone draws the {label} subtitle", bool(chosen) and not others, others[:3]
        )


def prove_fonts(report: Report, ffmpeg: str, work: Path) -> None:
    """A burned line in each language whose characters Arial may lack, with the fonts the app
    chooses on this Mac and the FFmpeg inside the app."""
    from backend.core.fonts import burn_font, target_font
    from backend.core.languages import get
    from backend.core.model import Cue
    from backend.core.subtitle_io import render_burn_ass

    for name, (spoken, source, target, text) in FONT_SAMPLES.items():
        cues = [Cue(1, 0, 2000, source, text, spoken)]
        lang = get(target)
        try:
            fonts = burn_font(cues), target_font(cues, lang)
        except Exception as exc:
            report.check(f"the app finds fonts for the {name} subtitle", False, exc)
            continue
        report.say(f"{name}: the app names {fonts[0]!r} and {fonts[1]!r}")
        script = render_burn_ass(
            cues, lang.wrap, mode="both", zh_first=True, size_ratio=0.07, color="#ffffff",
            source_font=fonts[0], target_font=fonts[1],
        )  # fmt: skip
        picture = report.out / f"font.{name}.png"
        libass_draws(
            report, ffmpeg, PLAIN, script, work / name, f"font-{name}", picture, name in ARIAL_ALONE
        )


class Proof:
    def __init__(self, report: Report, app: Path, inputs: Path, work: Path) -> None:
        self.report, self.app, self.inputs, self.work = report, app, inputs, work
        self.resources = app / "Contents" / "Resources"
        self.ffmpeg = str(self.resources / "ffmpeg" / "ffmpeg")
        self.project = ""

    def signature(self) -> None:
        done = run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(self.app)])
        self.report.check(
            "codesign accepts the copied app", done.returncode == 0, done.stderr[-600:]
        )
        checked = run(
            [
                sys.executable,
                str(ROOT / "scripts" / "mac" / "check_bundle.py"),
                "--app",
                str(self.app),
            ]
        )
        self.report.say(checked.stdout[-4000:])
        self.report.check("check_bundle accepts the copied app", checked.returncode == 0)

    def pages(self, api: Api) -> None:
        rows = {e["id"]: e for e in api.call("GET", "/inventory")["assets"]}
        row = rows[WHISPER]
        self.report.say(
            json.dumps({k: row[k] for k in ("state", "bundled", "path", "installed_version")})
        )
        self.report.check(
            "the Models page lists the bundled whisper-cli as installed",
            row["state"] == "installed"
            and row["bundled"]
            and row["path"] == str(self.resources / "runtimes" / WHISPER / "whisper-cli"),
        )
        licenses = api.call("GET", "/licenses")
        self.report.check(
            "the licence page is told the app carries FFmpeg", licenses.get("ffmpeg_in_app") is True
        )
        self.report.say("hardware: " + json.dumps(api.call("GET", "/hardware"))[:600])

    def download(self, api: Api) -> None:
        for model in MODELS:
            job = api.call("POST", f"/models/{model}/download")
            done = api.wait(f"/downloads/{job['id']}", ("done", "failed", "cancelled"), 1200)
            self.report.check(f"downloaded {model} through the app", done["state"] == "done", done)

    def job(self, api: Api, llm: str, target: str) -> dict[str, Any]:
        body = {"llm": llm, "llm_model": "stand-in", "target_lang": target, "source_lang": "en"}
        job = api.call("POST", f"/projects/{self.project}/jobs", body)
        return api.wait(f"/jobs/{job['id']}", ("done", "failed", "cancelled"), 900, key="status")

    def subtitles(self, api: Api, target: str) -> str:
        path = f"/projects/{self.project}/subtitles?lang=bilingual&format=srt&target_lang={target}"
        return api.raw("GET", path).decode("utf-8")

    def transcribe_and_translate(self, api: Api) -> None:
        video = self.inputs / "speech.mp4"
        self.project = api.call("POST", "/projects", {"video_path": str(video)})["id"]
        with translator() as llm:
            for target in STAND_IN:
                ended = self.job(api, llm, target)
                # The stand-in writes no summary, so that step is the last one a job can reach.
                self.report.check(
                    f"the job into {target} with the default settings reaches the summary",
                    ended["status"] == "done" or ended["step"] == "summarize",
                    f"{ended['status']} at step {ended['step']}; {(ended['error'] or '')[:300]}",
                )
                text = self.subtitles(api, target)
                (self.report.out / f"speech.{target}.srt").write_text(text, encoding="utf-8")
                heard = words_heard(text)
                self.report.check(
                    f"the {target} subtitles hold what the bundled whisper-cli heard",
                    len(heard) >= 3,
                    f"heard {heard}",
                )
                self.report.check(
                    f"the {target} subtitles are in the project", STAND_IN[target][:2] in text
                )

    def whisper_directly(self) -> None:
        wav = self.work / "speech16k.wav"
        must(
            [
                self.ffmpeg,
                "-y",
                "-v",
                "error",
                "-i",
                str(self.inputs / "speech.mp4"),
                "-ar",
                "16000",
                "-ac",
                "1",
                str(wav),
            ]
        )
        model = next((self.work / "data").rglob("ggml-large-v3-turbo*.bin"))
        program = str(self.resources / "runtimes" / WHISPER / "whisper-cli")
        for name, options, backend_line in WHISPER_RUNS:
            what = f"whisper-cli transcribes the speech on its own ({name})"
            started = time.monotonic()
            try:
                done = run([program, "-m", str(model), "-l", "en", "-f", str(wav), *options], 900)
            except subprocess.TimeoutExpired:
                self.report.check(what, False, "no result in 900 s")
                continue
            (self.report.out / f"whisper-cli.{name}.log").write_text(
                done.stdout + done.stderr, encoding="utf-8"
            )
            heard = words_heard(done.stdout)
            took = backend_line in done.stderr
            self.report.check(
                what,
                done.returncode == 0 and len(heard) >= 3 and took,
                f"exit {done.returncode} in {time.monotonic() - started:.0f} s; heard {heard}; "
                f"{'wrote' if took else 'did not write'} {backend_line!r}",
            )
            self.report.say(done.stdout.strip()[:600])

    def first_cue_time(self, api: Api) -> float:
        stamp = re.search(r"(\d\d):(\d\d):(\d\d),(\d{3}) --> ", self.subtitles(api, "zh-TW"))
        assert stamp is not None
        h, m, s, ms = map(int, stamp.groups())
        return h * 3600 + m * 60 + s + ms / 1000 + 0.5

    def changed_pixels(self, one: Path, other: Path) -> int:
        grays: list[bytes] = []
        for picture in (one, other):
            raw = self.work / f"{picture.stem}.gray"
            must(
                [
                    self.ffmpeg,
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(picture),
                    "-vf",
                    "crop=iw:ih/3:0:2*ih/3",
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "gray",
                    str(raw),
                ]
            )
            grays.append(raw.read_bytes())
        return sum(abs(a - b) > 40 for a, b in zip(*grays, strict=True))

    def burn(self, api: Api) -> None:
        at = self.first_cue_time(api)
        plain = api.call("POST", f"/projects/{self.project}/screenshot", {"time_s": at})
        for target in STAND_IN:
            body = {"time_s": at, "burn": True, "lang": target, "mode": "both", "size_ratio": 0.06}
            still = api.call("POST", f"/projects/{self.project}/screenshot", body)
            picture = self.report.out / f"still.{target}.png"
            picture.write_bytes(base64.b64decode(still["png_base64"]))
            changed = self.changed_pixels(Path(plain["path"]), picture)
            self.report.check(
                f"a still has the {target} subtitle burned in",
                changed in SUBTITLE_PIXELS,
                f"{changed} pixels changed",
            )
            self.libass_log(target, at)
            started = api.call(
                "POST", f"/projects/{self.project}/burn", {"lang": target, "size_ratio": 0.06}
            )
            done = api.wait(f"/burns/{started['id']}", ("done", "failed", "cancelled"), 600)
            if not self.report.check(
                f"the app exports a video with {target} subtitles",
                done["state"] == "done",
                done["error"],
            ):
                self.videotoolbox_diagnosis()
                continue
            frame = self.report.out / f"export.{target}.png"
            must(
                [
                    self.ffmpeg,
                    "-y",
                    "-v",
                    "error",
                    "-ss",
                    f"{at:.3f}",
                    "-i",
                    done["output"],
                    "-frames:v",
                    "1",
                    str(frame),
                ]
            )
            probed = must(
                [str(Path(self.ffmpeg).with_name("ffprobe")), "-v", "error", "-show_entries",
                 "stream=codec_name,width,height:format=duration", "-of", "compact",
                 done["output"]]
            )  # fmt: skip
            self.report.say(probed)
            self.report.check(
                f"the {target} export is H.264 with sound",
                "codec_name=h264" in probed and "codec_name=aac" in probed,
            )
            changed = self.changed_pixels(Path(plain["path"]), frame)
            self.report.check(
                f"the exported video shows the {target} subtitle",
                changed in SUBTITLE_PIXELS,
                f"{changed} pixels changed",
            )

    def libass_log(self, target: str, at: float) -> None:
        """The same script the app writes for a burn, drawn once more with libass talking."""
        from backend.core.fonts import burn_font, target_font
        from backend.core.languages import get
        from backend.core.projects import ProjectStore
        from backend.core.subtitle_io import render_burn_ass

        lang = get(target)
        cues = ProjectStore(self.work / "data" / "projects").cues(self.project, target)
        script = render_burn_ass(
            cues, lang.wrap, mode="both", zh_first=True, size_ratio=0.06, color="#ffffff",
            source_font=burn_font(cues), target_font=target_font(cues, lang),
        )  # fmt: skip
        video = ["-i", str(self.inputs / "speech.mp4"), "-ss", f"{at:.3f}"]
        libass_draws(self.report, self.ffmpeg, video, script, self.work / f"ass-{target}", target)

    def videotoolbox_diagnosis(self) -> None:
        source = ["-f", "lavfi", "-i", "color=c=black:s=1280x720:r=30:d=1"]
        for extra in ([], ["-allow_sw", "1"]):
            done = run(
                [
                    self.ffmpeg,
                    "-v",
                    "verbose",
                    "-nostdin",
                    *source,
                    "-c:v",
                    "h264_videotoolbox",
                    *extra,
                    "-q:v",
                    "65",
                    "-pix_fmt",
                    "yuv420p",
                    "-f",
                    "null",
                    "-",
                ]
            )
            said = [
                line
                for line in done.stderr.splitlines()
                if "videotoolbox" in line.lower() or "rror" in line
            ]
            called = " ".join(extra) or "(as the app calls it)"
            self.report.say(f"INFO  h264_videotoolbox {called}: exit {done.returncode}")
            self.report.say("\n".join(said[-6:]))

    def other_codecs(self, api: Api) -> None:
        for name in OTHER_CODECS:
            made = api.call("POST", "/projects", {"video_path": str(self.inputs / name)})
            jpeg = api.raw("GET", f"/projects/{made['id']}/thumbnail")
            self.report.check(
                f"the bundled FFmpeg decodes {name}",
                jpeg[:2] == b"\xff\xd8",
                f"{len(jpeg)} byte picture",
            )

    def downloaded_runtimes(self, api: Api) -> None:
        """llama.cpp and CrispASR are built by others and come after install, so the check of the
        app does not see them. The app must not declare an older macOS than they need."""
        floor = load_pins().macos_minimum
        for runtime in DOWNLOADED_RUNTIMES:
            job = api.call("POST", f"/runtimes/{runtime}/install")
            done = api.wait(f"/downloads/{job['id']}", ("done", "failed", "cancelled"), 600)
            if not self.report.check(
                f"downloaded {runtime} through the app", done["state"] == "done", done
            ):
                continue
            folder = self.work / "data" / "runtimes" / runtime
            problems = check_minimums([folder], floor, self.report.say)
            self.report.check(
                f"every file of {runtime} runs on macOS {floor}", not problems, problems[:5]
            )

    def processes(self) -> list[tuple[int, int, str]]:
        found: list[tuple[int, int, str]] = []
        for line in must(["ps", "-Ao", "pid=,ppid=,command="]).splitlines():
            pid, ppid, command = line.split(None, 2)
            if str(self.app) in command:
                found.append((int(pid), int(ppid), command))
        return found

    def first_run_page(self, seconds: float = 120) -> None:
        """Photographs the screen until macOS reads the heading of the first-run page in it."""
        picture = self.report.out / "window.png"
        reader = str(ROOT / "scripts" / "mac" / "read_screen.swift")
        until = time.monotonic() + seconds
        while True:
            must(["screencapture", "-x", str(picture)], 60)
            read = " ".join(must(["swift", reader, str(picture)], 300).split())
            shown = FIRST_RUN_HEADING in read
            if shown or time.monotonic() >= until:
                break
            time.sleep(5)
        self.report.check(
            "the window shows the first-run page", shown, "" if shown else f"read: {read[:400]}"
        )

    def window(self) -> None:
        info = plistlib.loads((self.app / "Contents" / "Info.plist").read_bytes())
        program = self.app / "Contents" / "MacOS" / info["CFBundleExecutable"]
        home = self.work / "window"
        home.mkdir()
        env = shell_environment(self.resources, home)
        del env["VST_BUNDLE_DIR"], env["VST_FFMPEG_DIR"]
        with (self.report.out / "window.log").open("w") as log:
            shell = subprocess.Popen([str(program)], env=env, cwd="/", stdout=log, stderr=log)  # noqa: S603
            try:
                time.sleep(30)
                children = [
                    p for p in self.processes() if p[1] == shell.pid and "vst-backend" in p[2]
                ]
                self.report.check(
                    "the window is running and started the backend inside the app",
                    shell.poll() is None and bool(children),
                    self.processes(),
                )
                if children:
                    told = must(["ps", "eww", "-o", "command=", "-p", str(children[0][0])])
                    for name, folder in (
                        ("VST_BUNDLE_DIR", self.resources),
                        ("VST_FFMPEG_DIR", self.resources / "ffmpeg"),
                    ):
                        self.report.check(
                            f"the window told the backend {name}", f"{name}={folder}" in told
                        )
                self.first_run_page()
            finally:
                if shell.poll() is None:
                    shell.terminate()
                    try:
                        shell.wait(30)
                    except subprocess.TimeoutExpired:
                        shell.kill()
        time.sleep(8)
        left = self.processes()
        self.report.check(
            "nothing from the app is left running after the window is ended", not left, left
        )
        for pid, _, _ in left:
            run(["kill", "-9", str(pid)])


def prove(dmg: Path, inputs: Path, work: Path, out: Path) -> int:
    sys.path.insert(0, str(ROOT))
    report = Report(out)
    work.mkdir(parents=True)
    report.say(must(["sw_vers"]).strip())
    for tool in ("ffmpeg", "ffprobe", "whisper-cli"):
        for folder in ("/opt/homebrew/bin", "/usr/local/bin"):
            report.check(
                f"no {tool} in {folder} that the app could borrow", not Path(folder, tool).exists()
            )
    proof = Proof(report, copy_out_of_dmg(report, dmg, work), inputs.resolve(), work.resolve())
    report.step("signature and contents", proof.signature)
    log = out / "backend.log"
    try:
        with backend(proof.resources, proof.work, log) as api:
            report.step("what the app says it has", lambda: proof.pages(api))
            report.step("model download", lambda: proof.download(api))
            report.step("transcribe and translate", lambda: proof.transcribe_and_translate(api))
            report.step("burned subtitles", lambda: proof.burn(api))
            report.step("other codecs", lambda: proof.other_codecs(api))
            report.step("downloaded runtimes", lambda: proof.downloaded_runtimes(api))
    except Exception:
        report.check("the backend inside the app starts", False)
        report.say(traceback.format_exc() + log.read_text(errors="replace")[-4000:])
    report.step("fonts", lambda: prove_fonts(report, proof.ffmpeg, proof.work / "fonts"))
    report.step("whisper-cli on its own", proof.whisper_directly)
    report.step("the window", proof.window)
    report.say(f"\n{report.failed} check(s) failed")
    return 1 if report.failed else 0


def fonts_only(dmg: Path, work: Path, out: Path) -> int:
    """The font check alone, for a second macOS release."""
    sys.path.insert(0, str(ROOT))
    report = Report(out)
    work.mkdir(parents=True)
    report.say(must(["sw_vers"]).strip())
    app = copy_out_of_dmg(report, dmg, work)
    ffmpeg = str(app / "Contents" / "Resources" / "ffmpeg" / "ffmpeg")
    report.step("fonts", lambda: prove_fonts(report, ffmpeg, work.resolve() / "fonts"))
    report.say(f"\n{report.failed} check(s) failed")
    return 1 if report.failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    sub = parser.add_subparsers(dest="what", required=True)
    inputs = sub.add_parser("inputs")
    inputs.add_argument("--ffmpeg", required=True)
    inputs.add_argument("--out", type=Path, required=True)
    app = sub.add_parser("app")
    for name in ("--dmg", "--inputs", "--work", "--out"):
        app.add_argument(name, type=Path, required=True)
    fonts = sub.add_parser("fonts")
    for name in ("--dmg", "--work", "--out"):
        fonts.add_argument(name, type=Path, required=True)
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        parser.error("this runs on a Mac")
    if args.what == "inputs":
        make_inputs(args.ffmpeg, cast("Path", args.out))
        return 0
    shutil.rmtree(args.work, ignore_errors=True)
    if args.what == "fonts":
        return fonts_only(args.dmg.resolve(), args.work, args.out.resolve())
    return prove(args.dmg.resolve(), args.inputs, args.work, args.out.resolve())


if __name__ == "__main__":
    sys.exit(main())
