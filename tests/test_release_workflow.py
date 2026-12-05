"""Guards in the release pipeline that only review protected before: release.yml's draft and secret
gating, the pinned actions of every workflow, and build.ps1's refusal of an FFmpeg zip whose hash is
not the pinned one."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest
from minisign_support import Signer, pubkey, sign

from scripts.check_release_files import problems

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
BUILD = ROOT / "installer" / "build.ps1"
PUSH_ONLY = "github.event_name == 'push'"
RELEASE_ON_PUSH = "${{ github.event_name == 'push' && 'release' || '' }}"


def _lines(text: str | None = None) -> list[str]:
    text = WORKFLOW.read_text(encoding="utf-8") if text is None else text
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
    """Whether the line reads the secrets context: secrets.X, secrets['X'] or toJSON(secrets), in
    any letter case, as GitHub reads context names."""
    return re.search(r"\bsecrets\s*[.\[)]", line, re.IGNORECASE) is not None


def _reading_secrets() -> dict[str, list[str]]:
    jobs = {name: job for name, job in _jobs().items() if any(_reads_secrets(s) for s in job)}
    assert jobs, "no job reads the signing secrets"
    return jobs


def _joined(lines: list[str]) -> list[str]:
    """The lines with each continued one joined, and their spaces made single."""
    text = re.sub(r"[\\`]\n", " ", "\n".join(lines))
    return [" ".join(line.split()) for line in text.split("\n")]


def _commands(lines: list[str]) -> list[str]:
    parts = (part for line in _joined(lines) for part in re.split(r";|&&?|\|\|?|\$\(|<\(|`", line))
    return [part.strip() for part in parts if part.strip()]


RELEASE_CREATE = r"gh release create "
API_READ = r"""gh api(?=\s)(?!.*\s["']?(-[a-zA-Z]*[XfF]|--method|--field|--raw-field|--input))"""
ALLOWED_GH = f"{RELEASE_CREATE}|{API_READ}"


def _calls(texts: list[str], command: str) -> list[str]:
    """Each text from the first `command` in it to its end."""
    return [found.group() for text in texts for found in re.finditer(rf"\b{command}\s.*", text)]


def _assert_only_drafts(lines: list[str]) -> None:
    """Of everything release.yml asks `gh` to do, only a draft release of an existing tag writes."""
    commands = _commands(lines)
    creates = [c for c in commands if "gh release create " in c]
    assert creates, "release.yml creates no release"
    for create in creates:
        assert re.search(r"\s--draft(\s|$)", create), "the release must stay a draft"
        assert re.search(r"\s--verify-tag(\s|$)", create), "the release must name an existing tag"
    for call in _calls(commands, "gh"):
        assert re.match(ALLOWED_GH, call), f"only the operator changes a release: {call}"
    # A `|` or `;` inside a quoted filter ends no command, so a write flag counts to the line's end.
    for call in _calls(_joined(lines), "gh api"):
        assert re.match(API_READ, call), f"only the operator changes a release: {call}"
    text = "\n".join(commands)
    assert not re.search(r"draft[\"']?\s*=|draft\W*:\W*false", text, re.IGNORECASE), "undrafts"


def test_the_release_is_a_draft_of_a_tag_that_exists() -> None:
    _assert_only_drafts(_lines())


NEXT_LINE = "\n          "
RELEASE_URL = '"repos/$GITHUB_REPOSITORY/releases/$ID"'
# Writes a change to the draft step could add after its `gh release create`.
WRITES = [
    ' || gh release create "$TAG" dist/* --repo "$GITHUB_REPOSITORY"',
    ' || gh release create "$TAG" dist/*',
    ' || gh release upload "$TAG" dist/* --repo "$GITHUB_REPOSITORY" --clobber',
    f'{NEXT_LINE}gh api {RELEASE_URL} | gh release delete "$TAG" --yes',
    f"{NEXT_LINE}gh api -X DELETE {RELEASE_URL}",
    f"{NEXT_LINE}gh api -iXDELETE {RELEASE_URL}",
    f"{NEXT_LINE}gh api --method PATCH {RELEASE_URL}",
    f"{NEXT_LINE}gh api --method=PATCH {RELEASE_URL}",
    f'{NEXT_LINE}FIELD="$A=$B"; gh api -F "$FIELD" {RELEASE_URL}',
    f"{NEXT_LINE}gh api {RELEASE_URL} --jq '.id | tostring' -X DELETE",
    f'{NEXT_LINE}gh api "-X" DELETE {RELEASE_URL}',
    f"{NEXT_LINE}gh api '--method=PATCH' {RELEASE_URL}",
    ' & gh release delete "$TAG" --yes',
    ' --target "`gh release delete $TAG --yes`"',
    ' < <(gh release delete "$TAG" --yes)',
]


@pytest.mark.parametrize("write", WRITES)
def test_a_write_added_to_the_draft_step_is_refused(write: str) -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    end = '--notes-file "$RUNNER_TEMP/notes.md"'
    assert text.count(end) == 1
    with pytest.raises(AssertionError, match="draft|existing tag|operator"):
        _assert_only_drafts(_lines(text.replace(end, end + write)))


def test_only_a_tag_push_drafts_a_release() -> None:
    assert _value(_jobs()["draft"], JOB_KEY, "if") == PUSH_ONLY


def test_only_the_draft_job_may_write() -> None:
    assert _blocks(_lines(), 0)["permissions"] == ["permissions: {}"]
    for name, job in _jobs().items():
        granted = _blocks(job, 4).get("permissions", [])
        if name == "draft":
            assert granted == ["    permissions:", "      contents: write"]
        else:
            assert not any("write" in line for line in granted), name


# `!cancelled()` lets a pull request build with the tests skipped, so the results are checked here.
SIGNING_IF = (
    "${{ !cancelled() && needs.version.result == 'success'"
    " && (needs.tests.result == 'success' || needs.tests.result == 'skipped')"
)


def test_a_tag_is_signed_only_after_its_tests_passed() -> None:
    tests = _jobs()["tests"]
    assert _value(tests, JOB_KEY, "if") == PUSH_ONLY
    assert _value(tests, JOB_KEY, "uses") == "./.github/workflows/ci.yml"
    for name, job in _reading_secrets().items():
        assert "tests" in re.findall(r"[\w-]+", _value(job, JOB_KEY, "needs") or ""), name
        _assert_runs_after_its_needs(name, job)


def _assert_runs_after_its_needs(name: str, job: list[str]) -> None:
    """`!cancelled()` alone would run a job after a failed need, so each one is named."""
    needs = re.findall(r"[\w-]+", _value(job, JOB_KEY, "needs") or "")
    others = "".join(
        f" && needs.{need}.result == 'success'"
        for need in needs
        if need not in ("version", "tests")
    )
    assert _value(job, JOB_KEY, "if") == f"{SIGNING_IF}{others} }}}}", name


def test_the_draft_holds_the_mac_app_built_from_clean_after_the_tests() -> None:
    jobs = _jobs()
    mac, files = jobs["mac"], jobs["files"]
    assert _value(mac, JOB_KEY, "uses") == "./.github/workflows/mac-bundle.yml"
    assert "      fresh: ${{ github.event_name == 'push' }}" in mac
    _assert_runs_after_its_needs("mac", mac)
    _assert_runs_after_its_needs("files", files)
    assert _value(files, JOB_KEY, "needs") == "[version, tests, installer, mac]"
    assert _value(files, JOB_KEY, "environment") == RELEASE_ON_PUSH
    assert _value(jobs["draft"], JOB_KEY, "needs") == "[version, files]"


def test_the_step_that_holds_the_key_for_the_mac_update_only_signs() -> None:
    files = _jobs()["files"]
    (step,) = [s for s in _steps(files) if any(_reads_secrets(line) for line in s)]
    assert _value(step, STEP_KEY, "if") == PUSH_ONLY
    held = [line.strip().split(":")[0] for line in step if line.startswith("          ")]
    assert held == ["TAURI_SIGNING_PRIVATE_KEY", "TAURI_SIGNING_PRIVATE_KEY_PASSWORD"]
    run = _value(step, STEP_KEY, "run") or ""
    assert run.startswith("node app/node_modules/@tauri-apps/cli/tauri.js signer sign ")
    assert not re.search(r"[;&|<>`]|\$\(", run), "the key is held for one program"
    assert not any(re.search(r"cargo|tauri(\.js)? build|npm run|pip |uv ", line) for line in files)
    assert any("npm --prefix app ci --ignore-scripts" in line for line in files)


def test_the_mac_app_is_built_once_for_a_pull_request() -> None:
    mac = (WORKFLOW.parent / "mac-bundle.yml").read_text(encoding="utf-8")
    triggers = _blocks(_blocks(_lines(mac), 0)["on"][1:], 2)
    assert set(triggers) == {"workflow_dispatch", "workflow_call"}


USES_KEY = r"""(?<![\w-])["']?uses["']?[ \t]*:[ \t]*([^\s,}]*)"""


def _assert_pinned(text: str) -> None:
    """Each `uses` key names, on its own line, a commit or a file of this repository. Comments are
    left in unless they fill the line, because a `#` may also stand inside a quoted value."""
    lines = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    used = [action for line in lines for action in re.findall(USES_KEY, line)]
    assert used, "no action is used"
    for action in used:
        pinned = re.fullmatch(r"[\w.-]+(/[\w.-]+)+@[0-9a-f]{40}", action)
        assert pinned or action.startswith("./"), f"not pinned to a commit: {action!r}"


def test_every_action_of_every_workflow_is_pinned_to_a_commit() -> None:
    workflows = sorted(WORKFLOW.parent.glob("*.y*ml"))
    assert {"ci.yml", "release.yml"} <= {path.name for path in workflows}
    for path in workflows:
        _assert_pinned(path.read_text(encoding="utf-8"))


# Steps with an action named by its tag, each written in a way YAML allows.
UNPINNED = [
    "- uses: actions/checkout@v4",
    '- uses: "actions/checkout@v4"',
    "- {uses: actions/checkout@v4}",
    "- uses:\n          actions/checkout@v4",
    "- uses: >-\n          actions/checkout@v4",
    '- "uses": actions/checkout@v4',
    "- 'uses' : actions/checkout@v4",
    '- {name: "step # 1", uses: actions/checkout@v4}',
]


@pytest.mark.parametrize("step", UNPINNED)
def test_an_unpinned_action_is_refused_however_it_is_written(step: str) -> None:
    ci = (WORKFLOW.parent / "ci.yml").read_text(encoding="utf-8")
    with pytest.raises(AssertionError, match="not pinned"):
        _assert_pinned(f"{ci}\n      {step}\n")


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
        r'[A-Z_]+=\$\(python3 scripts/check_release_files\.py dist "\$VERSION" --mac\)', run[check]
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
    assert not [line for line in _lines() if re.search(r"secrets:\s*inherit", line, re.IGNORECASE)]
    for name, job in _reading_secrets().items():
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


LATEST_HARNESS = r"""
param([string]$BuildPs1, [string]$Dir, [string]$Asset, [string]$Culture, [string]$Variant)
$ErrorActionPreference = 'Stop'
if ($Culture) {
    $ci = [Globalization.CultureInfo]::new($Culture, $false)
    if ($Variant -eq 'rocCalendar') {
        $ci.DateTimeFormat.Calendar = [Globalization.TaiwanCalendar]::new()
    }
    if ($Variant -eq 'dotTime') { $ci.DateTimeFormat.TimeSeparator = '.' }
    [Threading.Thread]::CurrentThread.CurrentCulture = $ci
}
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
([datetime]'2026-01-02T03:04:05').ToString('yyyy HH:mm')
"""


# The culture, a change to it, and how it writes 03:04 on 2 January 2026.
CULTURES = [
    ("", "", "2026 03:04"),
    ("fi-FI", "", "2026 03.04"),
    ("zh-TW", "dotTime", "2026 03.04"),
    ("zh-TW", "rocCalendar", "115 03:04"),
    ("th-TH", "", "2569 03:04"),
]


@pytest.mark.skipif(POWERSHELL is None, reason="build.ps1 needs PowerShell")
@pytest.mark.parametrize(("culture", "variant", "written"), CULTURES)
def test_the_latest_json_the_build_writes_passes_the_release_check(
    tmp_path: Path, culture: str, variant: str, written: str
) -> None:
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
    if culture:
        args += ["-Culture", culture]
    if variant:
        args += ["-Variant", variant]
    before = datetime.now(UTC).replace(microsecond=0)
    result = subprocess.run(args, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    if culture:
        assert result.stdout.splitlines()[-1] == written, "the culture was not in force"
    pub_date = json.loads((release / "latest.json").read_text(encoding="utf-8"))["pub_date"]
    stamped = datetime.strptime(pub_date, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    assert before <= stamped <= datetime.now(UTC), "the build time, in the Gregorian calendar"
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
