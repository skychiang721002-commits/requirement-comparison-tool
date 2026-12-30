#requires -Version 5.1
param(
    [string]$BundleDir = "dist_portable\RequirementComparisonTool-Portable-Win64",
    [string]$NodeVersion = "22.14.0",
    [switch]$SkipFrontendBuild
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
$BundleAbs = if ([System.IO.Path]::IsPathRooted($BundleDir)) { $BundleDir } else { Join-Path $RepoRoot $BundleDir }
$PythonExe = Join-Path $BundleAbs "python\python.exe"
$DstBackend = Join-Path $BundleAbs "backend"
$DstFrontend = Join-Path $BundleAbs "frontend_dist"
$CacheDir = Join-Path (Join-Path $RepoRoot "dist_portable") "_cache"

Write-Host "=== Updating Portable Bundle Code (Preserving Python, Models, and DB) ===" -ForegroundColor Cyan
Write-Host "RepoRoot  : $RepoRoot"
Write-Host "BundleDir : $BundleAbs"

if (-not (Test-Path $PythonExe)) {
    throw "Embedded Python not found: $PythonExe. Run build_portable_win64.ps1 first or pass -BundleDir."
}

$FrontendDir = Join-Path $RepoRoot "frontend"
$FrontendDist = Join-Path $FrontendDir "dist"

if (-not $SkipFrontendBuild) {
    Write-Host "`n[1/4] Building frontend (React + Vite)..." -ForegroundColor Yellow

    $NpmCommand = Get-Command npm -ErrorAction SilentlyContinue
    if ($NpmCommand) {
        $NpmCmdInfo = Get-Command npm.cmd -ErrorAction SilentlyContinue | Select-Object -First 1
        $NpmCmd = if ($NpmCmdInfo) { $NpmCmdInfo.Source } else { "npm" }
        Write-Host "Using system npm: $NpmCmd"
    } else {
        $NodeExtractRoot = Join-Path $CacheDir "node"
        $NodeDir = Join-Path $NodeExtractRoot "node-v$NodeVersion-win-x64"
        $NodeZipName = "node-v$NodeVersion-win-x64.zip"
        $NodeZipPath = Join-Path $CacheDir $NodeZipName
        if (-not (Test-Path (Join-Path $NodeDir "npm.cmd"))) {
            Write-Host "npm not found. Downloading portable Node.js v$NodeVersion (win-x64)..." -ForegroundColor Cyan
            New-Item -ItemType Directory -Force -Path $CacheDir | Out-Null
            if (-not (Test-Path $NodeZipPath)) {
                $NodeUrl = "https://nodejs.org/dist/v$NodeVersion/$NodeZipName"
                Invoke-WebRequest -Uri $NodeUrl -OutFile $NodeZipPath -UseBasicParsing
            }
            if (Test-Path $NodeExtractRoot) {
                Remove-Item -Recurse -Force $NodeExtractRoot
            }
            New-Item -ItemType Directory -Force -Path $NodeExtractRoot | Out-Null
            Expand-Archive -Path $NodeZipPath -DestinationPath $NodeExtractRoot -Force
        }
        $env:PATH = "$NodeDir;$env:PATH"
        $NpmCmd = Join-Path $NodeDir "npm.cmd"
        Write-Host "Using portable Node.js: $NodeDir"
    }

    Push-Location $FrontendDir
    try {
        if (-not (Test-Path "node_modules")) {
            if (Test-Path "package-lock.json") {
                & $NpmCmd ci --no-audit --no-fund
                if ($LASTEXITCODE -ne 0) {
                    Write-Host "npm ci failed; falling back to npm install..." -ForegroundColor DarkYellow
                    if (Test-Path "node_modules") {
                        Remove-Item -Recurse -Force "node_modules"
                    }
                    & $NpmCmd install --no-audit --no-fund
                    if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
                }
            } else {
                & $NpmCmd install --no-audit --no-fund
                if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
            }
        }
        & $NpmCmd run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "`n[1/4] Skipping frontend build (-SkipFrontendBuild)" -ForegroundColor DarkGray
}

if (-not (Test-Path (Join-Path $FrontendDist "index.html"))) {
    throw "Frontend build output missing: $FrontendDist\index.html"
}

Write-Host "`n[2/4] Updating backend\app, frontend_dist, and launcher scripts..." -ForegroundColor Yellow
$DstApp = Join-Path $DstBackend "app"
if (Test-Path $DstApp) {
    Remove-Item -Recurse -Force $DstApp
}
Copy-Item -Recurse -Force (Join-Path $RepoRoot "backend\app") $DstApp
Get-ChildItem -Path $DstApp -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

$StaleSiteApp = Join-Path $BundleAbs "python\Lib\site-packages\app"
if (Test-Path $StaleSiteApp) {
    Remove-Item -Recurse -Force $StaleSiteApp
    Write-Host "Removed stale site-packages\app so backend\app is always used." -ForegroundColor DarkYellow
}

if (Test-Path $DstFrontend) {
    Remove-Item -Recurse -Force $DstFrontend
}
Copy-Item -Recurse -Force $FrontendDist $DstFrontend

foreach ($BatName in @("start_offline.bat", "rebuild_index_offline.bat")) {
    $BatText = [System.IO.File]::ReadAllText((Join-Path $ScriptDir $BatName))
    $BatCrlf = ($BatText -replace "`r`n", "`n") -replace "`n", "`r`n"
    [System.IO.File]::WriteAllText((Join-Path $BundleAbs $BatName), $BatCrlf, [System.Text.Encoding]::ASCII)
}
Copy-Item -Force (Join-Path $ScriptDir "README_OFFLINE.txt") (Join-Path $BundleAbs "README_OFFLINE.txt")

Write-Host "`n[3/4] Ensuring CPU tuning keys exist in backend\.env..." -ForegroundColor Yellow
$EnvFile = Join-Path $DstBackend ".env"
if (Test-Path $EnvFile) {
    $EnvRaw = [System.IO.File]::ReadAllText($EnvFile)
    $LinesToAdd = @()
    if ($EnvRaw -notmatch "(?m)^EMBEDDING_BATCH_SIZE=") {
        $LinesToAdd += "EMBEDDING_BATCH_SIZE=8"
    }
    if ($EnvRaw -notmatch "(?m)^EMBEDDING_MAX_SEQ_LENGTH=") {
        $LinesToAdd += "EMBEDDING_MAX_SEQ_LENGTH=512"
    }
    if ($LinesToAdd.Count -gt 0) {
        $Prefix = if ($EnvRaw.EndsWith("`n")) { "" } else { "`r`n" }
        $AppendText = $Prefix + ($LinesToAdd -join "`r`n") + "`r`n"
        [System.IO.File]::AppendAllText($EnvFile, $AppendText, [System.Text.Encoding]::UTF8)
        Write-Host ("Added to .env: " + ($LinesToAdd -join ", ")) -ForegroundColor Green
    } else {
        Write-Host "CPU tuning keys already present in backend\.env." -ForegroundColor DarkGray
    }
} else {
    Write-Warning "backend\.env not found at $EnvFile; skipping .env update."
}

Write-Host "`n[4/4] Running strict offline smoke test (HF_HUB_OFFLINE=1)..." -ForegroundColor Yellow
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
$env:HF_HUB_DISABLE_TELEMETRY = "1"
Push-Location $DstBackend
try {
    $TestCode = @"
from app.core.config import get_settings
from app.main import create_app
from app.services.embedding.factory import get_embedding_provider
s = get_settings()
app = create_app()
assert app.state.frontend_served is True, 'frontend_dist not served!'
assert any(r.path == '/api/v1/imports/commit-async' for r in app.routes), 'async import route missing!'
p = get_embedding_provider(s)
vecs = p.embed_queries(['The display shall operate from -40C to +85C.'])
assert vecs.shape[0] == 1 and vecs.shape[1] > 0, f'Unexpected vector shape: {vecs.shape}'
print(f'OFFLINE PATCH TEST PASSED: model={s.embedding_model}, batch_size={s.embedding_batch_size}, max_seq_length={s.embedding_max_seq_length}, dim={vecs.shape[1]}')
"@
    & $PythonExe -c $TestCode
    if ($LASTEXITCODE -ne 0) { throw "Offline smoke test failed!" }
} finally {
    Pop-Location
}

Write-Host "`nSUCCESS! Updated code in '$BundleAbs' without touching backend\data, python, or models." -ForegroundColor Green
