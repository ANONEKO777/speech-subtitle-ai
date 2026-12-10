"""Proves on a GitHub ubuntu-22.04 runner that the built Linux app works, as installed.

    python scripts/linux/prove_bundle.py files    --root <resource folder>
    python scripts/linux/prove_bundle.py service  --root <resource folder> --work <folder>
    python scripts/linux/prove_bundle.py window   --command <program> --work <folder> --out <folder>

`files` checks what the app carries: the backend, FFmpeg with OpenH264 and no GPL part, both
whisper-cli copies, the Linux notices, and that every program and library in them runs on glibc 2.35
(Ubuntu 22.04, the oldest supported system). `service` starts the packaged backend the way the
shell does, asks it for its health and hardware, installs the three runtimes the first-run wizard
downloads, and runs whisper-cli and llama-server on Vulkan, which the runner provides on the CPU
(Mesa's lavapipe). `window` starts the app under Xvfb, waits for its window and its backend, and
saves a screenshot. A runner has no GPU and no person looking, so docs/LINUX.md says what this
cannot prove. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

GLIBC_MAX = (2, 35)
WHISPER = ("whispercpp-b5454-linux-vulkan", "whispercpp-b5454-linux-cpu")
DOWNLOADED = (
    "llama.cpp-b12068-linux-vulkan",
    "llama.cpp-b12068-linux-cpu",
    "crispasr-v0.8.49-linux-vulkan",
)
TINY = "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-tiny.en.bin"


class Failed(Exception):
    pass


def say(text: str) -> None:
    print(text, flush=True)


def run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=600, **kwargs)  # noqa: S603


def is_elf(path: Path) -> bool:
    with path.open("rb") as data:
        return data.read(4) == b"\x7fELF"


def glibc_needed(path: Path) -> tuple[int, ...]:
    out = run(["objdump", "-T", str(path)]).stdout
    found = {tuple(map(int, v.split("."))) for v in re.findall(r"GLIBC_(\d+(?:\.\d+)+)", out)}
    return max(found, default=())


def files(root: Path) -> None:
    backend = root / "backend" / "vst-backend"
    if not os.access(backend, os.X_OK):
        raise Failed(f"{backend} is missing or not executable")
    ffmpeg = root / "ffmpeg" / "ffmpeg"
    built = run([str(ffmpeg), "-hide_banner", "-buildconf"])
    if built.returncode != 0 or "--enable-version3" not in built.stdout:
        raise Failed(f"the app's ffmpeg does not start: {built.stderr[-400:]}")
    if re.search(r"--enable-(gpl|nonfree)\b", built.stdout):
        raise Failed("the app's ffmpeg has a GPL or nonfree part")
    if " libopenh264 " not in run([str(ffmpeg), "-hide_banner", "-encoders"]).stdout:
        raise Failed("the app's ffmpeg has no OpenH264 encoder")
    for name in ("ffprobe", "LICENSE-FFmpeg-LGPL-3.0.txt", "FFmpeg-external-libraries-linux.txt"):
        if not (root / "ffmpeg" / name).is_file():
            raise Failed(f"ffmpeg/{name} is missing")
    for runtime in WHISPER:
        program = root / "runtimes" / runtime / "whisper-cli"
        if run([str(program), "--help"]).returncode != 0:
            raise Failed(f"{program} does not start")
    if (root / "runtimes" / WHISPER[1] / "libggml-vulkan.so").exists():
        raise Failed("the CPU whisper-cli carries the Vulkan backend")
    notice = (root / "THIRD_PARTY.md").read_text(encoding="utf-8")
    if "Linux" not in notice or "ffmpeg.exe" in notice:
        raise Failed("THIRD_PARTY.md in the app is not the Linux notice")
    too_new: list[str] = []
    for folder in ("backend", "ffmpeg", "lib", "runtimes"):
        for path in sorted((root / folder).rglob("*")):
            if path.is_file() and not path.is_symlink() and is_elf(path):
                needed = glibc_needed(path)
                if needed > GLIBC_MAX:
                    too_new.append(
                        f"{path.relative_to(root)} needs GLIBC_{'.'.join(map(str, needed))}"
                    )
    if too_new:
        raise Failed("newer than glibc 2.35: " + "; ".join(too_new))
    say(f"ok files: backend, ffmpeg with OpenH264, two whisper-cli, glibc <= 2.35 in {root}")


class Service:
    def __init__(self, root: Path, data: Path) -> None:
        env = {**os.environ, "VST_BUNDLE_DIR": str(root), "VST_FFMPEG_DIR": str(root / "ffmpeg")}
        self.process = subprocess.Popen(  # noqa: S603
            [str(root / "backend" / "vst-backend"), "--user-data", str(data)],
            stdout=subprocess.PIPE,
            stderr=(data.parent / "service.log").open("w"),
            text=True,
            env=env,
        )
        assert self.process.stdout is not None
        said: list[str] = []
        match = None
        while match is None and len(said) < 200:
            line = self.process.stdout.readline()
            if not line:
                raise Failed(f"the backend ended before READY: {said[-5:]}")
            said.append(line.strip())
            match = re.fullmatch(r"READY port=(\d+) token=(\S+)", said[-1])
        if match is None:
            raise Failed(f"the backend did not say READY: {said[-5:]}")
        self.base, self.token = f"http://127.0.0.1:{match[1]}", match[2]
        # The shell keeps reading what the backend prints; a full pipe would stop it.
        threading.Thread(target=self.process.stdout.read, daemon=True).start()

    def ask(self, method: str, path: str) -> Any:
        request = urllib.request.Request(  # noqa: S310
            self.base + path, method=method, headers={"Authorization": f"Bearer {self.token}"}
        )
        with urllib.request.urlopen(request, timeout=60) as reply:  # noqa: S310
            return json.loads(reply.read())

    def wait_for(self, job_id: str) -> dict[str, Any]:
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            job = self.ask("GET", f"/api/downloads/{job_id}")
            if job["state"] in ("done", "failed", "cancelled"):
                return job
            time.sleep(2)
        raise Failed(f"job {job_id} did not finish in 10 minutes")

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait(timeout=30)


def service(root: Path, work: Path) -> None:
    data = work / "data"
    data.mkdir(parents=True, exist_ok=True)
    backend = Service(root, data)
    try:
        if backend.ask("GET", "/api/health") != {"status": "ok"}:
            raise Failed("the backend's health is not ok")
        hardware = backend.ask("GET", "/api/hardware")
        say(f"hardware: {json.dumps(hardware)[:600]}")
        if hardware["platform"] != "linux-x64":
            raise Failed(f"the backend thinks this is {hardware['platform']}")
        runtimes = {r["id"]: r for r in backend.ask("GET", "/api/runtimes")}
        if set(runtimes) != set(WHISPER + DOWNLOADED):
            raise Failed(f"the runtimes listed are not the Linux ones: {sorted(runtimes)}")
        for runtime in WHISPER:
            if runtimes[runtime]["state"] != "installed":
                raise Failed(f"{runtime} inside the app is {runtimes[runtime]['state']}")
        for runtime in DOWNLOADED:
            job = backend.wait_for(backend.ask("POST", f"/api/runtimes/{runtime}/install")["id"])
            if job["state"] != "done":
                raise Failed(f"installing {runtime} ended {job['state']}: {job.get('failure')}")
            say(f"ok installed {runtime}")
        runtimes = {r["id"]: r for r in backend.ask("GET", "/api/runtimes")}
    finally:
        backend.stop()

    # ggml passes over a Vulkan device that is a CPU unless it is named, and lavapipe is one; a PC
    # with a graphics card needs no such setting.
    os.environ["GGML_VK_VISIBLE_DEVICES"] = "0"
    llama = runtimes[DOWNLOADED[0]]["executable_path"]
    devices = run([llama, "--list-devices"])
    say(devices.stdout + devices.stderr)
    if "Vulkan0" not in devices.stdout + devices.stderr:
        raise Failed("llama-server lists no Vulkan device on lavapipe")
    crispasr = runtimes[DOWNLOADED[2]]["executable_path"]
    if run([crispasr, "--help"]).returncode != 0:
        raise Failed(f"{crispasr} does not start")

    model, audio = work / "ggml-tiny.en.bin", work / "tone.wav"
    if not model.is_file():
        urllib.request.urlretrieve(TINY, model)  # noqa: S310
    tone = ["-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-ar", "16000", "-ac", "1"]
    run(
        [str(root / "ffmpeg" / "ffmpeg"), "-y", "-hide_banner", *tone, str(audio)]
    ).check_returncode()
    for runtime, sign in zip(WHISPER, ("Vulkan0", None), strict=True):
        heard = run(
            [str(root / "runtimes" / runtime / "whisper-cli"), "-m", str(model), "-f", str(audio)]
        )
        said = heard.stdout + heard.stderr
        if heard.returncode != 0:
            raise Failed(f"{runtime} failed: {said[-800:]}")
        if sign and sign not in said:
            raise Failed(f"{runtime} did not use Vulkan: {said[-1500:]}")
        if not sign and "Vulkan" in said:
            raise Failed(f"{runtime} loaded Vulkan")
        say(f"ok {runtime} transcribed a tone{' on ' + sign if sign else ' on the CPU'}")


def window(command: list[str], work: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DISPLAY": ":99"}
    xvfb = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "1280x800x24"])  # noqa: S603, S607
    app = None
    try:
        time.sleep(2)
        log = (work / "app.log").open("w")
        app = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT)  # noqa: S603
        deadline, title = time.monotonic() + 90, None
        while time.monotonic() < deadline and title is None:
            time.sleep(3)
            tree = run(["xwininfo", "-root", "-tree"], env=env).stdout
            title = next((t for t in ("譯幕", "Yimu") if t in tree), None)
        if title is None:
            raise Failed("no window of the app appeared within 90 seconds")
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and run(["pgrep", "-f", "vst-backend"]).returncode != 0:
            time.sleep(2)
        if run(["pgrep", "-f", "vst-backend"]).returncode != 0:
            raise Failed("the app started no backend")
        time.sleep(20)  # the window loads its page and asks the backend
        if app.poll() is not None:
            raise Failed(f"the app ended with {app.returncode}")
        shot = out / "window.png"
        run(["import", "-window", "root", str(shot)], env=env).check_returncode()
        colors = int(run(["identify", "-format", "%k", str(shot)]).stdout or "0")
        say(f"window {title!r} is up, its backend runs, screenshot {shot} has {colors} colors")
        if colors < 64:
            raise Failed(f"the screenshot has {colors} colors: the page did not draw")
    finally:
        if app is not None:
            app.terminate()
            try:
                app.wait(timeout=20)
            except subprocess.TimeoutExpired:
                app.kill()
        run(["pkill", "-f", "vst-backend"])
        xvfb.terminate()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("check", choices=["files", "service", "window"])
    parser.add_argument("--root", type=Path)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--command", nargs="+")
    args = parser.parse_args(argv)
    try:
        if args.check == "files":
            files(args.root)
        elif args.check == "service":
            args.work.mkdir(parents=True, exist_ok=True)
            service(args.root, args.work)
        else:
            args.work.mkdir(parents=True, exist_ok=True)
            window(args.command, args.work, args.out)
    except (Failed, OSError, subprocess.SubprocessError, KeyError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
