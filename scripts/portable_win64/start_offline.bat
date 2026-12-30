@echo off
setlocal
title Requirement Comparison Tool (Offline Portable)

set "ROOT_DIR=%~dp0"
set "PYTHON_EXE=%ROOT_DIR%python\python.exe"
set "BACKEND_DIR=%ROOT_DIR%backend"
if "%PORT%"=="" set "PORT=8000"

rem Strict offline settings: never contact Hugging Face or telemetry endpoints
set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
set "HF_HUB_DISABLE_TELEMETRY=1"
set "TOKENIZERS_PARALLELISM=false"
set "PYTHONUTF8=1"

if not exist "%PYTHON_EXE%" (
    echo [ERROR] Embedded Python not found: %PYTHON_EXE%
    echo Please make sure the portable folder is fully extracted and intact.
    pause
    exit /b 1
)

if not exist "%BACKEND_DIR%\app\main.py" (
    echo [ERROR] Backend folder not found: %BACKEND_DIR%
    pause
    exit /b 1
)

cd /d "%BACKEND_DIR%"

echo [1/2] Checking local SQLite database schema...
"%PYTHON_EXE%" -m alembic upgrade head
if errorlevel 1 (
    echo.
    echo [ERROR] Database initialization failed.
    echo If DLL errors appear, install redist\vc_redist.x64.exe first.
    pause
    exit /b 1
)

echo [2/2] Starting server at http://127.0.0.1:%PORT% ...
echo.
echo   Tips:
echo   - Your browser will open automatically once the server is ready.
echo   - First compare or import loads Harrier-270M into RAM (takes a few seconds).
echo   - Keep this window open while using the tool. Close it or press Ctrl+C to stop.
echo.

start "" /b powershell -NoProfile -WindowStyle Hidden -Command "$url = 'http://127.0.0.1:%PORT%/api/v1/health'; for ($i = 0; $i -lt 45; $i++) { try { $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2; if ($r.StatusCode -eq 200) { Start-Process 'http://127.0.0.1:%PORT%'; break } } catch {}; Start-Sleep -Seconds 1 }"

"%PYTHON_EXE%" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%
if errorlevel 1 (
    echo.
    echo [ERROR] Server stopped unexpectedly.
    echo If DLL errors appear, install redist\vc_redist.x64.exe first.
    echo If port %PORT% is in use, run in CMD: set PORT=8080 ^&^& start_offline.bat
    pause
    exit /b 1
)
