$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$SrcPackage = Join-Path $RepoRoot "backend\aadesh"
$Pip = Join-Path $RepoRoot ".venv\Scripts\pip.exe"
$Uv = Join-Path $RepoRoot ".venv\Scripts\uv.exe"

if (-not (Test-Path $Pip)) {
    throw "Virtual environment pip not found at $Pip."
}
if (-not (Test-Path $Uv)) {
    throw "uv not found at $Uv. Install it via: .\.venv\Scripts\pip.exe install uv"
}

function Finalize-Stage {
    param(
        [string]$StageDir,
        [string]$Label
    )
    $DstPackage = Join-Path $StageDir "aadesh"
    Copy-Item -Recurse -Force $SrcPackage $DstPackage

    $ReqInPkg = Join-Path $StageDir "requirements.txt"
    if (Test-Path $ReqInPkg) { Remove-Item -Force $ReqInPkg }
    Get-ChildItem -Path $StageDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

    $PydFiles = @(Get-ChildItem -Path $StageDir -Recurse -Filter "*.pyd")
    if ($PydFiles.Count -gt 0) {
        throw "Unexpected Windows .pyd binaries found in $Label : $($PydFiles.FullName -join ', ')"
    }

    $SoFiles = @(Get-ChildItem -Path $StageDir -Recurse -Filter "*.so")
    $TotalBytes = (Get-ChildItem -Path $StageDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
    $TotalMB = [math]::Round($TotalBytes / 1MB, 2)

    Write-Host "[$Label] Staged at $StageDir | .so=$($SoFiles.Count) | .pyd=0 | size=$TotalMB MB (limit 220 MB)"
    if ($TotalMB -ge 220) {
        throw "[$Label] Unzipped package size ($TotalMB MB) exceeds 220 MB limit!"
    }
}

# 1. Lightweight API + StreamFlip package (NO strands-agents)
$ApiDir = Join-Path $RepoRoot ".build\lambda_pkg"
$ApiReqs = Join-Path $RepoRoot "backend\requirements-api.txt"
if (Test-Path $ApiDir) { Remove-Item -Recurse -Force $ApiDir }
New-Item -ItemType Directory -Force -Path $ApiDir | Out-Null

Write-Host "Building API/Stream package from $ApiReqs..."
& $Pip install `
    --quiet `
    --platform manylinux2014_x86_64 `
    --platform manylinux_2_28_x86_64 `
    --implementation cp `
    --python-version 3.12 `
    --only-binary=:all: `
    --target $ApiDir `
    -r $ApiReqs
if ($LASTEXITCODE -ne 0) {
    throw "pip install failed for API package (exit $LASTEXITCODE)"
}
Finalize-Stage -StageDir $ApiDir -Label "lambda_pkg"

# Confirm strands is NOT bundled in lambda_pkg
if (Test-Path (Join-Path $ApiDir "strands")) {
    throw "strands must NOT be bundled inside .build/lambda_pkg!"
}

# 2. ExtractFunction package (WITH strands-agents via uv Linux marker evaluation)
$ExtractDir = Join-Path $RepoRoot ".build\extract_pkg"
$ExtractReqs = Join-Path $RepoRoot "backend\requirements.txt"
if (Test-Path $ExtractDir) { Remove-Item -Recurse -Force $ExtractDir }
New-Item -ItemType Directory -Force -Path $ExtractDir | Out-Null

Write-Host "Building ExtractFunction package from $ExtractReqs using uv (Linux markers)..."
& $Uv pip install `
    --python-platform x86_64-unknown-linux-gnu `
    --python-version 3.12 `
    --only-binary=:all: `
    --target $ExtractDir `
    -r $ExtractReqs
if ($LASTEXITCODE -ne 0) {
    throw "uv pip install failed for ExtractFunction package (exit $LASTEXITCODE)"
}
Finalize-Stage -StageDir $ExtractDir -Label "extract_pkg"
