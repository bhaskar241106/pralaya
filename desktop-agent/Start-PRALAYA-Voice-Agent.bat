@echo off
title PRALAYA-X Voice-Only Desktop Agent
echo ============================================================
echo   PRALAYA-X Hands-Free Desktop Voice Agent
echo   Zero-Keyboard Mode | Online (Sarvam/Groq) + Offline (Qwen3)
echo ============================================================

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo Python 3.11+ is required. Install Python from python.org and re-run.
    pause
    exit /b 1
)

if not exist ".venv" (
    echo Creating isolated agent environment...
    python -m venv .venv
    .venv\Scripts\python.exe -m pip install --upgrade pip
    .venv\Scripts\pip.exe install -r requirements.txt
)

echo Launching PRALAYA-X Voice Agent...
.venv\Scripts\python.exe pralaya_voice_agent.py
pause
