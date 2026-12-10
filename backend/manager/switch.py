"""Switching the active profile: what it needs, what is missing, and fetching the missing parts."""

from __future__ import annotations

from dataclasses import dataclass

from backend.core import notices
from backend.core.notices import Notice
from backend.manager.active import Active, resolve_active
from backend.manager.context import ManagerContext
from backend.manager.download import JobStatus
from backend.manager.inventory import active_assets, asset
from backend.manager.maintain import plan_of
from backend.manager.platforms import LINUX_X64
from backend.manager.profiles import Device, Profile, ProfileId, Selection, fits, selection_for
from backend.manager.registry import Runtime
from backend.manager.selftest import main_stages


@dataclass(frozen=True, slots=True)
class MissingAsset:
    id: str
    type: str
    size_bytes: int
    local_build: bool = False
    """The program is built on this machine by a script, not downloaded."""


@dataclass(frozen=True, slots=True)
class Requirements:
    missing: tuple[MissingAsset, ...]
    download_bytes: int


def requirements(ctx: ManagerContext, profile_id: ProfileId) -> Requirements:
    return needs_of(ctx, selection_for(profile_id, ctx.detect_hardware(), ctx.registry))


def needs_of(ctx: ManagerContext, selection: Selection) -> Requirements:
    """What `selection` still lacks to run a job with the saved settings. The one answer to "is
    this machine ready": the wizard, the home screen, the profile cards and the download of the
    missing items all read it."""
    local_llm = ctx.settings.current.llm.runs_in_app
    needed = set(active_assets(selection, ctx.registry, local_llm=local_llm))
    if ctx.selftest.fell_back(selection.profile.id):
        cpu = main_stages(selection.profile, Device.CPU, local_llm=local_llm)
        needed.update(runtime_id for _, runtime_id, _ in cpu)
    missing: list[MissingAsset] = []
    for asset_id in sorted(needed):
        found = asset(ctx.registry, asset_id)
        assert found is not None
        if not ctx.inventory.is_installed(asset_id):
            kind = "runtime" if isinstance(found, Runtime) else "model"
            local_build = isinstance(found, Runtime) and found.is_local_build
            missing.append(MissingAsset(asset_id, kind, found.size_bytes, local_build))
    return Requirements(tuple(missing), sum(m.size_bytes for m in missing))


def warnings_for(ctx: ManagerContext, profile: Profile) -> list[Notice]:
    hardware = ctx.detect_hardware()
    if fits(profile, hardware):
        return []
    named = profile.id.value
    if profile.min_unified_mib is not None:
        need = str(profile.min_unified_mib)
        if hardware.ram_mib:
            return [notices.SWITCH_LOW_MEMORY(have=str(hardware.ram_mib), profile=named, need=need)]
        return [notices.SWITCH_UNKNOWN_MEMORY(profile=named, need=need)]
    need = str(profile.min_vram_mib)
    if hardware.gpu_probe_failed:
        return [notices.SWITCH_GPU_UNCHECKED(profile=named, need=need)]
    if hardware.vram_mib:
        return [notices.SWITCH_LOW_VRAM(have=str(hardware.vram_mib), profile=named, need=need)]
    if hardware.platform == LINUX_X64:
        return [notices.SWITCH_NO_GPU_LINUX(profile=named, need=need)]
    return [notices.SWITCH_NO_GPU(profile=named, need=need)]


def download_missing(ctx: ManagerContext, profile_id: ProfileId) -> list[JobStatus]:
    """Start the downloads that fetch what the profile lacks. A runtime's add-ons and a model's
    needs come with it, so they get no job of their own, and the jobs add up to the listed size."""
    missing = [item.id for item in requirements(ctx, profile_id).missing]
    models = ctx.registry.models
    carried = {
        need for asset_id in missing if asset_id in models for need in models[asset_id].needs
    }
    jobs: list[JobStatus] = []
    for asset_id in missing:
        found = ctx.registry.runtimes.get(asset_id)
        if asset_id in carried or (
            found is not None and (found.executable is None or found.is_local_build)
        ):
            continue
        jobs.append(ctx.runner.submit(plan_of(ctx, asset_id).without_present_shared()))
    return jobs


def current(ctx: ManagerContext) -> Active:
    return resolve_active(ctx.settings.current, ctx.detect_hardware(), ctx.registry)
