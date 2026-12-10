"""A folder of corresponding source as scripts/release_sources.py leaves it, small enough for a
test, built from the repository's own pins."""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _sources_module():  # noqa: ANN202
    spec = importlib.util.spec_from_file_location(
        "release_sources", ROOT / "scripts" / "release_sources.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, module)
    spec.loader.exec_module(module)
    return module


def source_folder(root: Path, platform: str) -> Path:
    """Holds what the check asks of `platform`: FFmpeg, the BtbN scripts and whisper.cpp at the
    pinned commits, two library stages, sources.json and the readme, and for Linux the Ubuntu
    and GCC runtime sources."""
    sources = _sources_module()
    pins = sources.load_pins()
    out = root / f"{platform}-sources"
    shutil.rmtree(out, ignore_errors=True)
    for path in (
        f"FFmpeg/FFmpeg-{pins['ffmpeg']['commit']}.tar.gz",
        f"FFmpeg-Builds/FFmpeg-Builds-{pins['btbn']['commit']}.tar.gz",
        f"whisper.cpp/whisper.cpp-{pins['whisper']['commit']}.tar.gz",
        "libraries/50-openh264.tar.xz",
        "libraries/50-libass.tar.xz",
    ):
        (out / path).parent.mkdir(parents=True, exist_ok=True)
        (out / path).write_bytes(path.encode("utf-8"))
    manifest = sources.read_manifest(out)
    manifest.update(platform=platform, pins=pins)
    manifest["stages"] = {"50-openh264": {}, "50-libass": {}}
    if platform == "linux":
        folder = out / "ubuntu" / "glib2.0_2.72.4-0ubuntu2"
        folder.mkdir(parents=True)
        (folder / "glib2.0_2.72.4-0ubuntu2.dsc").write_text("Source: glib2.0\n", encoding="utf-8")
        manifest["ubuntu"] = {
            "sources": [
                {"source": "glib2.0", "version": "2.72.4-0ubuntu2", "packages": [], "files": []}
            ]
        }
        gcc = pins["gcc_runtime"]
        manifest["gcc_runtime"] = {"numpy": gcc["numpy"], "libraries": {}}
        for name, pin in gcc["libraries"].items():
            path = out / "gcc-runtime" / pin["source"]["name"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode("utf-8"))
            manifest["gcc_runtime"]["libraries"][name] = {
                **{k: pin[k] for k in ("soname", "license", "gcc", "binary_package", "build_id")},
                "source": {"name": pin["source"]["name"], "sha256": "0" * 64, "from": "a mirror"},
                "files": [f"usr/lib/Yimu/backend/_internal/{name}-1.so"],
            }
    sources.write_manifest(out, manifest)
    return out
