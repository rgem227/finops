$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $root ".venv\Scripts\python.exe"
$distRoot = Join-Path $root "build\release"
$appDist = Join-Path $distRoot "_app"
$updaterDist = Join-Path $distRoot "_updater"
$singleAppDist = Join-Path $distRoot "_single"
$singleUpdaterDist = Join-Path $distRoot "_updater_single"
$releaseRoot = Join-Path $distRoot "FinOps"
$appDir = Join-Path $releaseRoot "app"
$updaterDir = Join-Path $releaseRoot "updater"

Set-Location $root
$env:QT_QPA_PLATFORM = "offscreen"
& $python -m finops.tools.generate_app_icon
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed" }

if (Test-Path $distRoot) {
    $resolved = [System.IO.Path]::GetFullPath($distRoot)
    $buildRoot = [System.IO.Path]::GetFullPath((Join-Path $root "build"))
    if (-not $resolved.StartsWith($buildRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Release directory is outside build root: $resolved"
    }
    Remove-Item -LiteralPath $distRoot -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $appDist, $updaterDist, $singleAppDist, $singleUpdaterDist, $releaseRoot | Out-Null

& $python -m PyInstaller --noconfirm --clean --distpath $appDist --workpath (Join-Path $root "build\pyinstaller\app") (Join-Path $root "packaging\finops.spec")
if ($LASTEXITCODE -ne 0) { throw "Main application build failed" }
& $python -m PyInstaller --noconfirm --clean --distpath $updaterDist --workpath (Join-Path $root "build\pyinstaller\updater") (Join-Path $root "packaging\updater.spec")
if ($LASTEXITCODE -ne 0) { throw "Updater build failed" }
& $python -m PyInstaller --noconfirm --clean --distpath $singleUpdaterDist --workpath (Join-Path $root "build\pyinstaller\updater_single") (Join-Path $root "packaging\updater_single.spec")
if ($LASTEXITCODE -ne 0) { throw "Single-file updater build failed" }
$env:FINOPS_SINGLE_UPDATER = Join-Path $singleUpdaterDist "FinOpsUpdater.exe"
& $python -m PyInstaller --noconfirm --clean --distpath $singleAppDist --workpath (Join-Path $root "build\pyinstaller\app_single") (Join-Path $root "packaging\finops_single.spec")
if ($LASTEXITCODE -ne 0) { throw "Single-file application build failed" }

Copy-Item -LiteralPath (Join-Path $appDist "FinOps") -Destination $appDir -Recurse
Copy-Item -LiteralPath (Join-Path $updaterDist "FinOpsUpdater") -Destination $updaterDir -Recurse
Copy-Item -LiteralPath (Join-Path $root "RELEASE_NOTES.md") -Destination (Join-Path $releaseRoot "RELEASE_NOTES.md")

$version = (& $python -c "from finops.config import APP_VERSION; print(APP_VERSION)").Trim()
$schema = [int](& $python -c "from finops.schema import MIGRATIONS; print(max(v for v, _ in MIGRATIONS))").Trim()
$githubRepo = if ($env:FINOPS_GITHUB_REPO) { $env:FINOPS_GITHUB_REPO } else { "rgem227/finops" }
$giteeRepo = if ($env:FINOPS_GITEE_REPO) { $env:FINOPS_GITEE_REPO } else { "rgem/finops" }
$updateZip = Join-Path $distRoot ("FinOps_{0}_Update.zip" -f $version)
$portableZip = Join-Path $distRoot ("FinOps_{0}_Portable.zip" -f $version)
$singleExe = Join-Path $distRoot ("FinOps_{0}_Single.exe" -f $version)
if (Test-Path $updateZip) { Remove-Item -LiteralPath $updateZip -Force }
if (Test-Path $portableZip) { Remove-Item -LiteralPath $portableZip -Force }
if (Test-Path $singleExe) { Remove-Item -LiteralPath $singleExe -Force }
Compress-Archive -Path (Join-Path $appDir "*") -DestinationPath $updateZip -CompressionLevel Optimal
Compress-Archive -Path (Join-Path $releaseRoot "*") -DestinationPath $portableZip -CompressionLevel Optimal
Copy-Item -LiteralPath (Join-Path $singleAppDist "FinOps.exe") -Destination $singleExe

$hash = (Get-FileHash -LiteralPath $updateZip -Algorithm SHA256).Hash.ToLowerInvariant()
$singleHash = (Get-FileHash -LiteralPath $singleExe -Algorithm SHA256).Hash.ToLowerInvariant()
$notes = [System.IO.File]::ReadAllText(
    (Join-Path $root "RELEASE_NOTES.md"),
    [System.Text.Encoding]::UTF8
)
$manifest = [ordered]@{
    version = $version
    gitee_download_url = "https://gitee.com/$giteeRepo/releases/download/v$version/FinOps_${version}_Update.zip"
    download_url = "https://gitee.com/$giteeRepo/releases/download/v$version/FinOps_${version}_Update.zip"
    github_download_url = "https://github.com/$githubRepo/releases/download/v$version/FinOps_${version}_Update.zip"
    sha256 = $hash
    gitee_single_download_url = "https://gitee.com/$giteeRepo/releases/download/v$version/FinOps_${version}_Single.exe"
    single_download_url = "https://gitee.com/$giteeRepo/releases/download/v$version/FinOps_${version}_Single.exe"
    github_single_download_url = "https://github.com/$githubRepo/releases/download/v$version/FinOps_${version}_Single.exe"
    single_sha256 = $singleHash
    schema_version = $schema
    mandatory = $false
    release_notes = $notes
}
$manifestJson = ($manifest | ConvertTo-Json -Depth 4).Replace("`r`n", "`n")
[System.IO.File]::WriteAllText(
    (Join-Path $distRoot "latest.json"),
    $manifestJson,
    (New-Object System.Text.UTF8Encoding($false))
)
$updateChannelDir = Join-Path $root "update"
New-Item -ItemType Directory -Force -Path $updateChannelDir | Out-Null
[System.IO.File]::WriteAllText(
    (Join-Path $updateChannelDir "latest.json"),
    $manifestJson,
    (New-Object System.Text.UTF8Encoding($false))
)

$iscc = @(
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    & $iscc (Join-Path $root "packaging\FinOps.iss")
    if ($LASTEXITCODE -ne 0) { throw "Installer build failed" }
    $installerName = "FinOps_Windows_x64_${version}_Setup.exe"
    $installerPath = Join-Path $distRoot $installerName
    if (-not (Test-Path -LiteralPath $installerPath)) {
        throw "Installer output not found: $installerPath"
    }
} else {
    Write-Warning "Inno Setup 6 is not installed. Portable, single-file and update packages were built without Setup.exe."
}

Write-Host "Build completed: $distRoot"
Get-ChildItem -LiteralPath $distRoot | Select-Object Name, Length
