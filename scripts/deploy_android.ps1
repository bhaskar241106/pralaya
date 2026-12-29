# Build and deploy PRALAYA-X Android APK over USB or Wireless Debugging (ADB)
param(
    [string]$DeviceAddress = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$frontendDir = Join-Path $root "frontend"
$androidDir = Join-Path $frontendDir "android"
$adb = Join-Path $env:LOCALAPPDATA "Android\Sdk\platform-tools\adb.exe"

if (-not (Test-Path $adb)) {
    throw "adb.exe not found at $adb. Ensure Android SDK platform-tools is installed."
}

$env:ANDROID_HOME = Join-Path $env:LOCALAPPDATA "Android\Sdk"
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME

Write-Host "1/3 Syncing web assets into Capacitor Android..." -ForegroundColor Cyan
Push-Location $frontendDir
npm run cap:sync
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "2/3 Building Android Debug APK..." -ForegroundColor Cyan
Push-Location $androidDir
.\gradlew.bat assembleDebug
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Pop-Location
Pop-Location

$apkPath = Join-Path $androidDir "app\build\outputs\apk\debug\app-debug.apk"

if ($DeviceAddress) {
    Write-Host "Connecting to wireless debugging target $DeviceAddress..." -ForegroundColor Cyan
    & $adb connect $DeviceAddress
}

Write-Host "3/3 Installing APK on connected device(s)..." -ForegroundColor Cyan
& $adb install -r $apkPath
& $adb shell am start -n org.pralayax.ops/.MainActivity
Write-Host "Done! Set Backend Server URL on login screen to http://<YOUR_PC_LAN_IP>:8010" -ForegroundColor Green
