@echo off
setlocal
chcp 65001 >nul
title 需求比對工具（離線可攜版）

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
    echo [錯誤] 找不到嵌入式 Python：%PYTHON_EXE%
    echo 請確認已完整解壓縮可攜版資料夾，且未移動資料夾內部結構。
    pause
    exit /b 1
)

if not exist "%BACKEND_DIR%\app\main.py" (
    echo [錯誤] 找不到後端程式目錄：%BACKEND_DIR%
    pause
    exit /b 1
)

cd /d "%BACKEND_DIR%"

echo [1/2] 檢查與更新本地資料庫結構...
"%PYTHON_EXE%" -m alembic upgrade head
if errorlevel 1 (
    echo.
    echo [錯誤] 資料庫初始化失敗。
    echo 若訊息顯示缺少 DLL 或 VCOMP140/MSVCP140，請先執行 redist\vc_redist.x64.exe 後再重試。
    pause
    exit /b 1
)

echo [2/2] 啟動需求比對工具（http://127.0.0.1:%PORT%）...
echo.
echo   提示：
echo   - 啟動完成後會自動開啟瀏覽器。
echo   - 第一次執行比對或匯入時，會將 Harrier-270M 模型載入記憶體（約數秒鐘）。
echo   - 使用完畢後請關閉此視窗或按 Ctrl+C 停止服務。
echo.

rem Poll health endpoint in background and open default browser automatically
start "" /b powershell -NoProfile -WindowStyle Hidden -Command ^
    "$url = 'http://127.0.0.1:%PORT%/api/v1/health'; " ^
    "for ($i = 0; $i -lt 45; $i++) { " ^
    "  try { " ^
    "    $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2; " ^
    "    if ($r.StatusCode -eq 200) { Start-Process 'http://127.0.0.1:%PORT%'; break } " ^
    "  } catch {} " ^
    "  Start-Sleep -Seconds 1 " ^
    "}"

"%PYTHON_EXE%" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%
if errorlevel 1 (
    echo.
    echo [錯誤] 伺服器異常結束。
    echo 若為 DLL 載入失敗，請先安裝 redist\vc_redist.x64.exe。
    echo 若為連接埠 %PORT% 已被佔用，可在 CMD 執行：set PORT=8080 ^&^& start_offline.bat
    pause
    exit /b 1
)
