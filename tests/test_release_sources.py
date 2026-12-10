"""The corresponding source of the Windows and Linux apps (scripts/release_sources.py): the pins
agree, the stage download step of BtbN's scripts is run as BtbN runs it, and every file lands in
sources.json with its SHA-256."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import struct
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "release_sources", ROOT / "scripts" / "release_sources.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


sources = _load()
needs_unix_tools = pytest.mark.skipif(
    sys.platform == "win32" or not all(shutil.which(t) for t in ("bash", "git", "tar", "xz")),
    reason="the download steps are shell scripts that BtbN runs on Linux",
)


def _json(name: str) -> dict[str, dict[str, str]]:
    return json.loads((ROOT / "installer" / name).read_text(encoding="utf-8"))


def test_the_source_pins_are_the_commits_the_builds_are_pinned_to() -> None:
    pins = sources.load_pins()
    assert pins["ffmpeg"]["commit"] == _json("ffmpeg.json")["source_commit"]
    assert pins["ffmpeg"]["commit"] == _json("linux-tools.json")["ffmpeg"]["source_commit"]
    assert (
        pins["btbn"]["tag"]
        == _json("ffmpeg.json")["tag"]
        == _json("linux-tools.json")["ffmpeg"]["tag"]
    )
    assert pins["whisper"]["commit"] == _json("linux-tools.json")["whisper"]["commit"]
    assert pins["whisper"]["tag"] == _json("linux-tools.json")["whisper"]["tag"]
    for part in ("ffmpeg", "btbn", "whisper"):
        assert len(pins[part]["commit"]) == 40


def test_the_variant_is_the_shared_lgpl_build_the_app_downloads() -> None:
    pins = sources.load_pins()["btbn"]
    assert pins["variant"] == "lgpl-shared"
    for platform, target in pins["targets"].items():
        file = _json("ffmpeg.json" if platform == "windows" else "linux-tools.json")
        name = file["file"] if platform == "windows" else file["ffmpeg"]["file"]
        assert f"-{target}-{pins['variant']}-{pins['addin']}." in name


def test_a_dsc_lists_the_sha256_of_each_file() -> None:
    dsc = (
        "Format: 3.0 (quilt)\nSource: glib2.0\n"
        "Checksums-Sha1:\n 11 1 glib2.0_2.72.4.orig.tar.xz\n"
        "Checksums-Sha256:\n"
        f" {'a' * 64} 5000 glib2.0_2.72.4.orig.tar.xz\n"
        f" {'b' * 64} 80 glib2.0_2.72.4-0ubuntu2.debian.tar.xz\n"
        "Files:\n abc 1 x\n"
    )
    assert sources.parse_dsc(dsc) == [
        ("glib2.0_2.72.4.orig.tar.xz", "a" * 64, 5000),
        ("glib2.0_2.72.4-0ubuntu2.debian.tar.xz", "b" * 64, 80),
    ]


def test_the_manifest_lists_every_file_but_itself_and_the_readme(tmp_path: Path) -> None:
    (tmp_path / "FFmpeg").mkdir()
    (tmp_path / "FFmpeg" / "a.tar.gz").write_bytes(b"abc")
    manifest = sources.read_manifest(tmp_path)
    manifest.update(platform="windows", pins=sources.load_pins())
    sources.write_manifest(tmp_path, manifest)
    again = json.loads((tmp_path / "sources.json").read_text(encoding="utf-8"))
    assert list(again["files"]) == ["FFmpeg/a.tar.gz"]
    assert again["files"]["FFmpeg/a.tar.gz"]["size"] == 3
    readme = (tmp_path / "README.txt").read_text(encoding="utf-8")
    assert sources.load_pins()["ffmpeg"]["commit"] in readme
    assert "Windows" in readme


def _fake_btbn(root: Path, repo: Path, commit: str) -> Path:
    btbn = root / "btbn"
    (btbn / "util").mkdir(parents=True)
    (btbn / "scripts.d").mkdir()
    (btbn / "images" / "base").mkdir(parents=True)
    scripts = {
        "util/vars.sh": ['TARGET="$1"', 'VARIANT="$2"', "ffbuild_ffver() { echo 801; }"],
        "util/dl_functions.sh": [
            'default_dl() { echo "git-mini-clone \\"$SCRIPT_REPO\\" \\"$SCRIPT_COMMIT\\" \\"$1\\""; }',  # noqa: E501
            "ffbuild_dockerdl() { default_dl .; }",
        ],
        "images/base/git-mini-clone.sh": [
            "#!/bin/bash",
            'git init -q "$3" && git -C "$3" remote add origin "$1"',
            'git -C "$3" fetch -q --depth=1 origin "$2" && git -C "$3" checkout -q FETCH_HEAD',
        ],
        "images/base/retry-tool.sh": ["#!/bin/bash", '"$@"'],
        "images/base/check-wget.sh": ["#!/bin/bash", "exit 1"],
    }
    for name, lines in scripts.items():
        (btbn / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    (btbn / "scripts.d" / "20-zlib.sh").write_text(
        f'SCRIPT_REPO="file://{repo.as_posix()}"\nSCRIPT_COMMIT="{commit}"\n'
        "ffbuild_enabled() { return 0; }\n",
        encoding="utf-8",
    )
    (btbn / "scripts.d" / "50-x264.sh").write_text(
        "ffbuild_enabled() { [[ $VARIANT == lgpl* ]] && return -1; return 0; }\n"
        'ffbuild_dockerdl() { echo "echo GPL > x264.txt"; }\n',
        encoding="utf-8",
    )
    (btbn / "scripts.d" / "15-base.sh").write_text(
        "ffbuild_enabled() { return 0; }\nffbuild_dockerdl() { return 0; }\n", encoding="utf-8"
    )
    return btbn


def _repo(root: Path) -> tuple[Path, str]:
    repo = root / "zlib"
    repo.mkdir()
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "zlib.h").write_text("source", encoding="utf-8")
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "one"], check=True)
    commit = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    return repo, commit


@needs_unix_tools
def test_only_the_stages_enabled_for_the_variant_are_fetched(tmp_path: Path) -> None:
    repo, commit = _repo(tmp_path)
    btbn = _fake_btbn(tmp_path, repo, commit)
    assert sources.enabled_stages(btbn, "win64", "lgpl-shared", "8.1", tmp_path / "dl") == [
        "20-zlib"
    ]
    gpl = sources.enabled_stages(btbn, "win64", "gpl", "8.1", tmp_path / "dl-gpl")
    assert gpl == ["20-zlib", "50-x264"]


@needs_unix_tools
def test_a_stage_is_downloaded_with_its_own_commands_and_packed_without_git(tmp_path: Path) -> None:
    repo, commit = _repo(tmp_path)
    btbn = _fake_btbn(tmp_path, repo, commit)
    stages = sources.enabled_stages(btbn, "win64", "lgpl-shared", "8.1", tmp_path / "dl")
    shims = sources.shims_for(btbn, tmp_path / "shims")
    out = tmp_path / "out"
    got = sources.fetch_stage(stages[0], tmp_path / "dl" / "20-zlib.dl", shims, out)
    assert got["commit"] == commit
    assert "git-mini-clone" in got["download"]
    with tarfile.open(out / "libraries" / "20-zlib.tar.xz") as packed:
        names = packed.getnames()
    assert "./zlib.h" in names
    assert not any(".git" in name.split("/") for name in names)


@needs_unix_tools
def test_the_same_stage_packs_to_the_same_bytes(tmp_path: Path) -> None:
    repo, commit = _repo(tmp_path)
    btbn = _fake_btbn(tmp_path, repo, commit)
    sources.enabled_stages(btbn, "win64", "lgpl-shared", "8.1", tmp_path / "dl")
    shims = sources.shims_for(btbn, tmp_path / "shims")
    hashes: list[str] = []
    for run in ("one", "two"):
        out = tmp_path / run
        sources.fetch_stage("20-zlib", tmp_path / "dl" / "20-zlib.dl", shims, out)
        hashes.append(sources.sha256_of(out / "libraries" / "20-zlib.tar.xz"))
    assert hashes[0] == hashes[1]


def test_only_the_libraries_under_usr_are_taken_for_system_libraries(tmp_path: Path) -> None:
    elf = b"\x7fELF" + bytes(12)
    for name in (
        "AppRun.wrapped",
        "usr/lib/libgtk-3.so.0",
        "usr/lib/Yimu/backend/libown.so",
        "usr/bin/video-subtitle-translator",
    ):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(elf)
    (tmp_path / "usr" / "lib" / "notes.txt").write_text("not a program", encoding="utf-8")
    taken = sources.bundled_system_files(tmp_path)
    assert [p.relative_to(tmp_path).as_posix() for p in taken] == ["usr/lib/libgtk-3.so.0"]


def test_a_source_package_is_looked_for_at_launchpad_then_in_the_archives() -> None:
    bases = sources.source_bases("libcap2", "2.44-1ubuntu0.22.04.3")
    assert bases[0].endswith("/+sourcefiles/libcap2/2.44-1ubuntu0.22.04.3")
    assert "http://archive.ubuntu.com/ubuntu/pool/main/libc/libcap2" in bases
    assert "http://security.ubuntu.com/ubuntu/pool/universe/libc/libcap2" in bases
    assert sources.source_bases("glib2.0", "2.72.4-0ubuntu2")[1].endswith("/main/g/glib2.0")


def test_the_ubuntu_collection_leaves_a_readme_and_a_manifest_that_pass_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    appdir, out = tmp_path / "squashfs-root", tmp_path / "out"
    library = appdir / "usr" / "lib" / "libglib-2.0.so.0"
    library.parent.mkdir(parents=True)
    library.write_bytes(b"\x7fELF")

    def package_of(path: str) -> str:
        return "libglib2.0-0"

    def system_paths(appdir: Path, bundled: Path) -> list[str]:
        return ["/lib/libglib"]

    def source_of(package: str) -> tuple[str, str]:
        return "glib2.0", "2.72.4-0ubuntu2.11"

    monkeypatch.setattr(sources, "package_of", package_of)
    monkeypatch.setattr(sources, "system_paths", system_paths)
    monkeypatch.setattr(sources, "source_of", source_of)

    def fetched(source: str, version: str, out: Path) -> list[dict[str, object]]:
        (out / "ubuntu" / f"{source}_{version}").mkdir(parents=True)
        return [{"name": f"{source}_{version}.dsc", "sha256": "0" * 64, "size": 1}]

    monkeypatch.setattr(sources, "fetch_ubuntu_source", fetched)
    out.mkdir()
    sources.collect_ubuntu(appdir, out)
    manifest = sources.read_manifest(out)
    assert manifest["platform"] == "linux"
    assert manifest["pins"]["ffmpeg"]["commit"]
    assert manifest["ubuntu"]["sources"][0]["source"] == "glib2.0"
    assert "ubuntu/" in (out / sources.README).read_text(encoding="utf-8")


def _elf_with_build_id(build_id: str) -> bytes:
    """A 64-bit little-endian ELF header with one PT_NOTE segment that holds a GNU build id."""
    desc = bytes.fromhex(build_id)
    note = struct.pack("<III", 4, len(desc), 3) + b"GNU\0" + desc
    header = bytearray(64)
    header[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<Q", header, 0x20, 64)
    struct.pack_into("<HH", header, 0x36, 56, 1)
    segment = struct.pack("<IIQQQQQQ", 4, 4, 120, 0, 0, len(note), len(note), 4)
    return bytes(header) + segment + note


def _gcc_appdir(root: Path, build_ids: dict[str, str]) -> Path:
    """An AppDir with each library in the three places the real AppImage has it: the backend's
    two, and usr/lib, where linuxdeploy copies the libraries it deploys."""
    appdir = root / "squashfs-root"
    for name, build_id in build_ids.items():
        for folder in (
            "usr/lib/Yimu/backend/_internal",
            "usr/lib/Yimu/backend/_internal/numpy.libs",
            "usr/lib",
        ):
            library = appdir / folder / f"{name}-0123abcd.so.5.0.0"
            library.parent.mkdir(parents=True, exist_ok=True)
            library.write_bytes(_elf_with_build_id(build_id))
    return appdir


def _gcc_pins(archives: dict[str, bytes]) -> dict[str, Any]:
    pins = json.loads(json.dumps(sources.load_pins()))
    for name, pin in pins["gcc_runtime"]["libraries"].items():
        pin["source"].update(
            sha256=hashlib.sha256(archives[name]).hexdigest(), size=len(archives[name])
        )
    return pins


def _serve(
    monkeypatch: pytest.MonkeyPatch, archives: dict[str, bytes], pins: dict[str, Any]
) -> None:
    by_file = {
        pin["source"]["name"]: archives[name]
        for name, pin in pins["gcc_runtime"]["libraries"].items()
    }

    def fetch_from(bases: list[str], name: str) -> tuple[bytes, str]:
        assert bases == pins["gcc_runtime"]["mirrors"]
        return by_file[name], bases[0]

    monkeypatch.setattr(sources, "fetch_from", fetch_from)


def _pinned_ids(pins: dict[str, Any]) -> dict[str, str]:
    return {name: pin["build_id"] for name, pin in pins["gcc_runtime"]["libraries"].items()}


def test_the_gcc_runtime_pins_describe_the_numpy_of_the_lock() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    pins = sources.load_pins()["gcc_runtime"]
    python311 = [
        p
        for p in lock["package"]
        if p["name"] == "numpy" and any("< '3.12'" in m for m in p["resolution-markers"])
    ]
    assert [p["version"] for p in python311] == [pins["numpy"]]
    assert pins["wheel"] in {Path(w["url"]).name for w in python311[0]["wheels"]}
    for pin in pins["libraries"].values():
        assert len(pin["build_id"]) == 40
        assert len(pin["source"]["sha256"]) == 64


def test_the_build_id_of_a_library_is_read_from_its_note_segment(tmp_path: Path) -> None:
    library = tmp_path / "libquadmath.so.0"
    library.write_bytes(_elf_with_build_id("549b4c82347785459571c79239872ad31509dcf4"))
    assert sources.build_id(library) == "549b4c82347785459571c79239872ad31509dcf4"
    library.write_bytes(b"not a program")
    assert sources.build_id(library) is None


def test_the_gcc_runtime_source_is_fetched_checked_and_named_in_the_readme(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archives = {"libgfortran": b"gcc-libraries source", "libquadmath": b"gcc source"}
    pins = _gcc_pins(archives)
    _serve(monkeypatch, archives, pins)
    appdir = _gcc_appdir(tmp_path, _pinned_ids(pins))
    out = tmp_path / "out"
    out.mkdir()
    sources.collect_gcc_runtime(appdir, out, pins)
    for pin in pins["gcc_runtime"]["libraries"].values():
        assert (out / "gcc-runtime" / pin["source"]["name"]).is_file()
    manifest = sources.read_manifest(out)
    found = manifest["gcc_runtime"]["libraries"]["libquadmath"]["files"]
    assert sorted(name.rsplit("/", 1)[0] for name in found) == [
        "usr/lib",
        "usr/lib/Yimu/backend/_internal",
        "usr/lib/Yimu/backend/_internal/numpy.libs",
    ]
    assert "gcc-runtime/gcc-4.8.5-44.el7.src.rpm" in manifest["files"]
    text = (out / sources.README).read_text(encoding="utf-8")
    assert "gcc-runtime/" in text
    assert "libquadmath has no runtime exception" in text
    assert "libgfortran: GCC 8.3.1" in text
    assert "a third copy of each in usr/lib" in text


def test_a_numpy_with_another_gcc_runtime_build_stops_the_collection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archives = {"libgfortran": b"a", "libquadmath": b"b"}
    pins = _gcc_pins(archives)
    _serve(monkeypatch, archives, pins)
    ids = _pinned_ids(pins) | {"libquadmath": "00" * 20}
    with pytest.raises(sources.SourceError, match="numpy changed, update the pins"):
        sources.collect_gcc_runtime(_gcc_appdir(tmp_path, ids), tmp_path, pins)


def test_a_missing_gcc_runtime_library_stops_the_collection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archives = {"libgfortran": b"a", "libquadmath": b"b"}
    pins = _gcc_pins(archives)
    fetched: list[str] = []

    def fetch_from(bases: list[str], name: str) -> tuple[bytes, str]:
        fetched.append(name)
        return b"", bases[0]

    monkeypatch.setattr(sources, "fetch_from", fetch_from)
    ids = {"libgfortran": _pinned_ids(pins)["libgfortran"]}
    with pytest.raises(sources.SourceError, match="no libquadmath"):
        sources.collect_gcc_runtime(_gcc_appdir(tmp_path, ids), tmp_path, pins)
    assert fetched == [], "nothing is downloaded before every library is found"


def test_a_source_package_that_is_not_the_pinned_file_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archives = {"libgfortran": b"a", "libquadmath": b"b"}
    pins = _gcc_pins(archives)
    _serve(monkeypatch, {"libgfortran": b"a", "libquadmath": b"changed"}, pins)
    appdir = _gcc_appdir(tmp_path, _pinned_ids(pins))
    with pytest.raises(sources.SourceError, match="is not the file"):
        sources.collect_gcc_runtime(appdir, tmp_path, pins)


def test_the_windows_readme_has_no_gcc_runtime_folder_and_says_why() -> None:
    manifest = sources.read_manifest(Path("does-not-exist"))
    manifest.update(platform="windows", pins=sources.load_pins())
    text = sources.readme(manifest)
    assert "gcc-runtime/" not in text
    assert "holds no libquadmath" in text


def test_the_linux_notice_names_each_pinned_gcc_runtime_library() -> None:
    notice = (ROOT / "installer" / "THIRD_PARTY-linux.md").read_text(encoding="utf-8")
    for name, pin in sources.load_pins()["gcc_runtime"]["libraries"].items():
        assert pin["build_id"] in notice, name
        assert pin["source"]["name"] in notice, name
        assert pin["binary_package"].rsplit(".", 1)[0] in notice, name
    assert "libquadmath" in notice
    assert "no runtime exception" in notice.lower()
