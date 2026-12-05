<#
Signs the installer build.ps1 made, for the Tauri updater. This is the one script that gets the
updater key, so that nothing the build runs (package scripts, build.rs, tests) sees it.

  powershell -File installer/sign.ps1 [-Release <folder build.ps1 filled>] [-Key <path to the updater private key>] [-UpdateBaseUrl <https folder that will hold the installer>] [-Notes <text>]

The key is TAURI_SIGNING_PRIVATE_KEY (its text) when that is set, else the file -Key names. The
password is TAURI_SIGNING_PRIVATE_KEY_PASSWORD; without it the Tauri CLI asks. The script never
prints either. The folder gets the installer's .sig, with -UpdateBaseUrl (or VST_UPDATE_BASE_URL)
latest.json, which the app's update check reads, and a new SHA256SUMS.txt. It needs the Tauri CLI
in app/node_modules (build.ps1 leaves it there; `npm --prefix app ci --ignore-scripts` installs it).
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
$signature = Join-Path $release "$asset.sig"
Remove-Item $signature, (Join-Path $release 'latest.json') -Force -ErrorAction SilentlyContinue
# Everything in the folder gets uploaded, so it holds nothing this script and build.ps1 do not write.
$extra = @(Get-ChildItem $release -Force | Where-Object Name -notin $asset, 'SHA256SUMS.txt')
if ($extra) { throw "$release holds files a release does not: $($extra.Name -join ', ')" }

$signing = @('signer', 'sign', '--app-version', $version)
if (-not ($env:TAURI_SIGNING_PRIVATE_KEY -or $env:TAURI_SIGNING_PRIVATE_KEY_PATH)) {
    if (-not (Test-Path $Key)) { throw "Updater private key not found at $Key and TAURI_SIGNING_PRIVATE_KEY is not set (see installer/README.md)" }
    $signing += @('--private-key-path', (Resolve-Path $Key).Path)
}
# --app-version: the app refuses an update whose signature does not name the version.
& node $cli @signing $installers[0].FullName
if ($LASTEXITCODE -ne 0) { throw "tauri signer sign failed with exit code $LASTEXITCODE" }
if (-not (Test-Path $signature)) { throw "No $asset.sig beside the installer; the updater key was not used" }

if ($UpdateBaseUrl) {
    $latest = [ordered]@{
        version  = $version
        notes    = $Notes
        # The invariant culture: another one writes its own time separator or its own calendar.
        pub_date = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ', [Globalization.CultureInfo]::InvariantCulture)
        platforms = [ordered]@{
            'windows-x86_64' = [ordered]@{
                signature = (Get-Content $signature -Raw).Trim()
                url       = "$($UpdateBaseUrl.TrimEnd('/'))/$asset"
            }
        }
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
