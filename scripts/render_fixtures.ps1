$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$HtmlDir = Join-Path $RepoRoot "backend\fixtures\html"
$TextDir = Join-Path $RepoRoot "backend\fixtures\text"
$OutDir = Join-Path $RepoRoot "backend\aadesh\fixtures_data"

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$edge = (Get-Command msedge -ErrorAction SilentlyContinue).Source
if (-not $edge) {
    $candidates = @(
        "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { $edge = $c; break }
    }
}
if (-not $edge) {
    throw "Microsoft Edge (msedge.exe) not found."
}

$tmpProfile = Join-Path $RepoRoot ".build\edge_profile"
New-Item -ItemType Directory -Force -Path $tmpProfile | Out-Null

try {
    Get-ChildItem -Path $HtmlDir -Filter "*.html" | ForEach-Object {
        $png = Join-Path $OutDir "$($_.BaseName).png"
        $url = "file:///" + ($_.FullName -replace '\\', '/')
        Write-Host "Rendering $($_.Name) -> $png"
        & $edge --headless=new --disable-gpu --no-first-run --disable-extensions `
            --user-data-dir="$tmpProfile" --hide-scrollbars `
            --force-device-scale-factor=1 --window-size=900,1200 `
            --screenshot="$png" $url
        Start-Sleep -Seconds 2
        if (-not (Test-Path $png)) {
            throw "Failed to render $png"
        }
        $sizeKB = [math]::Round((Get-Item $png).Length / 1024, 1)
        Write-Host "  Rendered $($_.BaseName).png ($sizeKB KB)"
        if ((Get-Item $png).Length -ge 800 * 1024) {
            throw "PNG exceeds 800 KB limit: $png ($sizeKB KB)"
        }
    }
}
finally {
    if (Test-Path $tmpProfile) {
        Remove-Item -Recurse -Force $tmpProfile -ErrorAction SilentlyContinue
    }
}

Get-ChildItem -Path $TextDir -Filter "*.txt" | ForEach-Object {
    $dst = Join-Path $OutDir $_.Name
    Copy-Item -Force $_.FullName $dst
    Write-Host "Copied $($_.Name) -> $dst"
}
