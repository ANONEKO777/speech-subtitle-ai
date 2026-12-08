<#
Builds the Windows installer: the PyInstaller backend, the LGPL FFmpeg, the frontend, then the
per-user NSIS installer. Everything lands under installer/build and app/src-tauri/target. Nothing
is installed on this machine.

  powershell -File installer/build.ps1 [-AnyPython]

It signs nothing and refuses to run with the updater key in its environment: installer/sign.ps1
signs the finished installer and is the one script that gets the key. The installer and
SHA256SUMS.txt land in installer/build/release.

The backend is packed from the Python installer/python.json pins, which uv downloads (uv must be at
least the version named there). -AnyPython packs whatever Python uv picks, for a local trial build.
#>
# A switch this script does not have (-Unsigned, -Key) is an error, not silently ignored.
[CmdletBinding()]
param(
    [switch]$AnyPython
)
$ErrorActionPreference = 'Stop'
$held = @(Get-ChildItem env: | Where-Object Name -like 'TAURI_SIGNING_PRIVATE_KEY*')
if ($held) { throw "build.ps1 runs without the updater key: remove $($held.Name -join ', ') from the environment. installer/sign.ps1 signs the finished installer." }
$root = Split-Path $PSScriptRoot -Parent
$build = Join-Path $PSScriptRoot 'build'
$cache = Join-Path $build 'cache'
$env:PATH = "$HOME/.cargo/bin;$env:PATH"
# Windows PowerShell 5.1 downloads many times slower while it draws a progress bar.
$ProgressPreference = 'SilentlyContinue'
. "$PSScriptRoot/release-sums.ps1"
$pin = Get-Content "$PSScriptRoot/python.json" -Raw | ConvertFrom-Json
$python = @()
if (-not $AnyPython) {
    $uv = (uv --version) -replace '^uv (\S+).*', '$1'
    if ([version]$uv -lt [version]$pin.uv) { throw "uv $uv does not know the Python installer/python.json pins: run 'uv self update $($pin.uv)', or pass -AnyPython for a local trial build" }
    $python = @('--python', $pin.python, '--python-preference', 'only-managed')
}

# FFmpeg from BtbN's builds, the LGPL variant (no x264, no x265, no nonfree), pinned by hash in
# installer/ffmpeg.json. BtbN deletes daily autobuild tags after a few weeks and keeps the month-end
# ones, so the pin is a month-end tag, with a copy in this repository's releases as the second source
# (installer/mirror_ffmpeg.ps1 puts it there).
$ffmpeg = Get-Content "$PSScriptRoot/ffmpeg.json" -Raw | ConvertFrom-Json

function Invoke-Checked([string]$what, [scriptblock]$run) {
    & $run
    if ($LASTEXITCODE -ne 0) { throw "$what failed with exit code $LASTEXITCODE" }
}

function Test-PinnedFFmpeg([string]$path) {
    (Test-Path $path) -and (Get-FileHash $path -Algorithm SHA256).Hash -eq $ffmpeg.sha256.ToUpper()
}

function Get-PinnedFFmpeg([string]$zip) {
    if (Test-PinnedFFmpeg $zip) { return }
    $sources = @(
        "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/$($ffmpeg.tag)/$($ffmpeg.file)",
        "https://github.com/$($ffmpeg.mirror_repo)/releases/download/$($ffmpeg.mirror_release)/$($ffmpeg.file)"
    )
    $part = "$zip.part"
    $failures = foreach ($url in $sources) {
        try { Invoke-WebRequest $url -OutFile $part -UseBasicParsing } catch { "$url : $($_.Exception.Message)"; continue }
        if (Test-PinnedFFmpeg $part) { Move-Item $part $zip -Force; return }
        "$url : its SHA-256 differs from installer/ffmpeg.json"
    }
    Remove-Item $part -Force -ErrorAction SilentlyContinue
    throw (@("The pinned FFmpeg $($ffmpeg.file) could not be fetched from any source:") + $failures +
        'Pin a newer month-end build in installer/ffmpeg.json as installer/README.md describes.') -join "`n"
}

Remove-Item $build/backend, $build/ffmpeg -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $cache, $build/backend, $build/ffmpeg | Out-Null

# 1. The backend, one folder with vst-backend.exe in it. Onedir starts faster than onefile
#    because nothing is unpacked to %TEMP% on each start (measured: see prs/P14.md).
Push-Location $root
try {
    Invoke-Checked 'uv sync' { uv sync @python --group build --locked }
    if ($AnyPython) {
        Write-Warning "-AnyPython: the packed Python is not checked against installer/python.json"
    } else {
        Invoke-Checked 'Python pin' { uv run --no-sync @python python installer/check_python.py }
    }
    Invoke-Checked 'pyinstaller' {
        uv run @python --group build pyinstaller installer/sidecar.spec --noconfirm `
            --distpath "$build/pyi" --workpath "$build/pyi-work"
    }
    Copy-Item "$build/pyi/vst-backend/*" "$build/backend" -Recurse
    if (-not $AnyPython) {
        Invoke-Checked 'packed Python' { uv run --no-sync @python python installer/check_python.py "$build/backend" }
    }
} finally { Pop-Location }
$app = Get-Content "$root/app/src-tauri/tauri.conf.json" -Raw | ConvertFrom-Json
$version = $app.version
$stamp = (Get-Item "$build/backend/vst-backend.exe").VersionInfo
if ($stamp.ProductName -cne $app.productName -or $stamp.ProductVersion -cne $version) {
    throw "vst-backend.exe says '$($stamp.ProductName)' '$($stamp.ProductVersion)', not '$($app.productName)' '$version' as tauri.conf.json does"
}

# 2. FFmpeg: download, check the hash, check it is really the LGPL build, keep what the app runs.
$zip = Join-Path $cache $ffmpeg.file
Get-PinnedFFmpeg $zip
$unpacked = Join-Path $cache 'ffmpeg'
Remove-Item $unpacked -Recurse -Force -ErrorAction SilentlyContinue
Expand-Archive $zip $unpacked
$ffRoot = Get-ChildItem $unpacked -Directory | Select-Object -First 1
$config = [regex]::Match([Text.Encoding]::GetEncoding(28591).GetString([IO.File]::ReadAllBytes("$($ffRoot.FullName)/bin/avutil-60.dll")), '--prefix=[ -~]*').Value
if (-not $config -or $config -match '--enable-(gpl|nonfree)\b') { throw "This FFmpeg is not an LGPL build: $config" }
Set-Content "$build/ffmpeg-configuration.txt" $config
Push-Location $root
try {
    Invoke-Checked 'FFmpeg license check' {
        uv run --no-sync @python python installer/fetch_ffmpeg_licenses.py --check "$build/ffmpeg-configuration.txt"
    }
} finally { Pop-Location }
foreach ($file in 'ffmpeg.exe', 'ffprobe.exe', 'avcodec-62.dll', 'avdevice-62.dll', 'avfilter-11.dll', 'avformat-62.dll', 'avutil-60.dll', 'swresample-6.dll', 'swscale-9.dll') {
    Copy-Item "$($ffRoot.FullName)/bin/$file" "$build/ffmpeg/"
}
Copy-Item "$($ffRoot.FullName)/LICENSE.txt" "$build/ffmpeg/LICENSE-FFmpeg-LGPL-3.0.txt"
Copy-Item "$PSScriptRoot/licenses/FFmpeg-external-libraries.txt" "$build/ffmpeg/"

# 3. The installer, without the updater files: sign.ps1 makes those from the finished installer.
$version = (Get-Content "$root/app/src-tauri/tauri.conf.json" -Raw | ConvertFrom-Json).version
Set-Content "$build/unsigned.conf.json" '{ "bundle": { "createUpdaterArtifacts": false } }'
$configs = @('--config', '../installer/tauri.bundle.conf.json', '--config', "$build/unsigned.conf.json")
Invoke-Checked 'npm ci' { npm --prefix "$root/app" ci }
Push-Location "$root/app"
try { Invoke-Checked 'tauri build' { npx tauri build --bundles nsis @configs } } finally { Pop-Location }

$nsis = Join-Path $root 'app/src-tauri/target/release/bundle/nsis'
$installer = Get-ChildItem $nsis -Filter "*_$($version)_x64-setup.exe" | Select-Object -First 1
if (-not $installer) { throw "No installer for version $version in $nsis" }
$mb = [math]::Round($installer.Length / 1MB, 1)
Set-Content "$build/size.txt" "$($installer.Name) $($installer.Length) bytes ($mb MB), limit 150 MB"
if ($installer.Length -ge 150MB) { throw "Installer is $mb MB; the limit is 150 MB" }

$env:VST_INSTALLER = $installer.FullName
Push-Location $root
try { Invoke-Checked 'package contents test' { uv run @python pytest tests/test_package_contents.py -q } } finally { Pop-Location }

# 4. The files to upload, in installer/build/release. GitHub turns spaces in a release file's name
#    into dots, so the installer is renamed first and latest.json names it as GitHub will serve it.
$release = Join-Path $build 'release'
Remove-Item $release -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $release | Out-Null
$asset = $installer.Name -replace ' ', '-'
Copy-Item $installer.FullName (Join-Path $release $asset)
Write-ReleaseSums $release
Write-Host "OK $release ($mb MB installer, unsigned)"
