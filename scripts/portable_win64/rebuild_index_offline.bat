@echo off
setlocal
chcp 65001 >nul
title 需求比對工具 - 重建向量索引（離線）

set "ROOT_DIR=%~dp0"
set "PYTHON_EXE=%ROOT_DIR%python\python.exe"
set "BACKEND_DIR=%ROOT_DIR%backend"

set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
set "HF_HUB_DISABLE_TELEMETRY=1"
set "TOKENIZERS_PARALLELISM=false"
set "PYTHONUTF8=1"

if not exist "%PYTHON_EXE%" (
    echo [錯誤] 找不到嵌入式 Python：%PYTHON_EXE%
    pause
    exit /b 1
)

cd /d "%BACKEND_DIR%"
echo 正在使用本地模型重建全部歷史需求的向量索引，請稍候...
"%PYTHON_EXE%" -c "from app.core.config import get_settings; from app.db.session import SessionLocal; from app.services.embedding.factory import get_embedding_provider; from app.services.requirement_service import rebuild_all_embeddings; s = get_settings(); p = get_embedding_provider(s); db = SessionLocal(); n = rebuild_all_embeddings(db, p); db.close(); print(f'Done! Rebuilt {n} embeddings using {p.model_name}.')"
echo.
pause
