$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$BuildDir = Join-Path $RepoRoot ".build\lambda_pkg"
$Requirements = Join-Path $RepoRoot "backend\requirements.txt"
$SrcPackage = Join-Path $RepoRoot "backend\aadesh"
$Pip = Join-Path $RepoRoot ".venv\Scripts\pip.exe"

if (-not (Test-Path $Pip)) {
    throw "Virtual environment pip not found at $Pip. Run Phase 0 setup first."
}

if (Test-Path $BuildDir) {
    Remove-Item -Recurse -Force $BuildDir
}
New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null

Write-Host "Installing Linux x86_64 cp312 binary wheels into $BuildDir..."
& $Pip install `
    --platform manylinux2014_x86_64 `
    --platform manylinux_2_28_x86_64 `
    --implementation cp `
    --python-version 3.12 `
    --only-binary=:all: `
    --upgrade `
    --target $BuildDir `
    -r $Requirements

if ($LASTEXITCODE -ne 0) {
    throw "pip cross-platform install failed with exit code $LASTEXITCODE"
}

$DstPackage = Join-Path $BuildDir "aadesh"
Copy-Item -Recurse -Force $SrcPackage $DstPackage

# Ensure no requirements.txt or __pycache__ or win_amd64 .pyd binaries are staged
$ReqInPkg = Join-Path $BuildDir "requirements.txt"
if (Test-Path $ReqInPkg) {
    Remove-Item -Force $ReqInPkg
}
Get-ChildItem -Path $BuildDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

$PydFiles = @(Get-ChildItem -Path $BuildDir -Recurse -Filter "*.pyd")
if ($PydFiles.Count -gt 0) {
    throw "Unexpected Windows .pyd binaries found in Lambda package: $($PydFiles.FullName -join ', ')"
}

$SoFiles = @(Get-ChildItem -Path $BuildDir -Recurse -Filter "*.so")
Write-Host "Staged Lambda package at $BuildDir ($($SoFiles.Count) .so files, 0 .pyd files)."
