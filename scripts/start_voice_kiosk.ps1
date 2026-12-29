# Opens PRALAYA-X so it can be used by voice alone, with no click needed to start.
# Uses its own Chrome profile: your normal Chrome settings are not touched, and the
# microphone is pre-allowed only for the PRALAYA-X address.
param(
    [string]$Url = "http://localhost:5173",
    [string]$ProfileDir = (Join-Path $env:LOCALAPPDATA "PRALAYA-X\voice-kiosk")
)
$ErrorActionPreference = "Stop"

$browser = @(
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $browser) { throw "Google Chrome or Microsoft Edge is required." }

function Test-Page([string]$Address) {
    try { Invoke-WebRequest $Address -UseBasicParsing -TimeoutSec 3 | Out-Null; return $true }
    catch { return $false }
}
$root = Split-Path -Parent $PSScriptRoot
$pageUp = Test-Page $Url
if (-not $pageUp) {
    & (Join-Path $PSScriptRoot "start_dev.ps1")
} elseif (-not (Test-Page "$Url/api/v1/health")) {
    # The page is running but its backend is not: start only the backend.
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\backend'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8010"
}
$deadline = (Get-Date).AddSeconds(90)
while (-not ((Test-Page $Url) -and (Test-Page "$Url/api/v1/health"))) {
    if ((Get-Date) -gt $deadline) { throw "PRALAYA-X did not start at $Url." }
    Start-Sleep -Seconds 2
}

$preferences = Join-Path $ProfileDir "Default\Preferences"
if (-not (Test-Path $preferences)) {
    $origin = ([Uri]$Url).GetLeftPart([UriPartial]::Authority)
    $allow = @{ "$origin,*" = @{ setting = 1 } }
    $json = @{ profile = @{ content_settings = @{ exceptions = @{
        media_stream_mic = $allow; geolocation = $allow } } } } | ConvertTo-Json -Depth 8
    New-Item -ItemType Directory -Force (Split-Path $preferences) | Out-Null
    [IO.File]::WriteAllText($preferences, $json)
}
& $browser "--user-data-dir=$ProfileDir" "--app=$Url" --start-maximized --no-first-run `
    --no-default-browser-check --autoplay-policy=no-user-gesture-required
