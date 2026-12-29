@echo off
setlocal
cd /d "%~dp0"
title PRALAYA-X Voice-Only Desktop Agent
echo ============================================================
echo   PRALAYA-X Hands-Free Desktop Voice Agent
echo   Zero-Keyboard Mode ^| Online (Sarvam/Groq) + Offline (Qwen3)
echo ============================================================

set "PY_CMD="
if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
) else (
    for /f "delims=" %%I in ('where python 2^>nul') do (
        if not defined PY_CMD (
            echo %%I | findstr /i "WindowsApps" >nul
            if errorlevel 1 (
                "%%I" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
                if not errorlevel 1 set "PY_CMD=%%I"
            )
        )
    )
)

if not defined PY_CMD (
    echo Python 3.10+ is required. Install Python 3.11 from python.org and re-run.
    if "%~1"=="" pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating isolated agent environment using "%PY_CMD%"...
    "%PY_CMD%" -m venv .venv
    if errorlevel 1 (
        echo Failed to create virtual environment.
        if "%~1"=="" pause
        exit /b 1
    )
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\pip.exe install -r requirements.txt
    if errorlevel 1 (
        echo Failed to install voice agent dependencies.
        if "%~1"=="" pause
        exit /b 1
    )
)

echo Launching PRALAYA-X Voice Agent...
.venv\Scripts\python.exe pralaya_voice_agent.py %*
set "EXIT_CODE=%errorlevel%"
if "%~1"=="" pause
exit /b %EXIT_CODE%
