"""Guards in the release pipeline that only review protected before: release.yml's draft and secret
gating, the pinned actions of every workflow, which script gets the updater key, and build.ps1's
refusal of an FFmpeg zip whose hash is not the pinned one."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from minisign_support import Signer, pubkey, sign

from scripts.check_release_files import (
    linux_names,
    linux_sources_name,
    mac_names,
    problems,
    windows_sources_name,
)
from scripts.version import found

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
BUILD = ROOT / "installer" / "build.ps1"
SIGN = ROOT / "installer" / "sign.ps1"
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
TESTED = (
    "${{ !cancelled() && needs.version.result == 'success'"
    " && (needs.tests.result == 'success' || needs.tests.result == 'skipped')"
)
BUILD_IF = TESTED + " }}"
SIGNING_IF = (
    TESTED
    + " && needs.installer.result == 'success' && needs.mac.result == 'success'"
    + " && needs.linux.result == 'success' && needs.windows-sources.result == 'success' }}"
)


def test_a_tag_is_signed_only_after_its_tests_passed() -> None:
    tests = _jobs()["tests"]
    assert _value(tests, JOB_KEY, "if") == PUSH_ONLY
    assert _value(tests, JOB_KEY, "uses") == "./.github/workflows/ci.yml"
    for name, job in _reading_secrets().items():
        assert "tests" in re.findall(r"[\w-]+", _value(job, JOB_KEY, "needs") or ""), name
        assert _value(job, JOB_KEY, "if") == SIGNING_IF, name
    for built in ("installer", "mac", "linux", "windows-sources"):
        job = _jobs()[built]
        assert "tests" in re.findall(r"[\w-]+", _value(job, JOB_KEY, "needs") or ""), built
        assert _value(job, JOB_KEY, "if") == BUILD_IF, built


def _artifact_names(workflows: list[Path], action: str) -> list[str]:
    names: list[str] = []
    for path in workflows:
        text = path.read_text(encoding="utf-8")
        for step in re.split(r"(?m)^      - ", text):
            if f"actions/{action}-artifact@" in step:
                match = re.search(r"(?m)^ {10}name: (.+)$", step)
                assert match, f"{path.name}: a {action}-artifact step without a name"
                names.append(match.group(1).strip())
    return names


def test_every_artifact_the_release_downloads_is_uploaded_under_that_name() -> None:
    bundles = [WORKFLOW.parent / "mac-bundle.yml", WORKFLOW.parent / "linux-bundle.yml"]
    downloaded = _artifact_names([WORKFLOW], "download")
    uploaded = _artifact_names([WORKFLOW, *bundles], "upload")
    assert downloaded
    assert not [name for name in downloaded if name not in uploaded], (downloaded, uploaded)


def test_the_unsigned_windows_installer_artifact_says_so() -> None:
    name = "windows-installer-unsigned-${{ needs.version.outputs.version }}"
    assert _artifact_names([WORKFLOW], "upload").count(name) == 1
    assert _artifact_names([WORKFLOW], "download").count(name) == 1
    assert "unsigned-installer-" not in WORKFLOW.read_text(encoding="utf-8")


def test_the_draft_holds_the_mac_app_built_from_clean() -> None:
    jobs = _jobs()
    assert _value(jobs["mac"], JOB_KEY, "uses") == "./.github/workflows/mac-bundle.yml"
    assert "      fresh: ${{ github.event_name == 'push' }}" in jobs["mac"]
    assert (
        _value(jobs["sign"], JOB_KEY, "needs")
        == "[version, tests, installer, mac, linux, windows-sources]"
    )


def test_the_draft_holds_the_linux_app_built_from_clean() -> None:
    linux = _jobs()["linux"]
    assert _value(linux, JOB_KEY, "uses") == "./.github/workflows/linux-bundle.yml"
    assert "      fresh: ${{ github.event_name == 'push' }}" in linux
    sign_job = "\n".join(_jobs()["sign"])
    assert "          name: linux-app" in sign_job
    assert "python -m scripts.linux_release dist" in sign_job


def test_the_release_holds_the_sources_of_the_windows_and_the_linux_programs() -> None:
    jobs = _jobs()
    sources = "\n".join(jobs["windows-sources"])
    assert "release_sources.py btbn --platform windows" in sources
    assert "          name: windows-corresponding-source" in sources
    linux = (WORKFLOW.parent / "linux-bundle.yml").read_text(encoding="utf-8")
    assert "release_sources.py btbn --platform linux" in linux
    assert "release_sources.py ubuntu --appdir" in linux
    assert "release_sources.py gcc-runtime --appdir" in linux
    assert "          name: linux-corresponding-source" in linux
    sign_job = "\n".join(jobs["sign"])
    assert "          name: windows-corresponding-source" in sign_job
    assert "          name: linux-corresponding-source" in sign_job
    assert "python -m scripts.source_release dist" in sign_job
    assert "--windows windows/sources --linux linux/sources" in sign_job
    checks = [
        line.strip() for line in jobs["sign"] + jobs["draft"] if "check_release_files" in line
    ]
    whole = [line for line in checks if "--mac" in line]
    assert whole
    assert all("--windows-sources" in line for line in whole), whole
    draft = "\n".join(jobs["draft"])
    for name in ("WINDOWS_SOURCES", "LINUX_SOURCES"):
        assert f"${{{name}}}" in draft


@pytest.mark.parametrize("bundle", ["mac-bundle.yml", "linux-bundle.yml"])
def test_the_mac_and_linux_apps_are_built_once_for_a_pull_request(bundle: str) -> None:
    text = (WORKFLOW.parent / bundle).read_text(encoding="utf-8")
    triggers = _blocks(_blocks(_lines(text), 0)["on"][1:], 2)
    assert set(triggers) == {"workflow_dispatch", "workflow_call"}


def test_one_step_holds_the_key_and_its_job_builds_nothing() -> None:
    holding = [
        (name, step)
        for name, job in _jobs().items()
        for step in _steps(job)
        if any(_reads_secrets(line) for line in step)
    ]
    assert [name for name, _ in holding] == ["sign"]
    sign_job = _jobs()["sign"]
    # No secret on the job itself: only the one step's environment names them.
    assert sum(map(_reads_secrets, sign_job)) == sum(map(_reads_secrets, holding[0][1]))
    commands = _commands(sign_job)
    assert not [c for c in commands if re.search(r"build\.ps1|\bcargo\b|\buv\b|\bnpx\b", c)]
    assert not any("setup-uv" in line for line in sign_job)
    installs = [c for c in commands if re.search(r"\bnpm\b.*\b(ci|install|i)\b", c)]
    assert installs == ["run: npm --prefix app ci --ignore-scripts"]


def test_the_job_that_builds_has_no_environment_and_no_secret() -> None:
    installer = _jobs()["installer"]
    assert _value(installer, JOB_KEY, "environment") is None
    assert not any(map(_reads_secrets, installer))
    assert any("./installer/build.ps1" in line for line in installer)


def test_the_release_check_after_signing_uses_the_key_the_app_trusts() -> None:
    (step,) = [s for s in _steps(_jobs()["sign"]) if any(map(_reads_secrets, s))]
    checks = [c for c in _commands(step) if "check_release_files.py" in c]
    assert checks == [
        'python scripts/check_release_files.py dist "${{ needs.version.outputs.version }}"'
        " --mac --linux --windows-sources"
    ]


def test_the_draft_is_made_from_what_the_signing_job_uploaded() -> None:
    draft, sign_job = _jobs()["draft"], _jobs()["sign"]
    assert _value(draft, JOB_KEY, "needs") == "[version, sign]"
    signed = "          name: installer-${{ needs.version.outputs.version }}"
    assert signed in draft
    assert signed in sign_job
    assert signed not in _jobs()["installer"]


def test_the_workflow_installs_the_uv_that_knows_the_pinned_python() -> None:
    pin = json.loads((ROOT / "installer" / "python.json").read_text(encoding="utf-8"))
    (step,) = [s for s in _steps(_jobs()["installer"]) if any("setup-uv@" in x for x in s)]
    assert f'          version: "{pin["uv"]}"' in step
    assert any(re.fullmatch(r"          checksum: [0-9a-f]{64}", line) for line in step)


@pytest.mark.parametrize("bundle", ["mac-bundle.yml", "linux-bundle.yml"])
def test_the_mac_and_linux_workflows_check_the_uv_they_download(bundle: str) -> None:
    text = (WORKFLOW.parent / bundle).read_text(encoding="utf-8")
    jobs = _blocks(_blocks(_lines(text), 0)["jobs"][1:], 2)
    steps = [s for job in jobs.values() for s in _steps(job) if any("setup-uv@" in x for x in s)]
    assert steps
    for step in steps:
        assert any(re.fullmatch(r"          checksum: [0-9a-f]{64}", line) for line in step)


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
        r'[A-Z_]+=\$\(python3 scripts/check_release_files\.py dist "\$VERSION"'
        r" --mac --linux --windows-sources\)",
        run[check],
    ), "a plain assignment fails the step when the check fails; signed, so no --unsigned"
    assert not any(re.search(r"set \+e|\|\||trap ", line) for line in run[: create + 1])


def test_the_release_notes_name_the_mac_files_the_release_holds() -> None:
    # Only a tag runs this step, so a pull request run does not show a name that no file has.
    run = [line.strip() for line in _jobs()["draft"]]
    names = mac_names("${VERSION}")
    assert f'DMG="{names.dmg}"' in run
    assert f'SOURCES="{names.sources}"' in run
    linux = linux_names("${VERSION}")
    assert f'APPIMAGE="{linux.appimage}"' in run
    assert f'DEB="{linux.deb}"' in run
    assert f'WINDOWS_SOURCES="{windows_sources_name("${VERSION}")}"' in run
    assert f'LINUX_SOURCES="{linux_sources_name("${VERSION}")}"' in run
    # Every language of the template names both zips next to the file they belong to.
    text = (ROOT / "installer/release-notes.md").read_text(encoding="utf-8")
    assert text.count("${WINDOWS_SOURCES}") == text.count("${LINUX_SOURCES}") == 2


@pytest.mark.parametrize(
    "page",
    [
        "docs/GUIDE.zh-TW.md",
        "installer/release-notes.md",
        "docs/MAC-CHECK.zh-TW.md",
        "docs/RELEASE-PLAN.zh-TW.md",
    ],
)
def test_a_taiwan_reader_is_told_the_gatekeeper_button_macos_shows(page: str) -> None:
    # https://support.apple.com/zh-tw/102445. It is not the zh-CN name in other characters.
    text = (ROOT / page).read_text(encoding="utf-8")
    assert "強制打開" in text
    assert "仍要打開" not in text


def test_the_mac_checks_reopen_the_app_before_they_try_the_icon_colors() -> None:
    # The step before this part ends by quitting the app, and the steps are numbered from 1 again.
    text = (ROOT / "docs/MAC-CHECK.zh-TW.md").read_text(encoding="utf-8")
    before, part = text.split("### 圖示顏色")
    assert "按 Cmd+Q 結束" in before.rsplit("\n9. ", 1)[1]
    first = next(line for line in part.splitlines() if line.startswith("1. "))
    assert "重新打開 App" in first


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
param([string]$SignPs1, [string]$Dir, [string]$Asset, [string]$Culture, [string]$Variant)
$ErrorActionPreference = 'Stop'
if ($Culture) {
    $ci = [Globalization.CultureInfo]::new($Culture, $false)
    if ($Variant -eq 'rocCalendar') {
        $ci.DateTimeFormat.Calendar = [Globalization.TaiwanCalendar]::new()
    }
    if ($Variant -eq 'dotTime') { $ci.DateTimeFormat.TimeSeparator = '.' }
    [Threading.Thread]::CurrentThread.CurrentCulture = $ci
}
$ast = [System.Management.Automation.Language.Parser]::ParseFile($SignPs1, [ref]$null, [ref]$null)
$block = $ast.Find({
    param($n)
    $n -is [System.Management.Automation.Language.IfStatementAst] -and
        $n.Clauses[0].Item1.Extent.Text -eq '$UpdateBaseUrl'
}, $true)
$version = '1.2.3'
$Notes = "first line`nsecond line"
$release = $Dir
$updates = [ordered]@{ 'windows-x86_64' = $Asset }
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
def test_the_latest_json_the_signing_writes_passes_the_release_check(
    tmp_path: Path, culture: str, variant: str, written: str
) -> None:
    assert POWERSHELL
    release = tmp_path / "release"
    release.mkdir()
    asset = "Yimu_1.2.3_x64-setup.exe"
    signer = Signer(b"\x02" * 32)
    signed = sign(signer, b"installer", "timestamp:1\tfile:x\tversion:1.2.3").text()
    (release / asset).write_bytes(b"installer")
    (release / f"{asset}.sig").write_text(signed, encoding="utf-8")
    script = tmp_path / "harness.ps1"
    script.write_text(LATEST_HARNESS, encoding="utf-8")
    args = [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]
    args += [str(script), "-SignPs1", str(SIGN), "-Dir", str(release), "-Asset", asset]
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
    assert before <= stamped <= datetime.now(UTC), "the signing time, in the Gregorian calendar"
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


ASSET = "Yimu_1.2.3_x64-setup.exe"
# Stands in for the Tauri CLI: it records its arguments and leaves the signature it was handed.
FAKE_CLI = r"""
const fs = require("fs");
const args = process.argv.slice(2);
const file = args[args.length - 1];
fs.writeFileSync(process.env.FAKE_ARGS, JSON.stringify(args));
if (process.env.FAKE_ENV) {
  const held = ["", "_PASSWORD"].map((end) => process.env["TAURI_SIGNING_PRIVATE_KEY" + end]);
  fs.writeFileSync(process.env.FAKE_ENV, JSON.stringify(held));
}
const each = process.env.FAKE_SIGNATURES;
const name = require("path").basename(file);
const signature = each ? JSON.parse(each)[name] : process.env.FAKE_SIGNATURE;
fs.writeFileSync(file + ".sig", signature);
"""


def _checkout(tmp_path: Path, *scripts: str) -> Path:
    """A copy of installer scripts in a folder of their own, so that nothing they do reaches this
    repository's build folders."""
    (tmp_path / "installer").mkdir()
    for name in scripts:
        shutil.copyfile(ROOT / "installer" / name, tmp_path / "installer" / name)
    return tmp_path


def run_script(
    script: Path, args: list[str], env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    assert POWERSHELL
    clean = {k: v for k, v in os.environ.items() if not k.upper().startswith("TAURI_SIGNING")}
    command = [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]
    return subprocess.run(
        [*command, str(script), *args],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=120,
        env={**clean, **env},
    )


@pytest.mark.skipif(POWERSHELL is None, reason="build.ps1 needs PowerShell")
@pytest.mark.parametrize(
    "variable",
    ["TAURI_SIGNING_PRIVATE_KEY", "TAURI_SIGNING_PRIVATE_KEY_PATH"]
    + ["TAURI_SIGNING_PRIVATE_KEY_PASSWORD"],
)
def test_build_refuses_to_run_with_the_updater_key_in_its_environment(
    tmp_path: Path, variable: str
) -> None:
    root = _checkout(tmp_path, "build.ps1", "release-sums.ps1", "python.json", "ffmpeg.json")
    result = run_script(root / "installer" / "build.ps1", [], {variable: "not-a-real-key"})
    assert result.returncode != 0
    assert "build.ps1 runs without the updater key" in result.stdout + result.stderr
    assert not (root / "installer" / "build").exists(), "it stopped before it did anything"
    assert "not-a-real-key" not in result.stdout + result.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="the stand-in uv is a .cmd file")
def test_build_names_an_uv_too_old_for_the_pinned_python(tmp_path: Path) -> None:
    root = _checkout(tmp_path, "build.ps1", "release-sums.ps1", "python.json", "ffmpeg.json")
    (tmp_path / "uv.cmd").write_text("@echo uv 0.8.3 (stand-in)\n", encoding="ascii")
    path = f"{tmp_path}{os.pathsep}{os.environ['PATH']}"
    # A home of its own: build.ps1 puts ~/.cargo/bin first on PATH.
    env = {"PATH": path, "USERPROFILE": str(tmp_path), "HOME": str(tmp_path)}
    result = run_script(root / "installer" / "build.ps1", [], env)
    assert result.returncode != 0
    assert "uv self update" in result.stdout + result.stderr
    assert not (root / "installer" / "build").exists(), "it stopped before it did anything"


@pytest.mark.skipif(POWERSHELL is None, reason="build.ps1 needs PowerShell")
@pytest.mark.parametrize("switch", ["-Unsigned", "-Key"])
def test_build_refuses_a_switch_it_does_not_have(tmp_path: Path, switch: str) -> None:
    root = _checkout(tmp_path, "build.ps1", "release-sums.ps1", "python.json", "ffmpeg.json")
    result = run_script(root / "installer" / "build.ps1", [switch], {})
    assert result.returncode != 0
    assert switch[1:] in result.stdout + result.stderr
    assert not (root / "installer" / "build").exists(), "it stopped before it did anything"


def signing_checkout(tmp_path: Path) -> tuple[Path, Path, dict[str, str], Signer]:
    root = _checkout(tmp_path, "sign.ps1", "release-sums.ps1")
    conf = root / "app" / "src-tauri" / "tauri.conf.json"
    conf.parent.mkdir(parents=True)
    conf.write_text('{"version": "1.2.3"}', encoding="utf-8")
    cli = root / "app" / "node_modules" / "@tauri-apps" / "cli" / "tauri.js"
    cli.parent.mkdir(parents=True)
    cli.write_text(FAKE_CLI, encoding="utf-8")
    release = root / "release"
    release.mkdir()
    (release / ASSET).write_bytes(b"installer")
    (release / "SHA256SUMS.txt").write_text("stale\n", encoding="utf-8")
    signer = Signer(b"\x03" * 32)
    env = {
        "FAKE_ARGS": str(root / "args.json"),
        "FAKE_SIGNATURE": sign(signer, b"installer", "timestamp:1\tfile:x\tversion:1.2.3").text(),
        "TAURI_SIGNING_PRIVATE_KEY": "not-a-real-key",
    }
    return root, release, env, signer


needs_signing_tools = pytest.mark.skipif(
    POWERSHELL is None or shutil.which("node") is None, reason="sign.ps1 needs PowerShell and node"
)


@needs_signing_tools
def test_signing_turns_the_build_folder_into_a_release_the_check_accepts(tmp_path: Path) -> None:
    root, release, env, signer = signing_checkout(tmp_path)
    args = ["-Release", str(release), "-UpdateBaseUrl", "https://x/v1.2.3/", "-Notes", "new"]
    said = ""
    for _ in range(2):  # signing again converges on the same four files
        result = run_script(root / "installer" / "sign.ps1", args, env)
        said += result.stdout + result.stderr
        assert result.returncode == 0, said
        assert sorted(p.name for p in release.iterdir()) == sorted(
            [ASSET, f"{ASSET}.sig", "SHA256SUMS.txt", "latest.json"]
        )
        assert problems(release, "1.2.3", trusted_key=pubkey(signer.public)) == []
    passed = json.loads((root / "args.json").read_text(encoding="utf-8"))
    assert passed[:-1] == ["signer", "sign", "--app-version", "1.2.3"], "the key is not an argument"
    assert Path(passed[-1]).name == ASSET
    assert "not-a-real-key" not in said


@needs_signing_tools
def test_signing_refuses_a_folder_that_holds_anything_else(tmp_path: Path) -> None:
    root, release, env, _ = signing_checkout(tmp_path)
    (release / "extra.exe").write_bytes(b"x")
    result = run_script(root / "installer" / "sign.ps1", ["-Release", str(release)], env)
    assert result.returncode != 0
    assert "extra.exe" in result.stdout + result.stderr
    assert not (root / "args.json").exists(), "nothing was signed"


def test_no_link_in_the_release_notes_template_swallows_full_width_punctuation() -> None:
    """GitHub takes full-width punctuation that touches a bare URL as part of the address."""
    text = (ROOT / "installer/release-notes.md").read_text(encoding="utf-8")

    assert not re.findall(r"https?://[!-~]*(?<![)>\]])[（）。，、：；「」]", text)


def test_the_tag_message_of_this_version_is_written_and_git_keeps_every_line() -> None:
    """The release job reads what changed from the annotated tag, made with `git tag -a -F` from
    this file, and git's default cleanup drops a line that starts with `#`."""
    version = found(ROOT)[0][1]
    text = (ROOT / "docs" / "release-notes" / f"v{version}.md").read_text(encoding="utf-8")
    assert [line for line in text.splitlines() if line.lstrip().startswith("#")] == []
    assert text.strip(), "the notes are empty"
