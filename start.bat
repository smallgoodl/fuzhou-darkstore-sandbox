@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ========================================================
echo   榕仓智选 · 福州前置仓空间决策与单仓 UE 指挥舱
echo   正在检查 Python 环境并启动本地服务...
echo ========================================================

where python >nul 2>&1
if errorlevel 1 (
    echo [错误] 未检测到 Python，请先安装 Python 3.10+ 并加入 PATH。
    pause
    exit /b 1
)

python -c "import fastapi, uvicorn, httpx, numpy, ortools" >nul 2>&1
if errorlevel 1 (
    echo [提示] 检测到缺少部分依赖，正在安装 requirements.txt ...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络连接或手动执行 pip install -r requirements.txt
        pause
        exit /b 1
    )
)

echo [就绪] 即将启动服务：http://127.0.0.1:8000
start "" http://127.0.0.1:8000
python -B -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
endlocal
