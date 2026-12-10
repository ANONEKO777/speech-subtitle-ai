<#
Signs the installer build.ps1 made, for the Tauri updater. This is the one script that gets the
updater key, so that nothing the build runs (package scripts, build.rs, tests) sees it.

  powershell -File installer/sign.ps1 [-Release <folder build.ps1 filled>] [-Key <path to the updater private key>] [-UpdateBaseUrl <https folder that will hold the installer>] [-Notes <text>]

The key is TAURI_SIGNING_PRIVATE_KEY (its text) when that is set, else the file -Key names. The
password is TAURI_SIGNING_PRIVATE_KEY_PASSWORD; without it the Tauri CLI asks. Trailing white space
is cut from both variables. The script never prints either. The folder gets the installer's .sig,
with -UpdateBaseUrl (or VST_UPDATE_BASE_URL) latest.json, which the app's update check reads, and a
new SHA256SUMS.txt. When the folder also holds the Mac files (scripts/mac_release.py), the Mac
update archive is signed with the same key and latest.json names it as darwin-aarch64; with the
Linux files (scripts/linux_release.py) the AppImage and the .deb are signed too and named
linux-x86_64 and linux-x86_64-deb. It needs the
Tauri CLI in app/node_modules (build.ps1 leaves it there; `npm --prefix app ci --ignore-scripts`
installs it).
#>
param(
    [string]$Release = (Join-Path $PSScriptRoot 'build/release'),
    [string]$Key = (Join-Path $HOME '.tauri/video-subtitle-translator-v2.key'),
    [string]$UpdateBaseUrl = $env:VST_UPDATE_BASE_URL,
    [string]$Notes = ''
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
. "$PSScriptRoot/release-sums.ps1"

if ($UpdateBaseUrl -and $UpdateBaseUrl -notmatch '^https://') { throw "-UpdateBaseUrl must be an https address" }
$cli = Join-Path $root 'app/node_modules/@tauri-apps/cli/tauri.js'
if (-not (Test-Path $cli)) { throw "No Tauri CLI at $cli; run: npm --prefix app ci --ignore-scripts" }
$version = (Get-Content "$root/app/src-tauri/tauri.conf.json" -Raw | ConvertFrom-Json).version
$release = (Resolve-Path $Release).Path
$installers = @(Get-ChildItem $release -File -Filter "*_$($version)_x64-setup.exe")
if ($installers.Count -ne 1) { throw "Expected one installer for version $version in $release; run installer/build.ps1 first" }
$asset = $installers[0].Name
# What the updater of each platform downloads. The Mac files are there in a whole release only.
$updates = [ordered]@{ 'windows-x86_64' = $asset }
$macUpdate = "Yimu_$($version)_aarch64.app.tar.gz"
$macFiles = @($macUpdate, "Yimu_$($version)_aarch64.dmg", "Yimu_$($version)_macos-sources.zip")
if (Test-Path (Join-Path $release $macUpdate)) { $updates['darwin-aarch64'] = $macUpdate } else { $macFiles = @() }
# An installed .deb looks for linux-x86_64-deb first, an AppImage for linux-x86_64.
$linuxFiles = @("Yimu_$($version)_amd64.AppImage", "Yimu_$($version)_amd64.deb")
if (Test-Path (Join-Path $release $linuxFiles[0])) {
    $updates['linux-x86_64'] = $linuxFiles[0]
    $updates['linux-x86_64-deb'] = $linuxFiles[1]
} else { $linuxFiles = @() }
# The corresponding source of the Windows installer's programs, and of the Linux app's, which a release holds with them.
$sourceFiles = @("Yimu_$($version)_windows-sources.zip", "Yimu_$($version)_linux-sources.zip")
$signatures = @($updates.Values | ForEach-Object { Join-Path $release "$_.sig" })
Remove-Item (@($signatures) + (Join-Path $release 'latest.json')) -Force -ErrorAction SilentlyContinue
# Everything in the folder gets uploaded, so it holds nothing this script, build.ps1 and
# scripts/mac_release.py, scripts/linux_release.py and scripts/source_release.py do not write.
$extra = @(Get-ChildItem $release -Force | Where-Object Name -notin (@($asset, 'SHA256SUMS.txt') + $macFiles + $linuxFiles + $sourceFiles))
if ($extra) { throw "$release holds files a release does not: $($extra.Name -join ', ')" }

# A secret pasted into GitHub often ends in a line break, which is part of neither the key nor the password.
foreach ($name in 'TAURI_SIGNING_PRIVATE_KEY', 'TAURI_SIGNING_PRIVATE_KEY_PASSWORD') {
    $value = [Environment]::GetEnvironmentVariable($name)
    if ($value -and $value.TrimEnd()) { [Environment]::SetEnvironmentVariable($name, $value.TrimEnd()) }
}
$signing = @('signer', 'sign', '--app-version', $version)
if (-not ($env:TAURI_SIGNING_PRIVATE_KEY -or $env:TAURI_SIGNING_PRIVATE_KEY_PATH)) {
    if (-not (Test-Path $Key)) { throw "Updater private key not found at $Key and TAURI_SIGNING_PRIVATE_KEY is not set (see installer/README.md)" }
    $signing += @('--private-key-path', (Resolve-Path $Key).Path)
}
foreach ($file in $updates.Values) {
    # --app-version: the app refuses an update whose signature does not name the version.
    & node $cli @signing (Join-Path $release $file)
    if ($LASTEXITCODE -ne 0) { throw "tauri signer sign failed with exit code $LASTEXITCODE" }
    if (-not (Test-Path (Join-Path $release "$file.sig"))) { throw "No $file.sig beside $file; the updater key was not used" }
}

if ($UpdateBaseUrl) {
    $platforms = [ordered]@{}
    foreach ($platform in $updates.Keys) {
        $file = $updates[$platform]
        $platforms[$platform] = [ordered]@{
            signature = (Get-Content (Join-Path $release "$file.sig") -Raw).Trim()
            url       = "$($UpdateBaseUrl.TrimEnd('/'))/$file"
        }
    }
    $latest = [ordered]@{
        version  = $version
        notes    = $Notes
        # The invariant culture: another one writes its own time separator or its own calendar.
        pub_date = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ', [Globalization.CultureInfo]::InvariantCulture)
        platforms = $platforms
    }
    # Windows PowerShell's -Encoding utf8 adds a byte-order mark, which serde_json (the updater's
    # parser) does not accept.
    [IO.File]::WriteAllText((Join-Path $release 'latest.json'), ($latest | ConvertTo-Json -Depth 5), [Text.UTF8Encoding]::new($false))
    Write-Host "latest.json written for $version"
} else {
    Write-Warning "No -UpdateBaseUrl: latest.json was not written, so this build cannot be offered as an update yet."
}
Write-ReleaseSums $release
Write-Host "OK signed $release"
