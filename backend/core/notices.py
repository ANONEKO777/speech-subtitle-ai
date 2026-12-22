"""The backend sentences the window words in its own language.

A notice is `{code, params, message}`: a stable code, its parameters, and the complete English
sentence. The window words a code it knows from its catalog and shows `message` for one it does
not know, so a text is never blank.

A text that goes to the window can hold notices: it can be one, start with one (`OptionsError: ...`)
or quote one several times (a self-test result). So the sender keeps its English text and sends
the list of notices inside it, outermost first, in a field beside it (`error` and
`error_notices`). The window replaces each notice's `message` inside the text with its wording.

To add a sentence, add a `Template` below, raise it with `noticed`, run
`python scripts/export_notices.py`, and add `notice.<code>` to the four catalogs. The tests fail
until all of that is done.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from types import MappingProxyType
from typing import Any, Literal, Protocol, TypeVar, cast

ParamKind = Literal["text", "list", "language", "source", "clauses", "word"]
"""`text` is shown as it is. A `list` is joined with the separator of the language that shows it,
and `clauses`, a list of short sentences, with the stronger one (`; ` in English). A `language`
travels as its code, and the window names it, and so does a `source`, the language a video is
spoken in. A `word` is one of a fixed set of English words, such
as a batch item's state, that the window words from its catalog (`noticeWord.<word>`)."""

ParamValue = str | list[str]


class NamedLanguage(Protocol):
    @property
    def code(self) -> str: ...
    @property
    def name(self) -> str: ...


@dataclass(frozen=True, slots=True)
class Notice:
    code: str
    params: dict[str, ParamValue] = field(default_factory=dict[str, ParamValue])
    message: str = ""


@dataclass(frozen=True, slots=True)
class Template:
    code: str
    english: str
    params: Mapping[str, ParamKind]

    def __call__(self, **given: str | Sequence[str] | NamedLanguage) -> Notice:
        """The notice for these parameters, which must be exactly the template's."""
        if given.keys() != self.params.keys():
            raise TypeError(f"{self.code} takes {sorted(self.params)}, got {sorted(given)}")
        sent: dict[str, ParamValue] = {}
        shown: dict[str, str] = {}
        for name, kind in self.params.items():
            value = given[name]
            if kind in ("language", "source"):
                language = cast("NamedLanguage", value)
                sent[name], shown[name] = language.code, language.name
            elif kind in ("list", "clauses"):
                items = list(cast("Sequence[str]", value))
                sent[name], shown[name] = items, ("; " if kind == "clauses" else ", ").join(items)
            else:
                sent[name] = shown[name] = str(value)
        return Notice(self.code, sent, self.english.format_map(shown))


_REGISTRY: dict[str, Template] = {}
REGISTRY: Mapping[str, Template] = MappingProxyType(_REGISTRY)


def _template(code: str, english: str, /, **params: ParamKind) -> Template:
    if code in _REGISTRY:
        raise ValueError(f"the notice code {code!r} is registered twice")
    made = _REGISTRY[code] = Template(code, english, MappingProxyType(params))
    return made


_SUBTITLE_FILES_FINE = "Subtitle files (SRT, ASS) aren't affected, and you can still export them."

VC_RUNTIME_MISSING = _template(
    "runtime.vcMissing",
    "This computer doesn't have the Microsoft Visual C++ Redistributable (x64), so the speech "
    "recognition and translation programs can't start. Go to {url} to download and install "
    '"vc_redist.x64.exe", then try again.',
    url="text",
)
LOCAL_BUILD = _template(
    "runtime.localBuild",
    "There's no ready-made {engine} program to download for this platform, so you need to build "
    "it once on this computer. In the project folder, run {script} (the steps are in "
    "docs/MACOS.md). The built {program} goes in {folder}. The app also finds it on your PATH.",
    engine="text",
    script="text",
    program="text",
    folder="text",
)
FOUND_ELSEWHERE = _template(
    "runtime.foundElsewhere",
    "The app didn't delete {program}: it was found in {where}, not in the app's runtimes folder "
    "({folder}). To remove it, do that yourself (if you installed it with Homebrew, use brew "
    "uninstall).",
    program="text",
    where="text",
    folder="text",
)
INSIDE_THE_APP = _template(
    "runtime.insideTheApp",
    "The app didn't delete {program}: it came inside the app and is removed only with the app.",
    program="text",
)
NO_JAPANESE_FONT = _template(
    "fonts.noJapaneseWindows",
    "This computer has no font that can show Japanese subtitles (tried {fonts}), so burned-in "
    "Japanese would turn into empty boxes. Install a Japanese font (such as Yu Gothic or "
    'Meiryo) in "Settings > Personalization > Fonts", or add the Japanese supplemental fonts '
    'in "Settings > System > Optional features", then try again. ' + _SUBTITLE_FILES_FINE,
    fonts="list",
)
NO_JAPANESE_FONT_MACOS = _template(
    "fonts.noJapaneseMac",
    "This Mac has no font that can show Japanese subtitles (tried {fonts}), so burned-in "
    "Japanese would turn into empty boxes. Install a Japanese font (such as Hiragino Sans or "
    "Yu Gothic) with Font Book, then try again. " + _SUBTITLE_FILES_FINE,
    fonts="list",
)
NO_CHINESE_FONT = _template(
    "fonts.noChineseWindows",
    "This computer has no font that can show Chinese subtitles (tried {fonts}), so burned-in "
    "Chinese would turn into empty boxes. Install a Chinese font (such as Microsoft JhengHei or "
    'Microsoft YaHei) in "Settings > Personalization > Fonts", or add the Chinese supplemental '
    'fonts in "Settings > System > Optional features", then try again. ' + _SUBTITLE_FILES_FINE,
    fonts="list",
)
NO_JAPANESE_FONT_LINUX = _template(
    "fonts.noJapaneseLinux",
    "This computer has no font that can show Japanese subtitles (tried {fonts}), so burned-in "
    "Japanese would turn into empty boxes. Install the Noto CJK fonts (on Ubuntu or Debian, run "
    "sudo apt install fonts-noto-cjk in a terminal), then try again. " + _SUBTITLE_FILES_FINE,
    fonts="list",
)
NO_CHINESE_FONT_MACOS = _template(
    "fonts.noChineseMac",
    "This Mac has no font that can show Chinese subtitles (tried {fonts}), so burned-in "
    "Chinese would turn into empty boxes. Install a Chinese font (such as Heiti TC or "
    "Heiti SC) with Font Book, then try again. " + _SUBTITLE_FILES_FINE,
    fonts="list",
)
NO_CHINESE_FONT_LINUX = _template(
    "fonts.noChineseLinux",
    "This computer has no font that can show Chinese subtitles (tried {fonts}), so burned-in "
    "Chinese would turn into empty boxes. Install the Noto CJK fonts (on Ubuntu or Debian, run "
    "sudo apt install fonts-noto-cjk in a terminal), then try again. " + _SUBTITLE_FILES_FINE,
    fonts="list",
)
MISSING_GLYPHS = _template(
    "fonts.missingGlyphs",
    "The font {font} has no glyphs for these characters: {chars}. The burned-in subtitles would "
    "show empty boxes. Install a font that has these characters, then try again. "
    + _SUBTITLE_FILES_FINE,
    font="text",
    chars="text",
)
MISSING_TARGET_GLYPHS = _template(
    "fonts.missingTargetGlyphs",
    "The font {font} is missing glyphs that the {language} subtitles need: {chars}. The "
    "burned-in subtitles would show empty boxes. Install a font that supports {language}, then "
    "try again. " + _SUBTITLE_FILES_FINE,
    font="text",
    language="language",
    chars="text",
)
NO_TARGET_FONT = _template(
    "fonts.noTargetFont",
    "This computer has no font that can show {language} subtitles (tried {fonts}), so the "
    "burned-in subtitles would show empty boxes. Install a font that supports {language}, then "
    "try again. " + _SUBTITLE_FILES_FINE,
    language="language",
    fonts="list",
)
NO_H264_WINDOWS = _template(
    "render.noH264Windows",
    "Windows on this computer has no H.264 encoder, so the subtitles can't be burned into the "
    'video. In "Settings > System > Optional features", install "Media Feature Pack" (only '
    "Windows N and KN editions need it), or run Windows Update, then try again. "
    + _SUBTITLE_FILES_FINE,
)
NO_H264_MACOS = _template(
    "render.noH264Mac",
    "The ffmpeg on this Mac has no usable H.264 encoder, so the subtitles can't be burned into "
    "the video. In Terminal, run brew install ffmpeg to install the full ffmpeg, then try "
    "again. " + _SUBTITLE_FILES_FINE,
)
NO_H264_MAC_BUNDLED = _template(
    "render.noH264MacBundled",
    "This Mac's H.264 encoder (VideoToolbox) didn't start, so the subtitles can't be burned into "
    "the video. Restart the Mac and try again. If it still fails, update macOS. "
    + _SUBTITLE_FILES_FINE,
)
NO_H264_LINUX = _template(
    "render.noH264Linux",
    "The ffmpeg on this computer has no usable H.264 encoder (libx264 or OpenH264), so the "
    "subtitles can't be burned into the video. Install an ffmpeg that has one, or use the ffmpeg "
    "that comes with the app, then try again. " + _SUBTITLE_FILES_FINE,
)
UNSUPPORTED_PLATFORM = _template(
    "platform.unsupported",
    "This app runs only on Windows (64-bit), on Macs with Apple silicon (M1 or later) and on "
    "64-bit Linux for Intel or AMD processors (x86_64). This computer is {system} {machine}. "
    "Intel Macs and Linux on ARM aren't supported yet.",
    system="text",
    machine="text",
)
CLOUD_KEY_UNAVAILABLE = _template(
    "secrets.cloudKeyUnavailable",
    "This version can't save a cloud API key on a Mac yet. Use the local model (the default) or "
    "Ollama instead. Saving cloud keys will come later.",
)

# Why a profile was chosen (`manager/profiles.py`). The block has one sentence on each line, so each
# line is a whole notice. The padding after the colon lines the English up in its fixed-width box.
PROFILE_LABELS: Mapping[str, Template] = MappingProxyType(
    {
        name: _template(f"profile.label.{name}", english)
        for name, english in (
            ("gpu-24gb", "24 GB VRAM, default"),
            ("gpu-8gb", "8 GB VRAM"),
            ("cpu", "CPU only, no GPU acceleration"),
            ("metal-32gb", "Apple silicon, 32 GB or more, one model at a time"),
            (
                "metal-32gb-parallel",
                "Apple silicon, 32 GB or more, one model at a time, same as the default",
            ),
            ("metal-16gb", "Apple silicon, 16 GB"),
            ("apple-cpu", "Apple silicon, CPU only, no GPU acceleration"),
        )
    }
)
"""A profile's name. It is also its `label`, so the line that quotes it gets it worded too."""
PROFILE_LINE = _template(
    "profile.line", "Profile:       {profile} ({label})", profile="word", label="text"
)


def _why(code: str, reason: str) -> Template:
    return _template(f"profile.why.{code}", f"Why:           {reason}")


WHY_VRAM_FITS = _why("vramFits", "The GPU has enough VRAM for this profile.")
WHY_NO_NVIDIA_GPU = _why("noNvidiaGpu", "No NVIDIA GPU was found, so GPU runtimes are not used.")
WHY_GPU_PROBE_FAILED = _why(
    "gpuProbeFailed",
    "The graphics card could not be checked (nvidia-smi did not answer), so GPU runtimes are "
    "not used.",
)
WHY_NO_GPU_LINUX = _why(
    "noGpuLinux",
    "No NVIDIA or AMD GPU was found (an Intel GPU is not detected), so GPU runtimes are not used.",
)
WHY_GPU_PROBE_FAILED_LINUX = _why(
    "gpuProbeFailedLinux",
    "The graphics card could not be checked (nvidia-smi did not answer and no AMD card was "
    "found), so GPU runtimes are not used.",
)
WHY_VRAM_UNKNOWN = _why("vramUnknown", "An NVIDIA GPU was found but its VRAM could not be read.")
WHY_VRAM_TOO_SMALL = _why(
    "vramTooSmall", "The GPU has less VRAM than the smallest GPU profile needs."
)
WHY_USER_CHOICE = _why("userChoice", "You chose this profile.")
WHY_MEMORY_FITS = _why(
    "memoryFits", "This profile was chosen by the Mac's unified memory size, not by a measurement."
)
WHY_MEMORY_UNKNOWN = _why("memoryUnknown", "The Mac's memory size could not be read.")
WHY_MEMORY_TOO_SMALL = _why(
    "memoryTooSmall", "The Mac has less memory than the smallest Metal profile needs."
)
DRIVER_TOO_OLD = _template(
    "profile.driverTooOld",
    "Driver:        {installed} is too old for the {profile} profile. Update the NVIDIA driver "
    "to {required} or newer. The CUDA Toolkit is not needed.",
    installed="text",
    profile="word",
    required="text",
)


def _stage_template(code: str, start: str) -> Template:
    return _template(
        f"profile.{code}",
        start + "{model} via {engine} ({runtime}) on {device}",
        model="text",
        engine="text",
        runtime="text",
        device="text",
    )


ASR_LINE = _stage_template("asr", "ASR:           ")
ASR_FALLBACK_LINE = _stage_template("asrFallback", "ASR fallback:  ")
LLM_LINE = _stage_template("llm", "Local LLM:     ")
ASR_FALLBACK_BLOCKED = _template(
    "profile.asrFallbackBlocked",
    "ASR fallback:  unavailable, driver {installed} < {required}; update the NVIDIA driver "
    "(CUDA Toolkit not needed)",
    installed="text",
    required="text",
)
ONE_STAGE_AT_A_TIME = _template(
    "profile.oneAtATime",
    "Stages:        run one after the other; the ASR exits before the LLM loads",
)
LLM_CONTEXT_CAPPED = _template(
    "profile.llmContext", "LLM context:   capped at {tokens} tokens", tokens="text"
)
LOW_RAM = _template(
    "profile.lowRam",
    "RAM warning:   {installed} MiB is below the {recommended} MiB the local 8B model needs; "
    "use a cloud LLM or expect swapping",
    installed="text",
    recommended="text",
)
CLOUD_LLM_RECOMMENDED = _template(
    "profile.cloudRecommended", "Cloud LLM:     recommended, only after you opt in"
)
CLOUD_LLM_OPTIONAL = _template("profile.cloudOptional", "Cloud LLM:     optional")

# The self-test (`manager/selftest.py`): a program that did not run, what each stage said, and the
# sentences around them. A wrapper quotes the stage sentences in a text parameter, and the window
# words them because each is a notice of its own, listed after the wrapper.
PROGRAM_CANNOT_START = _template(
    "program.cannotStart", "cannot start {program}: {error}", program="text", error="text"
)
PROGRAM_TIMED_OUT = _template(
    "program.timedOut", "{program} did not finish in {seconds} s", program="text", seconds="text"
)
PROGRAM_EXITED = _template(
    "selftest.exited",
    "{program} exited with code {code}: {output}",
    program="text",
    code="text",
    output="text",
)
PROGRAM_EXITED_SILENT = _template(
    "selftest.exitedSilent",
    "{program} exited with code {code}: no output",
    program="text",
    code="text",
)
ASR_STAGE_FAILED = _template(
    "selftest.asrFailed", "ASR ({runtime}): {detail}", runtime="text", detail="text"
)
LLM_STAGE_FAILED = _template(
    "selftest.llmFailed", "LLM ({runtime}): {detail}", runtime="text", detail="text"
)
SIMULATED_CUDA_FAILURE = _template(
    "selftest.simulated", "CUDA failed to initialise (simulated by {variable})", variable="text"
)
WHISPER_USED_THE_CPU = _template(
    "selftest.whisperUsedCpu", "whisper.cpp ran without the CUDA backend and used the CPU instead"
)
NO_CUDA_DEVICE = _template("selftest.noCudaDevice", "llama-server lists no CUDA device")
WHISPER_USED_THE_CPU_VULKAN = _template(
    "selftest.whisperUsedCpuVulkan",
    "whisper.cpp ran without the Vulkan backend and used the CPU instead",
)
NO_VULKAN_DEVICE = _template("selftest.noVulkanDevice", "llama-server lists no Vulkan device")
SEES_VULKAN = _template("selftest.vulkanSeen", "llama-server sees a Vulkan device")
HEARD_SILENCE = _template("selftest.asrNote", "transcribed one second of silence")
SEES_CUDA = _template("selftest.cudaSeen", "llama-server sees a CUDA device")
LLAMA_STARTS = _template("selftest.llamaStarts", "llama-server starts")
STAGE_NOT_INSTALLED = _template("selftest.notInstalled", "not installed: {missing}", missing="list")
SELFTEST_PASSED = _template("selftest.passed", "Self-test passed on {device}.", device="text")
SELFTEST_FAILED = _template("selftest.failed", "Self-test failed: {failures}.", failures="clauses")
_FELL_BACK = "The GPU backend failed: {failures}. The CPU backend is used instead."
GPU_FELL_BACK = _template("selftest.gpuFellBack", _FELL_BACK, failures="clauses")
FELL_BACK_AND_PASSED = _template(
    "selftest.fellBackPassed", _FELL_BACK + " The CPU self-test passed.", failures="clauses"
)
FELL_BACK_AND_UNUSABLE = _template(
    "selftest.fellBackUnusable",
    _FELL_BACK + " The CPU backend is not usable either: {cpuFailures}.",
    failures="clauses",
    cpuFailures="clauses",
)
NO_CPU_FALLBACK = _template(
    "selftest.noCpuRuntime",
    "GPU failed and the CPU runtime is not installed. GPU: {failures}. Download {download} to "
    "have a CPU fallback.",
    failures="clauses",
    download="list",
)

# The update check (`manager/updates.py`): the summary, each item's state, and why a remote
# registry could not be read.
UPDATES_AVAILABLE = _template("updates.available", "Updates available for {assets}.", assets="list")
UPDATES_ALL_MATCH = _template(
    "updates.allMatch", "Everything installed matches the remote registry at {url}.", url="text"
)
UPDATES_NO_REMOTE = _template(
    "updates.noRemote",
    "No remote registry is configured; compared with the registry shipped with this app.",
)
ITEM_NOT_INSTALLED = _template("updates.itemNotInstalled", "not installed")
# A model row has Verify and Re-download, a runtime row only Re-download, so each names its own.
_COMPARE = "; verify or re-download it to compare with registry version {version}"
_COMPARE_RUNTIME = "; re-download it to compare with registry version {version}"
_CHECK_FAILED, _UNRECORDED = (
    "installed, but its last check failed",
    "installed, but its version was not recorded",
)
ITEM_CHECK_FAILED = _template("updates.itemCheckFailed", _CHECK_FAILED + _COMPARE, version="text")
ITEM_UNRECORDED = _template("updates.itemUnrecorded", _UNRECORDED + _COMPARE, version="text")
RUNTIME_CHECK_FAILED = _template(
    "updates.runtimeCheckFailed", _CHECK_FAILED + _COMPARE_RUNTIME, version="text"
)
RUNTIME_UNRECORDED = _template(
    "updates.runtimeUnrecorded", _UNRECORDED + _COMPARE_RUNTIME, version="text"
)
# A runtime built on the machine has no download, so its row has no Re-download.
LOCAL_BUILD_UNTRACKED = _template(
    "updates.localBuild",
    "built on this computer, so the app does not track its version; to get a newer version, "
    "run {script} again",
    script="text",
)
LOCAL_BUILD_ELSEWHERE_UNTRACKED = _template(
    "updates.localBuildElsewhere",
    "found on your PATH or in a Homebrew folder, not built by the app, so the app does not track "
    "its version",
)
PROGRAM_IN_APP_UNTRACKED = _template(
    "updates.inTheApp",
    "came inside the app, so it has no update check of its own; a newer version of the app brings "
    "a newer one",
)
ITEM_MATCHES_REMOTE = _template(
    "updates.itemMatchesRemote",
    "registry version {version} installed, remote registry {url} agrees",
    version="text",
    url="text",
)
ITEM_MATCHES_BUNDLE = _template(
    "updates.itemNoRemote",
    "registry version {version} installed, no remote configured",
    version="text",
)
ITEM_NEEDS_APP = _template(
    "updates.itemNeedsApp",
    "installed {installed}, remote registry lists {remote}; this app ships {shipped}, so "
    "update the app to get it",
    installed="text",
    remote="text",
    shipped="text",
)
ITEM_OLDER = _template(
    "updates.itemOlder",
    "installed {installed}, the registry has {available}",
    installed="text",
    available="text",
)
_UNREADABLE = "could not read the registry at {url}: "
REGISTRY_HTTP = _template(
    "updates.readHttp", _UNREADABLE + "HTTP {status}", url="text", status="text"
)
REGISTRY_UNREACHABLE = _template(
    "updates.readConnect", _UNREADABLE + "cannot connect ({reason})", url="text", reason="text"
)
REGISTRY_INVALID = _template(
    "updates.readInvalid",
    _UNREADABLE + "it is not a valid registry ({error})",
    url="text",
    error="text",
)
REGISTRY_UNREADABLE = _template(
    "updates.readFailed", _UNREADABLE + "{error}", url="text", error="text"
)

# Downloads (`manager/download.py`): why one failed. A file another program holds is also what
# any route answers (`api/deps.py`).
NOT_ENOUGH_SPACE = _template(
    "download.noSpace",
    "Not enough free disk space on {folder}: need {needed} more, {free} is free.",
    folder="text",
    needed="text",
    free="text",
)
DOWNLOAD_HTTP = _template(
    "download.http", "{url} answered HTTP {status}", url="text", status="text"
)
WRONG_SIZE = _template(
    "download.wrongSize",
    "{url} sends {sent} bytes, expected {expected}",
    url="text",
    sent="text",
    expected="text",
)
_IS_LOCKED = (
    " is locked by another program. Close the program that holds it, such as a running "
    "transcription or LLM server, a command window or a File Explorer window open in that "
    "folder, then try again."
)
LOCKED = _template("download.locked", "{path}" + _IS_LOCKED, path="text")
LOCKED_WHILE_MOVING = _template(
    "download.lockedMoving",
    "{path} (while moving it to {target})" + _IS_LOCKED,
    path="text",
    target="text",
)
LOCKED_SOMEWHERE = _template(
    "download.lockedUnknown", "a file or folder of the runtime or model" + _IS_LOCKED
)
UNPACK_HELD = _template(
    "download.unpackHeld",
    "Windows would not move the unpacked program to {target} for {seconds} seconds, because "
    "another program, such as a virus scanner, still had one of the new files open. Wait a "
    "minute, then download it again. The downloaded file is kept, so it is not fetched twice. "
    "If it fails again, restart the computer and download it once more.",
    target="text",
    seconds="text",
)
READ_ONLY = _template(
    "download.readOnly",
    "{path} is read-only. Clear the read-only setting in its properties, then try again.",
    path="text",
)
DISK_WRITE_FAILED = _template("download.writeFailed", "disk write failed: {error}", error="text")
DOWNLOAD_INTERRUPTED = _template(
    "download.interrupted",
    "Download interrupted and not recovered after {retries} retries ({reason}). The partial "
    "file is kept; start the download again to continue.",
    retries="text",
    reason="text",
)
DOWNLOAD_UNREACHABLE = _template(
    "download.unreachable", "cannot reach {host}: {error}", host="text", error="text"
)
DOWNLOAD_WAITING = _template(
    "download.waiting",
    "No data is arriving ({reason}). Check the network connection. The app keeps trying "
    "(retry {attempt} of {max}).",
    reason="text",
    attempt="text",
    max="text",
)
RESUME_REFUSED = _template("download.rangeRefused", "server refused the resume range, restarting")
CONNECTION_CUT = _template("download.cutShort", "connection closed before the whole file arrived")
HASH_MISMATCH = _template(
    "download.hashMismatch",
    "{file} failed its SHA256 check (expected {expected}, got {actual}); the download was deleted.",
    file="text",
    expected="text",
    actual="text",
)
UNSAFE_PATH = _template("download.unsafePath", "unsafe path in archive: {name}", name="text")
UNSAFE_LINK = _template(
    "download.unsafeLink", "unsafe link in archive: {name} -> {target}", name="text", target="text"
)
UNSAFE_LINK_ENTRY = _template(
    "download.unsafeLinkEntry", "unsafe link in archive: {name}", name="text"
)
UNSUPPORTED_ENTRY = _template(
    "download.unsupportedEntry", "unsupported entry in archive: {name}", name="text"
)
LINK_TO_NOTHING = _template(
    "download.missingLinkTarget", "link to a missing file: {name}", name="text"
)
ARCHIVE_LACKS_PROGRAM = _template(
    "download.noEntryPoint", "archive does not contain {file}", file="text"
)

# A run that failed. The audio step (`core/audio.py`).
_FIND_FFMPEG = "{tool} was not found. Install "
TOOL_MISSING = _template(
    "audio.toolMissing",
    _FIND_FFMPEG + "ffmpeg, add it to PATH, or set {variable}.",
    tool="text",
    variable="text",
)
TOOL_MISSING_MAC = _template(
    "audio.toolMissingMac",
    _FIND_FFMPEG + "it with `brew install ffmpeg`, or set {variable}.",
    tool="text",
    variable="text",
)
TOOL_TIMED_OUT = _template(
    "audio.toolTimedOut",
    "{tool} on {video} did not finish in {seconds} s; stopped it",
    tool="text",
    video="text",
    seconds="text",
)
WAV_WRONG_FORMAT = _template(
    "audio.wrongFormat", "{file} is not 16 kHz mono 16-bit PCM", file="text"
)
WAV_UNREADABLE = _template(
    "audio.unreadableWav", "{file} is not a readable wav file: {error}", file="text", error="text"
)
WAV_NO_DATA = _template(
    "audio.noDataChunk", "{file} is not a readable wav file: no data chunk", file="text"
)
WAV_CUT_SHORT = _template(
    "audio.wavCutShort",
    "{file} is cut short: {actual} bytes, its header promises {promised}",
    file="text",
    actual="text",
    promised="text",
)
PROBE_FAILED = _template(
    "audio.probeFailed", "ffprobe could not read {video}: {detail}", video="text", detail="text"
)
NO_AUDIO_TRACK = _template("audio.noAudioTrack", "{video} has no audio track", video="text")
_STOPPED = "ffmpeg stopped on {video} (exit code {status}): "
FFMPEG_STOPPED = _template(
    "audio.ffmpegStopped", _STOPPED + "{detail}", video="text", status="text", detail="text"
)
FFMPEG_STOPPED_SILENTLY = _template(
    "audio.ffmpegStoppedSilent",
    _STOPPED + "no error output, so it was probably killed or ran out of memory",
    video="text",
    status="text",
)
VIDEO_NOT_FOUND = _template("audio.videoNotFound", "video not found: {video}", video="text")

# The video of a job or a batch item, and the batch itself (`api/jobs.py`, `core/queue_runner.py`).
VIDEO_GONE = _template("video.gone", "the video is gone: {video}", video="text")
BATCH_CRASHED = _template("queue.crashed", "the batch crashed")
NO_SPEECH = _template("pipeline.noSpeech", "the ASR engine found no speech in this audio")

# Speech recognition (`engines/`).
_OUTPUT = "engine output {file} "
ENGINE_OUTPUT_MISSING = _template(
    "engine.outputMissing", _OUTPUT + "was not written: {error}", file="text", error="text"
)
ENGINE_OUTPUT_NOT_UTF8 = _template(
    "engine.outputNotUtf8", _OUTPUT + "is not valid UTF-8 at byte {byte}", file="text", byte="text"
)
ENGINE_OUTPUT_NOT_JSON = _template(
    "engine.outputNotJson", _OUTPUT + "is not valid JSON: {error}", file="text", error="text"
)
ENGINE_OUTPUT_NOT_OBJECT = _template(
    "engine.outputNotObject", _OUTPUT + "is not a JSON object", file="text"
)
ENGINE_FILE_MISSING: Mapping[str, Template] = MappingProxyType(
    {
        label: _template(
            f"engine.{code}Missing", "{engine}: " + label + " not found: {path}",
            engine="text", path="text",
        )
        for label, code in (("binary", "program"), ("model", "model"), ("aligner", "aligner"))
    }
)  # fmt: skip
"""By the name of the file in `SubprocessEngine.required_files`."""
ENGINE_UNOPENABLE_PATH = _template(
    "engine.unopenablePath",
    "{engine} cannot open this file; rename it and its folders using only English letters, "
    "digits and spaces: {path}",
    engine="text",
    path="text",
)
ENGINE_CANNOT_START = _template(
    "engine.cannotStart",
    "{engine}: cannot start {program}: {error}",
    engine="text",
    program="text",
    error="text",
)
ENGINE_TIMED_OUT = _template(
    "engine.timedOut", "{engine} did not finish in {seconds} s", engine="text", seconds="text"
)
ENGINE_EXITED = _template(
    "engine.exited",
    "{engine} exited with code {status}: {output}",
    engine="text",
    status="text",
    output="text",
)
ENGINE_EXITED_SILENTLY = _template(
    "engine.exitedSilent",
    "{engine} exited with code {status}: no output",
    engine="text",
    status="text",
)
BAD_WHISPER_JSON = _template(
    "engine.badWhisperJson",
    "unexpected whisper.cpp JSON in {file}: {error}",
    file="text",
    error="text",
)
BAD_CRISPASR_JSON = _template(
    "engine.badCrispJson", "unexpected CrispASR JSON in {file}: {error}", file="text", error="text"
)

# The built-in LLM server (`llm/local_server.py`) and the chat endpoint (`llm/client.py`).
SERVER_PROGRAM_MISSING = _template(
    "server.programMissing", "llama-server not found: {path}", path="text"
)
SERVER_MODEL_MISSING = _template("server.modelMissing", "LLM model not found: {path}", path="text")
SERVER_EXITED = _template(
    "server.exited",
    "llama-server exited with code {status}; see {log}",
    status="text",
    log="text",
)
SERVER_NOT_READY = _template(
    "server.notReady",
    "llama-server was not ready after {seconds} s; see {log}",
    seconds="text",
    log="text",
)
_NO_COMPLETION = "{url} did not return a chat completion: "
LLM_REPLY_NOT_JSON = _template(
    "llm.notJson", _NO_COMPLETION + "body is not JSON ({error})", url="text", error="text"
)
LLM_REPLY_NO_CONTENT = _template(
    "llm.noContent", _NO_COMPLETION + "no choices[0].message.content string", url="text"
)
LLM_REDIRECTED = _template(
    "llm.redirected",
    "{url} redirected to {location}; redirects are not followed",
    url="text",
    location="text",
)
LLM_HTTP = _template(
    "llm.http", "{url} answered HTTP {status}: {detail}", url="text", status="text", detail="text"
)
LLM_TIMED_OUT = _template(
    "llm.timedOut", "no answer from {url} within {seconds} s", url="text", seconds="text"
)
LLM_UNREACHABLE = _template(
    "llm.unreachable",
    "cannot reach the LLM server at {url}: {reason}",
    url="text",
    reason="text",
)
LLM_KEY_UNSENDABLE = _template(
    "llm.keyUnsendable",
    "the API key holds a space, a line break or another character that cannot be sent; "
    "enter the key again",
)

# Translation and the summary. A `reason` or `reply` is what the check of the model's answer said
# back to the model, shown as it is.
CUE_NOT_TRANSLATED = _template(
    "translate.cueFailed",
    "cue {cue} could not be translated after {attempts} attempts: {reason}",
    cue="text",
    attempts="text",
    reason="text",
)
CANNOT_RESUME = _template(
    "translate.cannotResume",
    "{file}: cannot resume from this file ({error})",
    file="text",
    error="text",
)
SUMMARY_TOO_LARGE = _template(
    "summary.tooLarge",
    "{label} needs about {tokens} tokens, over {limit} of the {context} token context",
    label="text",
    tokens="text",
    limit="text",
    context="text",
)
SUMMARY_NOT_WRITTEN = _template(
    "summary.notWritten",
    "the summary could not be written: {reason}; the last reply: {reply}",
    reason="text",
    reply="text",
)
SUMMARY_NO_TEXT = _template("summary.noText", "the transcript has no text to summarise")
SUMMARY_NO_PART = _template("summary.noPart", "no part of the talk could be summarised")


SERVICE_DATA_IN_USE = _template(
    "service.dataInUse",
    "another copy of the app or its background service is already using the data folder "
    "{folder}; close it, then open the app again",
    folder="text",
)
STORAGE_SET_ASIDE = _template(
    "storage.setAside",
    "{file} could not be read, so it was moved to {moved} and the default settings are used: "
    "the models folder is the default one and no download mirror is set. If you had moved the "
    "models folder, choose it again in Settings. The reason: {error}",
    file="text",
    moved="text",
    error="text",
)
STORAGE_PARTLY_KEPT = _template(
    "storage.partlyKept",
    "some entries in {file} could not be used and were left out: {dropped}. The original was "
    "moved to {moved}, and a new file keeps the other settings.",
    file="text",
    moved="text",
    dropped="list",
)
STORAGE_FOLDER_LOST = _template(
    "storage.folderLost",
    "{file} named the models folder {folder}, which could not be kept, so the default models "
    "folder is used. If your models are in that folder, choose it again in Settings.",
    file="text",
    folder="text",
)
SERVICE_DATA_UNUSABLE = _template(
    "service.dataUnusable",
    "the data folder {folder} cannot be used: {error}",
    folder="text",
    error="text",
)
QUEUE_CANNOT_SET_ASIDE = _template(
    "queue.cannotSetAside",
    "the processing queue {file} is damaged and could not be moved aside: {error}. Close any "
    "program that holds the file, then open the app again.",
    file="text",
    error="text",
)
QUEUE_SET_ASIDE = _template(
    "queue.setAside",
    "the processing queue {file} was damaged, so it was moved to {moved} and a new, empty queue "
    "was started. Projects and subtitles are not touched; add any video that was still waiting "
    "again. The reason: {error}",
    file="text",
    moved="text",
    error="text",
)
PLAYLISTS_CANNOT_SET_ASIDE = _template(
    "playlists.cannotSetAside",
    "the playlists file {file} is damaged and could not be moved aside: {error}. Close any "
    "program that holds the file, then open the app again.",
    file="text",
    error="text",
)
PLAYLISTS_SET_ASIDE = _template(
    "playlists.setAside",
    "the playlists file {file} was damaged, so it was moved to {moved} and the app started with "
    "no playlists. Videos and subtitles are not touched. The reason: {error}",
    file="text",
    moved="text",
    error="text",
)
UNKNOWN_PLAYLIST = _template(
    "playlists.unknown",
    "There is no playlist {id}. It may have been deleted.",
    id="text",
)
PLAYLIST_NAME_TAKEN = _template(
    "playlists.nameTaken",
    'A playlist named "{name}" already exists. Choose another name.',
    name="text",
)
PLAYLIST_NOT_JOINED = _template(
    "playlists.notJoined",
    "{video} is processed, but it could not be added to its playlist: {error}. It is in the "
    "library. The app tries to add it again the next time it starts.",
    video="text",
    error="text",
)
QUEUE_ROWS_UNREADABLE = _template(
    "queue.rowsUnreadable",
    "Entries in the processing queue {file} that could not be read: {count}. They are not listed "
    "and will not run. They stay in the file as they are, and projects and subtitles are not "
    "touched. Add any video that is missing from the queue again.",
    file="text",
    count="text",
)


RUN_FOLDER_NOT_A_PROJECT = _template(
    "run.folderNotAProject",
    "{folder} has no project.json and already holds {files}, which a run would replace, so "
    "nothing was done. Choose an empty folder or a project folder.",
    folder="text",
    files="list",
)
RUN_SOURCE_SUBS_MISSING = _template(
    "run.sourceSubsMissing",
    "{file} is missing. This video already has a translation, so speech recognition was not run "
    "again and nothing was changed. Put the file back, or run speech recognition again on this "
    "video.",
    file="text",
)
RERUN_FILES_IN_USE = _template(
    "rerun.filesInUse",
    "A file in {folder} could not be moved or replaced, so the change was not made and the current "
    "subtitles are as they were. Another program may have the file open, or the file may be "
    "read-only. Close that program or turn off read-only, then try again. ({error})",
    folder="text",
    error="text",
)
RERUN_NO_SPACE = _template(
    "rerun.noSpace",
    "There is not enough free space to run speech recognition again: about {needed} MB are needed "
    "on the disk that holds your projects, and {free} MB are free. Nothing was changed. Free some "
    "space, then try again.",
    needed="text",
    free="text",
)
RERUN_NO_BACKUP = _template(
    "rerun.noBackup",
    "There are no earlier subtitles to put back for this video. Nothing was changed.",
)
RERUN_BACKUP_CHANGED = _template(
    "rerun.backupChanged",
    "The earlier subtitles are not the ones that were shown, for example because they were already "
    "put back. Nothing was changed. Open the video again to see what it has now.",
)
REDO_NO_SPEECH = _template(
    "redo.noSpeech",
    "No speech was found in this part, so its subtitles were left as they were.",
)
REDO_RANGE_BAD = _template(
    "redo.rangeBad",
    "The part from {start} to {end} is not a part of this video. Choose a start before the end, "
    "inside the video.",
    start="text",
    end="text",
)
REDO_RANGE_SHORT = _template(
    "redo.rangeShort",
    "The part from {start} to {end} is too short to recognize again. Choose a part of at least "
    "1 second.",
    start="text",
    end="text",
)
REDO_NO_UNDO = _template(
    "redo.noUndo",
    "There is no recognized part to put back for this video, or the subtitles were changed after "
    "it. Nothing was changed.",
)
RERUN_SWAP_NO_SPACE = _template(
    "rerun.swapNoSpace",
    "The disk that holds your projects is full, so the change was not made and the current "
    "subtitles are as they were. Free some space, then try again. ({error})",
    error="text",
)
RUN_INPUT_IS_OUTPUT = _template(
    "run.inputIsOutput",
    "{input} is one of the files a run writes in {folder}, so nothing was done. Choose another "
    "project folder.",
    input="text",
    folder="text",
)


# Refusals before a run (`manager/resolve.py`, `main.py`): a program or model that is not there,
# a choice this computer cannot run, a saved key that cannot be read.
def _not_found(code: str, what: str) -> Template:
    return _template(f"resolve.{code}", what + " not found: {path}", path="text")


def _engine_file_not_found(code: str, what: str) -> Template:
    return _template(
        f"resolve.{code}", "{engine} " + what + " not found: {path}", engine="text", path="text"
    )


ASR_PROGRAM_NOT_FOUND = _engine_file_not_found("programMissing", "program")
ASR_MODEL_NOT_FOUND = _engine_file_not_found("modelMissing", "model")
ASR_ALIGNER_NOT_FOUND = _engine_file_not_found("alignerMissing", "aligner model")
VAD_DAMAGED = _template(
    "resolve.vadDamaged",
    "the VAD model {path} could not be loaded, so it may be damaged: {error}",
    path="text",
    error="text",
)
VAD_NOT_FOUND = _not_found("vadMissing", "VAD model")
VAD_NOT_FOUND_HINT = _not_found("vadMissingHint", "VAD model (see --vad-model)")
LLAMA_SERVER_NOT_FOUND = _not_found("serverMissing", "llama-server program (see --llama-server)")
LLM_FILE_NOT_FOUND = _not_found("llmFileMissing", "LLM model file")
LLM_MODEL_NOT_FOUND = _template(
    "resolve.llmModelMissing", "LLM model {model} not found: {path}", model="text", path="text"
)
# Only the talk in Japanese and English names its own engine (`tests/test_notices_w4b.py`).
_MIXED_NEEDS = "Japanese and English talks need the Qwen3-ASR engine, which "
MIXED_HAS_NO_CPU_BUILD = _template(
    "resolve.mixedNoCpu",
    _MIXED_NEEDS + "has no CPU build. Turn off CPU mode, or choose one language",
)
MIXED_NOT_INSTALLED = _template(
    "resolve.mixedNotInstalled",
    _MIXED_NEEDS + "is installed only with the 24 GB profile: {detail}",
    detail="text",
)
SAVED_KEY_UNREADABLE = _template(
    "resolve.keyUnreadable", "cannot read the saved API key: {error}", error="text"
)
KEY_FOR_OTHER_ADDRESS = _template(
    "refuse.keyForOtherAddress",
    "the saved cloud API key was not entered for {url}, so it is not sent there; enter the key "
    "for this address again in Settings",
    url="text",
)

# W4b part 2. Each group is in its own block, so the part 1 fix round and this one merge cleanly.

# The batch (`core/queue_runner.py`, `core/queue_store.py`, `api/queue.py`): a file that was not
# added, and a command the item's state refuses. The window calls the queue a batch.
BATCH_NOT_A_FOLDER = _template("batch.notAFolder", "not a folder")
BATCH_FOLDER_SLOW = _template(
    "batch.folderSlow", "the folder did not answer within {seconds} s", seconds="text"
)
BATCH_FOLDER_UNREADABLE = _template(
    "batch.folderUnreadable", "the folder could not be read: {error}", error="text"
)
BATCH_BAD_NAME = _template(
    "batch.badName", "the file name holds characters that cannot be stored; rename the file"
)
BATCH_NOT_A_FILE = _template("batch.notAFile", "not an existing file with an absolute path")
BATCH_NOT_MEDIA = _template("batch.notMedia", "not a media file extension")
BATCH_ALREADY_IN = _template(
    "batch.alreadyIn", "already in the batch as {item} ({state})", item="text", state="word"
)
BATCH_NOTHING_GIVEN = _template("batch.nothingGiven", "give at least one item or folder")
BATCH_BAD_ORDER = _template("batch.badOrder", "the order must list each known item once")
BATCH_CANNOT_PAUSE = _template(
    "batch.cannotPause", "cannot pause an item that is {state}", state="word"
)
BATCH_CANNOT_RESUME = _template(
    "batch.cannotResume", "cannot resume an item that is {state}", state="word"
)
BATCH_CANNOT_CANCEL = _template(
    "batch.cannotCancel", "cannot cancel an item that is {state}", state="word"
)
BATCH_CANNOT_RETRY = _template(
    "batch.cannotRetry", "cannot retry an item that is {state}", state="word"
)
BATCH_REMOVE_FINISHED_ONLY = _template(
    "batch.removeFinishedOnly", "only a finished item can be removed; cancel it first"
)


# Managing models and runtimes (`manager/maintain.py`, `manager/inventory.py`, `api/deps.py`,
# `api/models.py`, `api/runtimes.py`, `api/inventory.py`): a delete or repair that is refused, what
# still needs an item, and what a repair found.
def _busy(code: str, action: str) -> Template:
    return _template(f"manage.busy.{code}", "a job is running; wait for it before you " + action)


BUSY_REPAIR = _busy("repair", "repair an asset")
BUSY_REDOWNLOAD = _busy("redownload", "download an asset again")
BUSY_UPDATE = _busy("update", "update an asset")
BUSY_MOVE = _busy("move", "move the models")
BUSY_DELETE_MODEL = _busy("deleteModel", "delete a model")
BUSY_DELETE_RUNTIME = _busy("deleteRuntime", "delete a runtime")
BUSY_SELFTEST = _busy("selftest", "run the self-test")
BEING_DOWNLOADED = _template(
    "manage.beingDownloaded",
    "{asset} is being downloaded; cancel the download first",
    asset="text",
)
BEING_INSTALLED = _template(
    "manage.beingInstalled", "{asset} is being installed; cancel the install first", asset="text"
)
STILL_NEEDED = _template(
    "manage.stillNeeded", "{asset} is still needed: {blockers}", asset="text", blockers="clauses"
)
ACTIVE_PROFILE_NEEDS = _template("manage.activeProfileNeeds", "the active profile needs it")
DEPENDENT_NEEDS = _template(
    "manage.dependentNeeds", "{asset} is installed and needs it", asset="text"
)
FORCE_NEEDS_REASON = _template(
    "manage.forceNeedsReason",
    "forcing the delete of {asset} needs a reason of at least {characters} characters",
    asset="text",
    characters="text",
)
CANNOT_DELETE = _template(
    "manage.cannotDelete", "cannot delete {asset}: {error}", asset="text", error="text"
)
NOT_INSTALLED = _template("manage.notInstalled", "{asset} is not installed", asset="text")
ADD_ON = _template(
    "manage.addOn",
    "{asset} is an add-on and installs with the runtime that needs it",
    asset="text",
)
REPAIR_FILE_MISSING = _template("manage.repair.fileMissing", "the file is missing")
REPAIR_SHA_MATCHES = _template("manage.repair.shaMatches", "the SHA256 matches the registry")
REPAIR_SHA_DIFFERS = _template(
    "manage.repair.shaDiffers",
    "the SHA256 is {actual}..., the registry has {expected}...",
    actual="text",
    expected="text",
)
REPAIR_RUNTIME_CHECKED = _template(
    "manage.repair.runtimeChecked",
    "installed; the archive SHA256 was checked when it was downloaded. "
    "Use redownload to fetch it again.",
)
REPAIR_INCOMPLETE = _template("manage.repair.incomplete", "the install is incomplete")

# The LLM page (`manager/llm_check.py`, `manager/settings.py`, `manager/secrets.py`): the result of
# a connection test, and why the settings were not saved or not used.
LLM_TEST_CONNECTED = _template("llmTest.connected", "connected")
LLM_TEST_COULD_NOT_USE = _template(
    "llmTest.couldNotUse", "could not use {url}: {why}", url="text", why="text"
)
LLM_TEST_REFUSED = _template(
    "llmTest.refused", "connection refused, nothing is listening at that address"
)
LLM_TEST_TIMED_OUT = _template("llmTest.timedOut", "no answer within {seconds} s", seconds="text")
LLM_TEST_HOST_NOT_FOUND = _template("llmTest.hostNotFound", "the host name was not found")
LLM_TEST_CANNOT_CONNECT = _template(
    "llmTest.cannotConnect", "cannot connect ({reason})", reason="text"
)
LLM_TEST_REDIRECTED = _template(
    "llmTest.redirected",
    "it redirected to {location}; redirects are not followed",
    location="text",
)
LLM_TEST_KEY_REJECTED = _template(
    "llmTest.keyRejected", "the server rejected the API key (HTTP {status})", status="text"
)
LLM_TEST_NOT_JSON = _template(
    "llmTest.notJson", "the answer is not JSON, so this is not that kind of server"
)
LLM_TEST_MODEL_MISSING = _template(
    "llmTest.modelMissing",
    "connected to {url}, but model {model} is not installed there",
    url="text",
    model="text",
)
LLM_TEST_NO_KEY = _template(
    "llmTest.noKey", "no API key to test with: enter the key for this address"
)
LLM_TEST_NOT_INSTALLED = _template(
    "llmTest.notInstalled", "not installed: {missing}", missing="list"
)
LLM_TEST_BUILTIN_READY = _template(
    "llmTest.builtinReady", "llama-server and the model are installed"
)
SETTINGS_URL_PARTS = _template(
    "settings.urlParts",
    "{field} must not hold a user name, password, query or fragment",
    field="word",
)
SETTINGS_FILE_NOT_USED = _template(
    "settings.fileNotUsed", "{file} was not used: {error}", file="text", error="text"
)
SECRETS_NEED_DPAPI = _template("secrets.needDpapi", "storing the API key needs Windows DPAPI")
SECRETS_DPAPI_FAILED = _template(
    "secrets.dpapiFailed", "Windows DPAPI failed (error {code})", code="text"
)

# The LLM settings a save or a connection test refuses (`api/settings.py`, `manager/settings.py`).
# The LLM page checks the same things before it sends, so most reach it only past that check. A
# hand-edited settings.json trips the same checks, and `settings.fileNotUsed` quotes them.
CLOUD_CONSENT_TEXT = (
    "A cloud LLM receives your transcript text, glossary and the summary prompt over the "
    "internet. The content of your video leaves this machine and is handled under the "
    "provider's terms. Local models never send it anywhere."
)
SETTINGS_URL_NOT_WEB = _template(
    "settings.urlNotWeb", "{field} must be an http or https URL with a host", field="word"
)
SETTINGS_URL_NOT_HTTPS = _template(
    "settings.urlNotHttps", "{field} must be an https URL with a host", field="word"
)
SETTINGS_CLOUD_NEEDS_HTTPS = _template(
    "settings.cloudNeedsHttps", "cloud_url must use https unless it points at this machine"
)
SETTINGS_OLLAMA_MODEL_MISSING = _template(
    "settings.ollamaModelMissing", "ollama_model is required when the source is ollama"
)
SETTINGS_CLOUD_FIELDS_MISSING = _template(
    "settings.cloudFieldsMissing", "cloud_url and cloud_model are required for a cloud LLM"
)
SETTINGS_CLOUD_CONSENT = _template(
    "settings.cloudConsent", "cloud_consent must be true to use a cloud LLM. " + CLOUD_CONSENT_TEXT
)
SETTINGS_KEY_REQUIRED = _template("settings.keyRequired", "an API key is required for a cloud LLM")
SETTINGS_KEY_FOR_NEW_ADDRESS = _template(
    "settings.keyForNewAddress",
    "the cloud address changed, so the saved API key is not sent to it; "
    "enter the API key for the new address",
)
SETTINGS_KEY_NO_ADDRESS = _template(
    "settings.keyNoAddress",
    "there is no record of the address the saved API key was entered for, so it is not sent; "
    "enter the API key again",
)

# The models folder (`api/downloads.py`, `manager/storage.py`, `manager/storage_move.py`): models
# left behind by a change of folder, a move that is refused, and what a move could not finish.
STORAGE_UNMOVED = _template(
    "storage.unmoved",
    "{count} installed model(s), {size} GiB, stay in {old} and are not moved. The app now looks "
    "for models in {new}, so they show as not installed there. To move them, set the folder "
    'back, then choose "Move existing models and switch".',
    count="text",
    size="text",
    old="text",
    new="text",
)
STORAGE_NOT_ABSOLUTE = _template(
    "storage.notAbsolute", "models_dir must be an absolute path or null"
)
MOVE_NOT_ABSOLUTE = _template("move.notAbsolute", "target must be an absolute path")
MOVE_SAME_FOLDER = _template("move.sameFolder", "source and target are the same folder")
MOVE_NESTED = _template("move.nested", "source and target must not contain each other")
MOVE_NO_MODELS = _template(
    "move.noModels", "no installed models were found in {folder}", folder="text"
)
MOVE_SAME_DIRECTORY = _template(
    "move.sameDirectory",
    "{target} is the same folder as {source} under another name, so nothing was moved",
    target="text",
    source="text",
)
MOVE_CLASH = _template(
    "move.clash",
    "{target} already holds {models} with other content; nothing was moved",
    target="text",
    models="list",
)
MOVE_DOWNLOAD_RUNNING = _template(
    "move.downloadRunning", "a download is running; wait for it or cancel it first"
)
MOVE_ALREADY_RUNNING = _template("move.alreadyRunning", "a move is already running")
MOVE_OTHER_CONTENT = _template(
    "move.otherContent",
    "{dest} holds other content than {path}; left alone",
    dest="text",
    path="text",
)
MOVE_WRONG_SIZE = _template(
    "move.wrongSize", "{dest} has the wrong size after the move", dest="text"
)
MOVE_COULD_NOT_REMOVE = _template(
    "move.couldNotRemove", "could not remove {path}: {error}", path="text", error="text"
)

# A profile that does not fit this computer (`manager/switch.py`). `profile` is its id, which the
# window names (`noticeWord.<id>`).
_FALLS_BACK = "The self-test will fall back to the CPU if the GPU cannot run it."
SWITCH_LOW_MEMORY = _template(
    "switch.lowMemory",
    "This machine has {have} MiB of memory; “{profile}” needs {need} MiB. " + _FALLS_BACK,
    have="text",
    profile="word",
    need="text",
)
SWITCH_UNKNOWN_MEMORY = _template(
    "switch.unknownMemory",
    "This machine's memory is unknown; “{profile}” needs {need} MiB. " + _FALLS_BACK,
    profile="word",
    need="text",
)
SWITCH_LOW_VRAM = _template(
    "switch.lowVram",
    "This machine has {have} MiB; “{profile}” needs {need} MiB of VRAM. " + _FALLS_BACK,
    have="text",
    profile="word",
    need="text",
)
SWITCH_NO_GPU = _template(
    "switch.noGpu",
    "This machine has no NVIDIA GPU; “{profile}” needs {need} MiB of VRAM. " + _FALLS_BACK,
    profile="word",
    need="text",
)

SWITCH_NO_GPU_LINUX = _template(
    "switch.noGpuLinux",
    "This machine has no NVIDIA or AMD GPU that the app can read; “{profile}” needs {need} MiB of "
    "VRAM. " + _FALLS_BACK,
    profile="word",
    need="text",
)

# The player (`api/player.py`, `core/render.py`, `api/jobs.py`, `api/projects.py`): a still, a
# thumbnail or a burn-in export that failed or was refused. `output` is what ffmpeg said.
PLAYER_THUMBNAIL_FAILED = _template(
    "player.thumbnailFailed", "thumbnail of {video} failed: {output}", video="text", output="text"
)
PLAYER_STILL_FAILED = _template(
    "player.stillFailed", "still of {video} failed: {output}", video="text", output="text"
)
PLAYER_STILL_NO_PICTURE = _template(
    "player.stillNoPicture", "{video} has no picture at this time", video="text"
)
PLAYER_BURN_FAILED = _template("player.burnFailed", "ffmpeg failed: {output}", output="text")
PLAYER_BURN_BUSY = _template("player.burnBusy", "another burn-in export is running")
PLAYER_FOLDER_UNUSABLE = _template(
    "player.folderUnusable", "cannot use the folder {folder}: {error}", folder="text", error="text"
)
PLAYER_DIR_NOT_ABSOLUTE = _template(
    "player.dirNotAbsolute", "dir must be an absolute path: {path}", path="text"
)
PLAYER_NOT_PICKED = _template(
    "player.notPicked", "{folder} is not a folder picked in the app; pick it again", folder="text"
)
PLAYER_VIDEO_GONE = _template(
    "player.videoGone", "the video is not at {path} any more", path="text"
)
PLAYER_PAST_END = _template("player.pastEnd", "start_s is past the end of the video")
PLAYER_RANGE_ORDER = _template(
    "player.rangeOrder",
    "the end of the part ({end}) is not after its start ({start})",
    start="text",
    end="text",
)
PLAYER_RANGE_PAST_END = _template(
    "player.rangePastEnd",
    "the end of the part ({end}) is past the end of the video ({length})",
    end="text",
    length="text",
)
PLAYER_RANGE_SHORT = _template(
    "player.rangeShort", "the part must be at least {min} s long", min="text"
)
PROJECT_SET_ASIDE = _template(
    "project.setAside",
    "{file} was damaged, so it was moved to {moved} and a new project was started for the video. "
    "The other files in that folder were kept.",
    file="text",
    moved="text",
)
PROJECT_RECORD_LOST = _template(
    "project.recordLost",
    "The project record {file} is damaged or missing, and its folder already holds translated "
    "subtitles ({files}). Going on could replace them, so nothing was changed. To start over, move "
    "the folder {folder} somewhere else and import the video again.",
    file="text",
    folder="text",
    files="list",
)
PROJECT_UNREADABLE = _template(
    "project.unreadable",
    "{file} could not be read and was left as it is: {error}. A newer version of the app may "
    "have written it.",
    file="text",
    error="text",
)
UNKNOWN_PROJECT = _template("player.unknownProject", "unknown project {id}", id="text")

# Deleting a video from the library (`api/deletion.py`, `core/project_folders.py`): why it is
# refused, and a deletion that a held file has not finished.
DELETE_JOB_ACTIVE = _template(
    "delete.jobActive",
    "A job on this video is running or waiting. Cancel it or wait until it finishes, then delete "
    "the video.",
)
DELETE_IN_BATCH = _template(
    "delete.inBatch",
    "The batch is processing this video or still has it waiting. Cancel those items or wait until "
    "they finish, then delete the video.",
)
DELETE_BURNING = _template(
    "delete.burning",
    "This video is being exported with burned-in subtitles. Cancel the export or wait until it "
    "finishes, then delete the video.",
)
DELETE_CHANGED = _template(
    "delete.changed",
    "What this video holds changed after the question was shown, so nothing was deleted. Close "
    "the question and ask again.",
)
DELETE_UNFINISHED = _template(
    "delete.unfinished",
    "The video is no longer in the library, but some of its data in {folder} could not be removed "
    "yet. Another program may have a file open. It is removed the next time this app starts. "
    "({error})",
    folder="text",
    error="text",
)
UNKNOWN_EXPORT = _template("player.unknownExport", "unknown export {id}", id="text")

# A project's subtitles and the cue editor (`core/projects.py`, `api/projects.py`): what is not
# there yet, a save that is refused, and a file that cannot become a project.
CUES_NO_SUBTITLES = _template(
    "cues.noSubtitles", "no subtitles yet: the segment step has not finished"
)
CUES_NO_TRANSLATION = _template(
    "cues.noTranslation",
    "no {lang} subtitles yet: the translate step has not finished",
    lang="language",
)
CUES_NOTHING_TO_CORRECT = _template(
    "cues.nothingToCorrect", "nothing to correct yet: the translate step has not finished"
)
CUES_WRONG_IDS = _template("cues.wrongIds", "the cues must have exactly the ids the project has")
CUES_JOB_USING = _template("cues.jobUsing", "job {job} is using this project", job="text")
TERMS_NONE_ON = _template(
    "terms.noneOn", "no term list is on for this video: turn one on in Term lists first"
)
TERMS_NONE_FOR_LANGUAGE = _template(
    "terms.noneForLanguage",
    "the term lists that are on have no {lang} translations to correct with",
    lang="language",
)
TERMS_INVALID = _template("terms.invalid", "this term list can't be used: {reason}", reason="text")
TERMS_UNREADABLE = _template(
    "terms.unreadable", "the term lists file can't be read: {error}", error="text"
)
TERMS_UNKNOWN_LIST = _template("terms.unknownList", "there is no term list {id}", id="text")
TERMS_NO_REPORT = _template(
    "terms.noReport", "there are no {lang} term corrections to review", lang="language"
)
JOB_SOURCE_LOCKED = _template(
    "job.sourceLocked",
    "This project's subtitles were made with video language {held}. A job with video language "
    "{wanted} would replace them, so it wasn't started. Choose {held} as the video language.",
    held="source",
    wanted="source",
)
JOB_SCRIPT_LOCKED = _template(
    "job.scriptLocked",
    "This video's Chinese subtitles were made with the other setting for Chinese characters. "
    "Changing it would replace them, so the job wasn't started. To go on, switch "
    "“Keep the characters as recognized” the other way, then import or add the video again.",
)
PROJECT_NOT_A_FILE = _template(
    "project.notAFile",
    "video_path must be the absolute path of an existing file: {path}",
    path="text",
)
PROJECT_NOT_MEDIA = _template(
    "project.notMedia",
    "not a media file extension: {extension}; accepted: {accepted}",
    extension="text",
    accepted="text",
)

# Found by the guard once it read the files above: a verify or an update the item refuses, a
# verify that was stopped, and a models folder setting that cannot be read.
VERIFY_RUNTIME = _template(
    "manage.verifyRuntime",
    "{asset} is a runtime; its archive was checked when it was downloaded",
    asset="text",
)
NOTHING_TO_UPDATE = _template(
    "manage.nothingToUpdate", "nothing to update for {asset}: {reason}", asset="text", reason="text"
)
VERIFY_STOPPED = _template("manage.verifyStopped", "verification stopped")
STORAGE_CANNOT_READ = _template(
    "storage.cannotRead", "cannot read {path}: {error}", path="text", error="text"
)

# F5, an operation the system did not finish (`api/deps.py`).
SERVICE_DISK_FULL = _template(
    "service.diskFull",
    "The disk is full, so this was not finished. Free some space on the disk, then try again. "
    "({error})",
    error="text",
)
SERVICE_SYSTEM_FAILED = _template(
    "service.operationFailed",
    "The computer could not carry out a file or system operation, so this was not finished: "
    "{error}",
    error="text",
)
# F5, nvidia-smi gave no answer (`manager/hardware.py`): a job that runs on the CPU for that
# reason (`main.py`), and a switch to a GPU profile (`manager/switch.py`).
RUN_GPU_UNCHECKED = _template(
    "run.gpuUnchecked",
    "The graphics card could not be checked (nvidia-smi did not answer), so this video is "
    "processed on the CPU, which is much slower. To try the graphics card again, cancel this "
    "video and start it again.",
)
RUN_GPU_UNCHECKED_LINUX = _template(
    "run.gpuUncheckedLinux",
    "The graphics card could not be checked (nvidia-smi did not answer and no AMD card was "
    "found), so this video is processed on the CPU, which is much slower. To try the graphics "
    "card again, cancel this video and start it again.",
)
SWITCH_GPU_UNCHECKED = _template(
    "switch.gpuUnchecked",
    "The graphics card could not be checked, so it is not known whether this machine has the "
    "{need} MiB of VRAM that “{profile}” needs. " + _FALLS_BACK,
    profile="word",
    need="text",
)

_NOTICE = "_notice"
E = TypeVar("E", bound=BaseException)


def noticed(error: Callable[[str], E], notice: Notice) -> E:
    """An `error` whose text is the notice's English sentence and that remembers the notice."""
    made = error(notice.message)
    setattr(made, _NOTICE, notice)
    return made


def notices_of(exc: BaseException | None, text: str | None = None) -> tuple[Notice, ...]:
    """The notices inside `text` (by default `str(exc)`) that `exc`, or an exception it was
    raised from, carries. Outermost first. So a handler that wraps an error in new words, as
    `SettingsError(str(exc)) from exc` does, passes the notice on without doing anything."""
    shown = str(exc) if text is None else text
    found: list[Notice] = []
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        notice = getattr(exc, _NOTICE, None)
        if isinstance(notice, Notice) and notice.message in shown:
            found.append(notice)
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return unique(found)


def unique(notices: Iterable[Notice]) -> tuple[Notice, ...]:
    """Each notice once, in the order first seen: the window replaces every occurrence."""
    kept: list[Notice] = []
    for notice in notices:
        if notice not in kept:
            kept.append(notice)
    return tuple(kept)


def to_json(notices: Iterable[Notice]) -> list[dict[str, Any]]:
    return [asdict(notice) for notice in notices]


def _is_text(value: object) -> bool:
    """A string that can be sent on: half of a surrogate pair cannot."""
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _is_param(value: object) -> bool:
    if isinstance(value, list):
        return all(_is_text(item) for item in cast("list[object]", value))
    return _is_text(value)


def from_json(raw: object) -> tuple[Notice, ...]:
    """Notices read back from a file. A value that is not one is left out, and the text beside it
    is then shown as it was stored, so a damaged or older file never fails to load for this."""
    if not isinstance(raw, list):
        return ()
    found: list[Notice] = []
    for item in cast("list[object]", raw):
        if not isinstance(item, dict):
            continue
        entry = cast("dict[str, object]", item)
        code, message, params = entry.get("code"), entry.get("message"), entry.get("params")
        if not _is_text(code) or not _is_text(message) or not isinstance(params, dict):
            continue
        values = cast("dict[object, object]", params)
        if all(_is_text(name) and _is_param(value) for name, value in values.items()):
            found.append(
                Notice(
                    cast("str", code), cast("dict[str, ParamValue]", values), cast("str", message)
                )
            )
    return tuple(found)


SHELL_PREFIX = "VST_NOTICE "


def notice_lines(notices: Iterable[Notice]) -> list[str]:
    """One stderr line for each notice of a backend that stops before it is ready. The shell
    takes these lines out of the output it shows and sends the notices to the window with it."""
    return [SHELL_PREFIX + json.dumps(one) for one in to_json(notices)]


def registry_file() -> str:
    """The text of `app/src/i18n/notices.backend.json`, the registry as the window reads it."""
    made = {
        code: {"english": one.english, "params": dict(one.params)}
        for code, one in sorted(REGISTRY.items())
    }
    return json.dumps(made, ensure_ascii=False, indent=2) + "\n"
