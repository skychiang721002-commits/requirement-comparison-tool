#requires -Version 5.1
param(
    [string]$PythonVersion = "3.12.10",
    [string]$NodeVersion = "22.14.0",
    [string]$ModelId = "microsoft/harrier-oss-v1-270m",
    [string]$OutputRoot = "dist_portable",
    [string]$BundleName = "RequirementComparisonTool-Portable-Win64",
    [switch]$SkipFrontendBuild,
    [switch]$SkipVcRedist,
    [switch]$CreateZip
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
$OutRootAbs = if ([System.IO.Path]::IsPathRooted($OutputRoot)) { $OutputRoot } else { Join-Path $RepoRoot $OutputRoot }
$CacheDir = Join-Path $OutRootAbs "_cache"
$BundleDir = Join-Path $OutRootAbs $BundleName
$PythonDir = Join-Path $BundleDir "python"
$PythonExe = Join-Path $PythonDir "python.exe"
$ModelFolderName = ($ModelId -split "/")[-1]
$ModelDir = Join-Path $BundleDir "models\$ModelFolderName"

Write-Host "=== Building Windows 64-bit CPU Offline Portable Bundle ===" -ForegroundColor Cyan
Write-Host "RepoRoot  : $RepoRoot"
Write-Host "BundleDir : $BundleDir"
Write-Host "Python    : $PythonVersion (embeddable amd64)"
Write-Host "Node.js   : $NodeVersion (auto-portable if npm not installed)"
Write-Host "Model     : $ModelId"

New-Item -ItemType Directory -Force -Path $CacheDir | Out-Null

# 1. Build frontend
$FrontendDir = Join-Path $RepoRoot "frontend"
$FrontendDist = Join-Path $FrontendDir "dist"
if (-not $SkipFrontendBuild) {
    Write-Host "`n[1/9] Building frontend (React + Vite)..." -ForegroundColor Yellow

    $NpmCommand = Get-Command npm -ErrorAction SilentlyContinue
    if ($NpmCommand) {
        $NpmCmdInfo = Get-Command npm.cmd -ErrorAction SilentlyContinue | Select-Object -First 1
        $NpmCmd = if ($NpmCmdInfo) { $NpmCmdInfo.Source } else { "npm" }
        Write-Host "Using system npm: $NpmCmd"
    } else {
        Write-Host "npm not found on system. Downloading portable Node.js v$NodeVersion (win-x64)..." -ForegroundColor Cyan
        $NodeZipName = "node-v$NodeVersion-win-x64.zip"
        $NodeZipPath = Join-Path $CacheDir $NodeZipName
        $NodeUrl = "https://nodejs.org/dist/v$NodeVersion/$NodeZipName"
        if (-not (Test-Path $NodeZipPath)) {
            Invoke-WebRequest -Uri $NodeUrl -OutFile $NodeZipPath -UseBasicParsing
        }
        $NodeExtractRoot = Join-Path $CacheDir "node"
        $NodeDir = Join-Path $NodeExtractRoot "node-v$NodeVersion-win-x64"
        if (-not (Test-Path (Join-Path $NodeDir "npm.cmd"))) {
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
        if (Test-Path "package-lock.json") {
            & $NpmCmd ci --no-audit --no-fund
            if ($LASTEXITCODE -ne 0) {
                Write-Host "npm ci failed; falling back to npm install (cross-OS lockfile)..." -ForegroundColor DarkYellow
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
        & $NpmCmd run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "`n[1/9] Skipping frontend build (-SkipFrontendBuild)" -ForegroundColor DarkGray
}
if (-not (Test-Path (Join-Path $FrontendDist "index.html"))) {
    throw "Frontend build output missing: $FrontendDist\index.html"
}

# 2. Prepare clean bundle directory
Write-Host "`n[2/9] Preparing bundle directory..." -ForegroundColor Yellow
if (Test-Path $BundleDir) {
    Remove-Item -Recurse -Force $BundleDir
}
New-Item -ItemType Directory -Force -Path $BundleDir, $PythonDir, $ModelDir | Out-Null

# 3. Download and extract official Python embeddable zip
Write-Host "`n[3/9] Downloading & extracting Python $PythonVersion embeddable (amd64)..." -ForegroundColor Yellow
$PyZipName = "python-$PythonVersion-embed-amd64.zip"
$PyZipPath = Join-Path $CacheDir $PyZipName
$PyUrl = "https://www.python.org/ftp/python/$PythonVersion/$PyZipName"
if (-not (Test-Path $PyZipPath)) {
    Invoke-WebRequest -Uri $PyUrl -OutFile $PyZipPath -UseBasicParsing
}
Expand-Archive -Path $PyZipPath -DestinationPath $PythonDir -Force

# Enable site-packages and add ..\backend to sys.path
$PthFile = Get-ChildItem -Path $PythonDir -Filter "python*._pth" | Select-Object -First 1
if (-not $PthFile) {
    throw "Could not locate python*._pth in $PythonDir"
}
$PyShort = ($PythonVersion -split "\.")[0] + ($PythonVersion -split "\.")[1]
$PthContent = @(
    "python$PyShort.zip",
    ".",
    "..\backend",
    "Lib\site-packages",
    "import site"
) -join "`r`n"
[System.IO.File]::WriteAllText($PthFile.FullName, $PthContent + "`r`n", [System.Text.Encoding]::ASCII)

# 4. Bootstrap pip
Write-Host "`n[4/9] Bootstrapping pip inside embedded Python..." -ForegroundColor Yellow
$GetPipPath = Join-Path $CacheDir "get-pip.py"
if (-not (Test-Path $GetPipPath)) {
    Invoke-WebRequest -Uri "https://bootstrap.pypa.io/get-pip.py" -OutFile $GetPipPath -UseBasicParsing
}
& $PythonExe $GetPipPath --no-warn-script-location
if ($LASTEXITCODE -ne 0) { throw "get-pip.py failed" }

# 5. Install CPU-only PyTorch first (saves ~2.5 GB vs CUDA wheels)
Write-Host "`n[5/9] Installing CPU-only PyTorch, sentence-transformers, and backend dependencies..." -ForegroundColor Yellow
& $PythonExe -m pip install --no-cache-dir --no-warn-script-location `
    torch --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) { throw "Failed to install CPU PyTorch" }

& $PythonExe -m pip install --no-cache-dir --no-warn-script-location `
    "sentence-transformers>=3.3.0" "huggingface_hub>=0.26.0"
if ($LASTEXITCODE -ne 0) { throw "Failed to install sentence-transformers" }

& $PythonExe -m pip install --no-cache-dir --no-warn-script-location (Join-Path $RepoRoot "backend")
if ($LASTEXITCODE -ne 0) { throw "Failed to install backend package" }

# 6. Download embedding model locally without symlinks
Write-Host "`n[6/9] Downloading embedding model '$ModelId'..." -ForegroundColor Yellow
& $PythonExe (Join-Path $RepoRoot "scripts\download_model.py") --model $ModelId --output $ModelDir
if ($LASTEXITCODE -ne 0) { throw "Model download failed" }

# 7. Copy clean application files & launchers
Write-Host "`n[7/9] Copying backend, frontend_dist, sample_data, and offline launchers..." -ForegroundColor Yellow
$DstBackend = Join-Path $BundleDir "backend"
New-Item -ItemType Directory -Force -Path $DstBackend, (Join-Path $DstBackend "data") | Out-Null
Copy-Item -Recurse -Force (Join-Path $RepoRoot "backend\app") (Join-Path $DstBackend "app")
Copy-Item -Recurse -Force (Join-Path $RepoRoot "backend\alembic") (Join-Path $DstBackend "alembic")
Copy-Item -Force (Join-Path $RepoRoot "backend\alembic.ini") (Join-Path $DstBackend "alembic.ini")
Copy-Item -Force (Join-Path $RepoRoot "backend\pyproject.toml") (Join-Path $DstBackend "pyproject.toml")
Copy-Item -Force (Join-Path $RepoRoot "backend\.env.example") (Join-Path $DstBackend ".env.example")

Copy-Item -Recurse -Force $FrontendDist (Join-Path $BundleDir "frontend_dist")
Copy-Item -Recurse -Force (Join-Path $RepoRoot "sample_data") (Join-Path $BundleDir "sample_data")

foreach ($BatName in @("start_offline.bat", "rebuild_index_offline.bat")) {
    $BatText = [System.IO.File]::ReadAllText((Join-Path $ScriptDir $BatName))
    $BatCrlf = ($BatText -replace "`r`n", "`n") -replace "`n", "`r`n"
    [System.IO.File]::WriteAllText((Join-Path $BundleDir $BatName), $BatCrlf, [System.Text.Encoding]::ASCII)
}
Copy-Item -Force (Join-Path $ScriptDir "README_OFFLINE.txt") (Join-Path $BundleDir "README_OFFLINE.txt")

$EnvContent = @(
    "DATABASE_URL=sqlite:///./data/requirements.db",
    "EMBEDDING_PROVIDER=sentence_transformers",
    "EMBEDDING_MODEL=../models/$ModelFolderName",
    "EMBEDDING_LOCAL_FILES_ONLY=true",
    "EMBEDDING_QUERY_INSTRUCTION=Given a customer technical requirement, retrieve similar historical requirements with relevant classification and Q&A records.",
    "EMBEDDING_DEVICE=cpu",
    "EMBEDDING_BATCH_SIZE=8",
    "EMBEDDING_MAX_SEQ_LENGTH=512",
    "HYBRID_SEMANTIC_WEIGHT=0.65",
    "HYBRID_LEXICAL_WEIGHT=0.35",
    "FRONTEND_DIST_DIR=../frontend_dist",
    "CORS_ORIGINS=http://127.0.0.1:8000,http://localhost:8000"
) -join "`r`n"
[System.IO.File]::WriteAllText((Join-Path $DstBackend ".env"), $EnvContent + "`r`n", [System.Text.Encoding]::UTF8)

if (-not $SkipVcRedist) {
    $RedistDir = Join-Path $BundleDir "redist"
    New-Item -ItemType Directory -Force -Path $RedistDir | Out-Null
    $VcPath = Join-Path $CacheDir "vc_redist.x64.exe"
    try {
        if (-not (Test-Path $VcPath)) {
            Invoke-WebRequest -Uri "https://aka.ms/vs/17/release/vc_redist.x64.exe" -OutFile $VcPath -UseBasicParsing
        }
        Copy-Item -Force $VcPath (Join-Path $RedistDir "vc_redist.x64.exe")
    } catch {
        Write-Warning "Could not download vc_redist.x64.exe automatically. Download it manually if target PC lacks VC++ runtime."
    }
}

# Remove __pycache__ inside copied app folders
Get-ChildItem -Path $DstBackend -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

$StaleSiteApp = Join-Path $PythonDir "Lib\site-packages\app"
if (Test-Path $StaleSiteApp) {
    Remove-Item -Recurse -Force $StaleSiteApp
}

# 8. Automated strict offline self-test
Write-Host "`n[8/9] Running strict offline smoke test (HF_HUB_OFFLINE=1)..." -ForegroundColor Yellow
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
p = get_embedding_provider(s)
vecs = p.embed_queries(['The display shall operate from -40C to +85C.'])
assert vecs.shape[0] == 1 and vecs.shape[1] > 0, f'Unexpected vector shape: {vecs.shape}'
print(f'OFFLINE SELF-TEST PASSED: model={s.embedding_model}, dim={vecs.shape[1]}, frontend_served=True')
"@
    & $PythonExe -c $TestCode
    if ($LASTEXITCODE -ne 0) { throw "Offline smoke test failed!" }
} finally {
    Pop-Location
}

# 9. Optional zip archive for USB transfer
if ($CreateZip) {
    Write-Host "`n[9/9] Creating portable zip archive..." -ForegroundColor Yellow
    $ZipOut = Join-Path $OutRootAbs "$BundleName.zip"
    if (Test-Path $ZipOut) { Remove-Item -Force $ZipOut }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory($BundleDir, $ZipOut, [System.IO.Compression.CompressionLevel]::Optimal, $true)
    $ZipSizeMb = [math]::Round((Get-Item $ZipOut).Length / 1MB, 1)
    Write-Host "Archive ready: $ZipOut ($ZipSizeMb MB)" -ForegroundColor Green
} else {
    Write-Host "`n[9/9] Skipped zip creation (pass -CreateZip to generate .zip)" -ForegroundColor DarkGray
}

Write-Host "`nSUCCESS! Copy '$BundleDir' (or the .zip) to the air-gapped Windows 10/11 PC and double-click start_offline.bat." -ForegroundColor Green
