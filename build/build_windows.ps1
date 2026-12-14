# Build the Windows installer (and a portable zip fallback for local runs).
param([string]$Version = "")
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (-not $Version) { $Version = (Get-Content VERSION -Raw).Trim() }

python -m PyInstaller windcros.spec --noconfirm --clean --workpath build/pyinstaller-work --distpath dist
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

New-Item -ItemType Directory -Force -Path dist-artifacts | Out-Null
$iscc = @(
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if ($iscc) {
    & $iscc "/DMyAppVersion=$Version" "build\Windcros.iss"
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
} elseif ($env:REQUIRE_INSTALLER -eq "1") {
    throw "Inno Setup (ISCC.exe) is required but was not found. Run: choco install innosetup"
} else {
    Write-Warning "Inno Setup not found; creating portable zip instead of installer."
    Compress-Archive -Path dist\Windcros\* -DestinationPath "dist-artifacts\Windcros-$Version-windows-portable.zip" -Force
}
Write-Host "Windows artifacts:"; Get-ChildItem dist-artifacts | Select-Object Name, Length
