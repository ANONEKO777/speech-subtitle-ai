"""The pins and the recipe behind the programs inside the Mac app (installer/mac-tools.json,
scripts/mac/build_media_tools.py, scripts/mac/check_bundle.py), and the places that have to agree
with them. Nothing is compiled here: that happens on a macOS runner."""

from __future__ import annotations

import json
import sys
from os import linesep
from pathlib import Path

import pytest

from backend.manager import registry as registry_module
from backend.manager.platforms import MACOS_ARM64

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "mac"))

import build_media_tools as tools  # noqa: E402
import check_bundle  # noqa: E402

PINS = tools.load_pins()
NOTICES = (ROOT / "installer" / "THIRD_PARTY-macos.md").read_text(encoding="utf-8")
WINDOWS_PIN = json.loads((ROOT / "installer" / "ffmpeg.json").read_text(encoding="utf-8"))
CONF = json.loads((ROOT / "app" / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))


def no_wait(_seconds: float) -> None:
    pass


def component(name: str) -> tools.Component:
    return next(c for c in PINS.components if c.name == name)


def test_every_pinned_source_has_a_recipe_and_every_recipe_a_pin() -> None:
    assert sorted(c.name for c in PINS.components) == sorted(tools.RECIPES)


def test_every_source_is_pinned_by_a_full_hash() -> None:
    for pinned in PINS.components:
        source = pinned.source
        if isinstance(source, tools.Commit):
            assert len(source.commit) == 40 and int(source.commit, 16) >= 0
        else:
            assert len(source.sha256) == 64 and int(source.sha256, 16) >= 0
            assert all(url.startswith("https://") for url in source.urls)


def test_the_bundled_whisper_is_the_runtime_the_mac_registry_names() -> None:
    row = registry_module.load(platform=MACOS_ARM64).runtimes[PINS.whisper_runtime]
    pinned = component("whisper.cpp")

    assert row.is_local_build and row.executable == "whisper-cli"
    assert pinned.version == row.version
    assert pinned.license == row.license


def test_the_mac_ffmpeg_is_built_from_the_same_commit_as_the_windows_one() -> None:
    source = component("ffmpeg").source

    assert isinstance(source, tools.Commit)
    assert source.commit == WINDOWS_PIN["source_commit"]
    assert source.commit[:10] in component("ffmpeg").version


def test_ffmpeg_is_configured_without_any_gpl_or_nonfree_part() -> None:
    flags = tools.ffmpeg_configure_flags(PINS, Path("p"))

    assert check_bundle.forbidden_flags(" ".join(flags)) == []
    assert "--disable-autodetect" in flags
    assert {"--enable-libass", "--enable-videotoolbox", "--enable-libdav1d"} <= set(flags)


def test_the_programs_are_built_for_the_oldest_mac_the_app_accepts() -> None:
    minimum = CONF["bundle"]["macOS"]["minimumSystemVersion"]

    assert PINS.macos_minimum == minimum
    assert f"-DCMAKE_OSX_DEPLOYMENT_TARGET={minimum}" in tools.whisper_cmake_flags(PINS)
    assert any(minimum in f for f in tools.ffmpeg_configure_flags(PINS, Path("p")))


def test_whisper_keeps_ggmls_blas_part_and_the_app_asks_for_the_macos_that_has_its_call() -> None:
    """ggml's BLAS part calls `cblas_sgemm` of macOS 13.3 without asking. Without that part, the
    same speech took about 40% longer on the processor of a runner."""
    assert "-DGGML_BLAS=OFF" not in tools.whisper_cmake_flags(PINS)
    assert not check_bundle.newer_than("13.3", PINS.macos_minimum)


def test_whisper_is_not_tied_to_the_processor_of_the_machine_that_builds_it() -> None:
    assert "-DGGML_NATIVE=OFF" in tools.whisper_cmake_flags(PINS)


def test_nothing_from_homebrew_can_be_found_by_a_compile() -> None:
    base = {"PKG_CONFIG_PATH": "/opt/homebrew/lib/pkgconfig", "CPATH": "/opt/homebrew/include",
            "LDFLAGS": "-L/opt/homebrew/lib", "PATH": "/opt/homebrew/bin"}  # fmt: skip

    env = tools.build_env(PINS, Path("prefix"), base)

    assert not {"PKG_CONFIG_PATH", "CPATH", "LDFLAGS"} & set(env)
    assert env["PKG_CONFIG_LIBDIR"] == str(Path("prefix") / "lib" / "pkgconfig")
    assert env["PATH"] == "/opt/homebrew/bin"


@pytest.mark.parametrize("name", [c.name for c in PINS.components])
def test_the_mac_notices_name_every_bundled_part_and_its_version(name: str) -> None:
    pinned = component(name)

    assert name.lower() in NOTICES.lower()
    assert pinned.version in NOTICES


def test_the_mac_notices_and_the_window_name_the_pinned_commits() -> None:
    window = (ROOT / "app" / "src" / "settings" / "LicensesSection.tsx").read_text("utf-8")
    for name in ("ffmpeg", "whisper.cpp"):
        source = component(name).source
        assert isinstance(source, tools.Commit)
        assert source.commit in NOTICES
    ffmpeg = component("ffmpeg").source
    assert isinstance(ffmpeg, tools.Commit) and ffmpeg.commit in window


def test_the_mac_notices_open_by_saying_which_app_they_are_for() -> None:
    assert "Mac app" in NOTICES.splitlines()[0]


def test_a_downloaded_archive_that_is_not_the_pinned_one_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = tmp_path / "served" / "lib-1.tar.gz"
    served.parent.mkdir()
    served.write_bytes(b"tampered")
    monkeypatch.setattr(tools.time, "sleep", no_wait)
    pinned = tools.Archive((served.as_uri(),), "0" * 64)

    with pytest.raises(tools.BuildError, match="SHA-256"):
        tools.download(component("libass"), pinned, tmp_path / "downloads")

    assert list((tmp_path / "downloads").iterdir()) == []


def test_the_pinned_archive_is_taken_from_the_next_address_when_the_first_has_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = tmp_path / "served" / "lib-1.tar.gz"
    served.parent.mkdir()
    served.write_bytes(b"the real one")
    monkeypatch.setattr(tools.time, "sleep", no_wait)
    missing = (tmp_path / "gone" / "lib-1.tar.gz").as_uri()
    pinned = tools.Archive((missing, served.as_uri()), tools.sha256_of(served))

    got = tools.download(component("libass"), pinned, tmp_path / "downloads")

    assert got.read_bytes() == b"the real one"


def test_a_changed_pin_builds_the_product_again(tmp_path: Path) -> None:
    other = tmp_path / "mac-tools.json"
    other.write_text(tools.PINS.read_text(encoding="utf-8").replace("0.17.5", "0.17.6"), "utf-8")

    assert tools.stamp_of(PINS, "ffmpeg") != tools.stamp_of(PINS, "ffmpeg", other)
    assert tools.stamp_of(PINS, "ffmpeg") != tools.stamp_of(PINS, "whisper")


def test_each_product_goes_to_the_folder_the_app_takes_it_from(tmp_path: Path) -> None:
    assert tools.product_dir(PINS, "ffmpeg", tmp_path) == tmp_path / "ffmpeg"
    assert tools.product_dir(PINS, "whisper", tmp_path) == (
        tmp_path / "runtimes" / "whispercpp-b5454-macos-metal"
    )


def test_the_build_record_names_every_source_of_the_product() -> None:
    record = tools.build_record(PINS, "ffmpeg", ["--enable-libass"], "Apple clang 17")

    for pinned in PINS.of("ffmpeg"):
        assert pinned.origin in record
    assert component("whisper.cpp").origin not in record
    assert "--enable-libass" in record


def test_a_license_file_of_each_part_is_collected(tmp_path: Path) -> None:
    (tmp_path / "COPYING").write_text("ISC text", encoding="utf-8")

    [section] = tools.license_sections(component("libass"), tmp_path)

    assert f"libass {component('libass').version}   License: ISC" in section
    assert "ISC text" in section


def test_the_license_of_code_copied_into_whisper_is_taken_from_the_end_of_its_file() -> None:
    text = (
        "code\n/*\nThis software is available as a choice of the following licenses.\nMIT-0\n*/\n"
    )

    tail = tools.license_tail(text, "This software is available as a choice of")

    assert tail.startswith("This software is available") and tail.endswith("MIT-0")
    with pytest.raises(tools.BuildError):
        tools.license_tail("no license here", "This software")


OTOOL_L = """/x/ffmpeg:
\t/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1351.0.0)
\t/System/Library/Frameworks/CoreText.framework/Versions/A/CoreText (compatibility version 1.0.0)
\t/opt/homebrew/opt/libass/lib/libass.9.dylib (compatibility version 13.0.0)
\t@rpath/libggml.dylib (compatibility version 0.0.0)
"""


def test_a_library_a_mac_does_not_come_with_is_named() -> None:
    assert check_bundle.foreign_libraries(OTOOL_L) == [
        "/opt/homebrew/opt/libass/lib/libass.9.dylib",
        "@rpath/libggml.dylib",
    ]


def test_the_minimum_macos_is_read_from_the_load_commands() -> None:
    commands = "\n".join(
        ("Load command 8", "      cmd LC_BUILD_VERSION", "  cmdsize 32", " platform 1",
         "    minos 13.0", "      sdk 15.5")
    )  # fmt: skip

    assert check_bundle.minimum_macos(commands) == "13.0"
    assert check_bundle.minimum_macos("nothing") is None
    assert check_bundle.newer_than("14.0", "13.0") and not check_bundle.newer_than("13.0", "13.0")


@pytest.mark.parametrize("flag", ["--enable-gpl", "--enable-nonfree", "--enable-libx264"])
def test_a_gpl_or_nonfree_configuration_is_reported(flag: str) -> None:
    assert check_bundle.forbidden_flags(f"configuration: --enable-libass {flag}") == [flag]


# The imports of the whisper-cli that was built with ggml's BLAS part (CI run 47493491420), as
# `nm -m -u` writes them. It calls a function of macOS 13.3 without asking which macOS it runs on,
# so it would crash on 13.0 to 13.2.
GUARDED = tuple(
    f"                 (undefined) {line}"
    for line in (
        "weak external _OBJC_CLASS_$_MTLResidencySetDescriptor (from Metal)",
        "external _abort (from libSystem)",
        "weak external __availability_version_check (from libSystem)",
        "weak external _dispatch_once_f (from libSystem)",
    )
)
UNGUARDED = (
    "                 (undefined) weak external _cblas_sgemm$NEWLAPACK$ILP64 (from Accelerate)"
)


def mac_tools_answer(monkeypatch: pytest.MonkeyPatch, imports: str) -> None:
    """The tools check_bundle asks about a program, for a program that is fine apart from
    `imports`."""
    said = {
        "otool -L": """program:
        /usr/lib/libSystem.B.dylib (compatibility version 1.0.0)""",
        "otool -l": """      cmd LC_BUILD_VERSION
    minos 13.0""",
        "nm -m": imports,
        "lipo -archs": "arm64",
        "codesign --verify": "",
    }

    def output_of(*command: str | Path) -> str:
        return said[f"{command[0]} {command[1]}"]

    monkeypatch.setattr(check_bundle, "output_of", output_of)


def problems_of_whisper(tmp_path: Path) -> list[str]:
    program = tmp_path / "whisper-cli"
    program.write_bytes(b"program")
    program.chmod(0o755)
    return [p for p in check_bundle.check_program(program, PINS) if "not executable" not in p]


def test_imports_that_are_asked_for_first_are_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mac_tools_answer(monkeypatch, linesep.join(GUARDED))

    assert problems_of_whisper(tmp_path) == []


def test_a_call_into_a_newer_macos_than_the_app_accepts_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mac_tools_answer(monkeypatch, linesep.join((*GUARDED, UNGUARDED)))

    [problem] = problems_of_whisper(tmp_path)
    assert "_cblas_sgemm$NEWLAPACK$ILP64" in problem and "_dispatch_once_f" not in problem


def test_a_list_of_imports_that_cannot_be_read_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mac_tools_answer(monkeypatch, "nm: no symbols")

    [problem] = problems_of_whisper(tmp_path)
    assert "imports" in problem


def test_a_missing_program_is_one_problem(tmp_path: Path) -> None:
    problems = check_bundle.check_program(tmp_path / "ffmpeg", PINS)

    assert problems == [f"missing: {tmp_path / 'ffmpeg'}"]


def test_the_checks_cover_every_product() -> None:
    assert set(tools.PROGRAMS) == {c.product for c in PINS.components}


def whisper_tree(tmp_path: Path, rope_line: str) -> Path:
    files = {"LICENSE": "MIT License\n\nPermission is hereby granted, free of charge, to any."}
    for _name, file, marker in tools.WHISPER_VENDORED:
        files[file] = f"code\n/*\n{marker} two.\n*/\n"
    files["ggml/src/ggml-cpu/ops.cpp"] = f"// {rope_line}\n"
    files["ggml/src/ggml-metal/kernels/rope.metal"] = f"// {rope_line}\n"
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


def test_the_notice_of_the_rope_code_in_ggml_goes_with_whisper(tmp_path: Path) -> None:
    author = "Copyright (c) 2023 Jeffrey Quesnelle and Bowen Peng"
    tree = whisper_tree(tmp_path, f"MIT licensed. {author}.")

    collected = "".join(tools.license_sections(component("whisper.cpp"), tree))

    rope = collected[collected.index("YaRN") :]
    assert author in rope and "Permission is hereby granted" in rope
    assert author in NOTICES


def test_a_rope_file_that_names_another_author_stops_the_build(tmp_path: Path) -> None:
    tree = whisper_tree(tmp_path, "Copyright (c) 2027 Somebody Else.")

    with pytest.raises(tools.BuildError):
        tools.license_sections(component("whisper.cpp"), tree)


def test_a_library_packed_with_the_backend_that_the_notices_do_not_name_is_reported(
    tmp_path: Path,
) -> None:
    internal = tmp_path / "backend" / "_internal"
    internal.mkdir(parents=True)
    (tmp_path / "THIRD_PARTY.md").write_text(NOTICES, encoding="utf-8")
    # What PyInstaller packed in CI run 47493491420.
    for name in ("libcrypto.3.dylib", "libssl.3.dylib", "libncursesw.5.dylib"):
        (internal / name).write_bytes(b"library")

    assert check_bundle.unnamed_libraries(tmp_path) == []

    (internal / "libgdbm.6.dylib").write_bytes(b"library")
    assert check_bundle.unnamed_libraries(tmp_path) == ["libgdbm.6.dylib"]
