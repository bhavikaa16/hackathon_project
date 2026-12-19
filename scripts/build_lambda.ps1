param(
    [string]$RequirementsFile = "backend\requirements-api.txt",
    [string]$OutputDir = ".build\lambda_pkg"
)

$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$BuildDir = Join-Path $RepoRoot $OutputDir
$Requirements = Join-Path $RepoRoot $RequirementsFile
$SrcPackage = Join-Path $RepoRoot "backend\aadesh"
$Pip = Join-Path $RepoRoot ".venv\Scripts\pip.exe"

if (-not (Test-Path $Pip)) {
    throw "Virtual environment pip not found at $Pip. Run Phase 0 setup first."
}

if (Test-Path $BuildDir) {
    Remove-Item -Recurse -Force $BuildDir
}
New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null

Write-Host "Installing Linux x86_64 cp312 binary wheels from $RequirementsFile into $BuildDir..."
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

# Remove requirements.txt and __pycache__ from the staged folder
$ReqInPkg = Join-Path $BuildDir "requirements.txt"
if (Test-Path $ReqInPkg) {
    Remove-Item -Force $ReqInPkg
}
Get-ChildItem -Path $BuildDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

# Strip dist-info/tests bloat? Leave metadata intact so importlib.metadata works if needed.
$PydFiles = @(Get-ChildItem -Path $BuildDir -Recurse -Filter "*.pyd")
if ($PydFiles.Count -gt 0) {
    throw "Unexpected Windows .pyd binaries found in Lambda package: $($PydFiles.FullName -join ', ')"
}

$SoFiles = @(Get-ChildItem -Path $BuildDir -Recurse -Filter "*.so")
$TotalBytes = (Get-ChildItem -Path $BuildDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
$TotalMB = [math]::Round($TotalBytes / 1MB, 2)

Write-Host "Staged Lambda package at $BuildDir"
Write-Host "  .so files: $($SoFiles.Count)"
Write-Host "  .pyd files: 0"
Write-Host "  Unzipped size: $TotalMB MB (limit 220 MB)"

if ($TotalMB -ge 220) {
    throw "Unzipped Lambda package size ($TotalMB MB) exceeds 220 MB threshold! Split API/Stream deps from ExtractFunction deps."
}
