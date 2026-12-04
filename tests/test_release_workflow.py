"""Guards in the release pipeline that only review protected before: release.yml's draft and secret
gating, build.ps1's refusal of an FFmpeg zip whose hash is not the pinned one, and a latest.json
from build.ps1 that the release check accepts."""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from minisign_support import Signer, pubkey, sign

from scripts.check_release_files import problems

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
BUILD = ROOT / "installer" / "build.ps1"
PUSH_ONLY = "github.event_name == 'push'"
RELEASE_ON_PUSH = "${{ github.event_name == 'push' && 'release' || '' }}"


def _lines() -> list[str]:
    text = WORKFLOW.read_text(encoding="utf-8")
    stripped = (re.sub(r"(^|\s)#.*$", "", line).rstrip() for line in text.splitlines())
    return [line for line in stripped if line.strip()]


def _blocks(lines: list[str], indent: int) -> dict[str, list[str]]:
    """The keys at exactly `indent` spaces, each with its own line and the lines under it."""
    out: dict[str, list[str]] = {}
    key = None
    for line in lines:
        match = re.match(rf"^ {{{indent}}}([\w-]+):", line)
        if match:
            key = match.group(1)
            out[key] = []
        if key is not None:
            out[key].append(line)
    return out


def _jobs() -> dict[str, list[str]]:
    return _blocks(_blocks(_lines(), 0)["jobs"][1:], 2)


def _steps(job: list[str]) -> list[list[str]]:
    steps: list[list[str]] = []
    for line in job:
        if line.startswith("      - "):
            steps.append([])
        if steps:
            steps[-1].append(line)
    return steps


JOB_KEY = "    "
STEP_KEY = "(?:      - |        )"


def _value(lines: list[str], indent: str, key: str) -> str | None:
    """The value of `key` set on this job (indent JOB_KEY) or this step (indent STEP_KEY)."""
    for line in lines:
        match = re.match(rf"^{indent}{key}: (.*)$", line)
        if match:
            return match.group(1).strip()
    return None


def _reads_secrets(line: str) -> bool:
    """Whether the line reads the secrets context: secrets.X, secrets['X'] or toJSON(secrets)."""
    return re.search(r"\bsecrets\s*[.\[)]", line) is not None


def test_the_release_is_a_draft_of_a_tag_that_exists() -> None:
    text = " ".join(_lines()).replace("\\ ", " ")
    commands = text.split("gh release create")[1:]
    assert commands, "release.yml creates no release"
    for command in commands:
        assert re.search(r"\s--draft(\s|$)", command), "the release must stay a draft"
        assert re.search(r"\s--verify-tag(\s|$)", command), "the release must name an existing tag"
    assert not re.search(r"--draft=|draft\W*(=|:)\W*false", text, re.IGNORECASE), "undrafts"
    assert "gh release edit" not in text, "only the operator publishes the draft"


def test_the_draft_job_uploads_only_files_the_updater_accepts() -> None:
    draft = _jobs()["draft"]
    assert _value(draft, JOB_KEY, "continue-on-error") is None
    (step,) = [s for s in _steps(draft) if any("gh release create" in line for line in s)]
    assert _value(step, STEP_KEY, "continue-on-error") is None
    assert _value(step, STEP_KEY, "shell") is None, "the default bash -e stops at a failed check"
    run = [line.strip() for line in step]
    check = next(i for i, line in enumerate(run) if "check_release_files.py" in line)
    create = next(i for i, line in enumerate(run) if "gh release create" in line)
    assert check < create
    assert re.fullmatch(
        r'[A-Z_]+=\$\(python3 scripts/check_release_files\.py dist "\$VERSION"\)', run[check]
    ), "a plain assignment fails the step when the check fails; signed, so no --unsigned"
    assert not any(re.search(r"set \+e|\|\||trap ", line) for line in run[: create + 1])


def test_the_workflow_runs_only_on_v_tags_and_pull_requests() -> None:
    triggers = _blocks(_blocks(_lines(), 0)["on"][1:], 2)
    assert set(triggers) == {"push", "pull_request"}
    assert triggers["push"][1:] == ['    tags: ["v*"]']


def test_only_jobs_in_the_release_environment_see_the_secrets() -> None:
    top = _blocks(_lines(), 0)
    outside = [line for key, lines in top.items() if key != "jobs" for line in lines]
    assert not [line for line in outside if _reads_secrets(line)]
    assert not [line for line in _lines() if re.search(r"secrets:\s*inherit", line)]
    seeing = {name: job for name, job in _jobs().items() if any(_reads_secrets(s) for s in job)}
    assert seeing, "no job reads the signing secrets"
    for name, job in seeing.items():
        environment = _value(job, JOB_KEY, "environment")
        push_job = _value(job, JOB_KEY, "if") == PUSH_ONLY
        assert environment == RELEASE_ON_PUSH or (push_job and environment == "release"), name


def test_no_pull_request_run_reaches_the_secrets() -> None:
    for name, job in _jobs().items():
        job_if = _value(job, JOB_KEY, "if") or ""
        for step in _steps(job):
            if any(_reads_secrets(line) for line in step):
                step_if = _value(step, STEP_KEY, "if")
                assert PUSH_ONLY in {job_if, step_if}, f"{name}: {step[0].strip()}"


POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")

# Loads build.ps1's FFmpeg functions by its own parser, with a download that serves $Served.
HARNESS = r"""
param([string]$BuildPs1, [string]$Dir, [string]$Served, [string]$Pin)
$ErrorActionPreference = 'Stop'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($BuildPs1, [ref]$null, [ref]$null)
$found = $ast.FindAll({
    param($n)
    $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
        $n.Name -like '*-PinnedFFmpeg'
}, $true)
foreach ($f in $found) { . ([scriptblock]::Create($f.Extent.Text)) }
$ffmpeg = Get-Content (Join-Path (Split-Path $BuildPs1) 'ffmpeg.json') -Raw | ConvertFrom-Json
if ($Pin) { $ffmpeg.sha256 = $Pin }
function Invoke-WebRequest($Uri, $OutFile, [switch]$UseBasicParsing) {
    [IO.File]::WriteAllText($OutFile, $Served)
}
$zip = Join-Path $Dir $ffmpeg.file
try { Get-PinnedFFmpeg $zip; "ACCEPTED $(Test-Path $zip)" }
catch { "REFUSED $($_.Exception.Message)" }
"LEFT $((Get-ChildItem $Dir -Exclude harness.ps1).Name -join ',')"
"""


def _fetch(tmp_path: Path, served: str, pin: str = "") -> str:
    assert POWERSHELL
    script = tmp_path / "harness.ps1"
    script.write_text(HARNESS, encoding="utf-8")
    args = [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]
    args += [str(script), "-BuildPs1", str(BUILD), "-Dir", str(tmp_path), "-Served", served]
    if pin:
        args += ["-Pin", pin]
    result = subprocess.run(args, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    return result.stdout


# Runs build.ps1's own latest.json block, found by its parser, with the variables the build sets.
LATEST_HARNESS = r"""
param([string]$BuildPs1, [string]$Dir, [string]$Asset)
$ErrorActionPreference = 'Stop'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($BuildPs1, [ref]$null, [ref]$null)
$block = $ast.Find({
    param($n)
    $n -is [System.Management.Automation.Language.IfStatementAst] -and
        $n.Clauses[0].Item1.Extent.Text -eq '$UpdateBaseUrl'
}, $true)
$version = '1.2.3'
$Notes = "first line`nsecond line"
$signature = Join-Path $Dir "$Asset.sig"
$release = $Dir
$asset = $Asset
$UpdateBaseUrl = 'https://github.com/o/r/releases/download/v1.2.3/'
. ([scriptblock]::Create($block.Extent.Text))
"""


@pytest.mark.skipif(POWERSHELL is None, reason="build.ps1 needs PowerShell")
def test_the_latest_json_the_build_writes_passes_the_release_check(tmp_path: Path) -> None:
    assert POWERSHELL
    release = tmp_path / "release"
    release.mkdir()
    asset = "Video-Subtitle-Translator_1.2.3_x64-setup.exe"
    signer = Signer(b"\x02" * 32)
    signed = sign(signer, b"installer", "timestamp:1\tfile:x\tversion:1.2.3").text()
    (release / asset).write_bytes(b"installer")
    (release / f"{asset}.sig").write_text(signed, encoding="utf-8")
    script = tmp_path / "harness.ps1"
    script.write_text(LATEST_HARNESS, encoding="utf-8")
    args = [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]
    args += [str(script), "-BuildPs1", str(BUILD), "-Dir", str(release), "-Asset", asset]
    result = subprocess.run(args, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    sums = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in release.iterdir()]
    (release / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    assert problems(release, "1.2.3", trusted_key=pubkey(signer.public)) == []


@pytest.mark.skipif(POWERSHELL is None, reason="build.ps1 needs PowerShell")
def test_build_refuses_an_ffmpeg_zip_whose_hash_is_not_pinned(tmp_path: Path) -> None:
    out = _fetch(tmp_path, "not the pinned zip")
    assert "REFUSED The pinned FFmpeg" in out
    assert out.count("its SHA-256 differs from installer/ffmpeg.json") == 2
    assert "LEFT \n" in out or out.rstrip().endswith("LEFT")


@pytest.mark.skipif(POWERSHELL is None, reason="build.ps1 needs PowerShell")
def test_build_keeps_an_ffmpeg_zip_with_the_pinned_hash(tmp_path: Path) -> None:
    served = "the pinned zip"
    out = _fetch(tmp_path, served, hashlib.sha256(served.encode()).hexdigest())
    assert "ACCEPTED True" in out
