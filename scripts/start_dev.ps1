# One-Command Launcher for PRALAYA-X Backend + Frontend (Windows PowerShell)
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"

Write-Host "Starting PRALAYA-X Backend (0.0.0.0:8010)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$backendDir'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8010"

Write-Host "Starting PRALAYA-X Frontend (0.0.0.0:5173 - accessible on LAN mobile/tablet)..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$frontendDir'; npm run dev -- --host"
