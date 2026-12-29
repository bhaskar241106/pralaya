# PRALAYA-X Android APKs

This directory stores compiled Android APK installers for the **PRALAYA-X Field** mobile application (`field_operator` Field Responder role).

- **Latest Debug APK**: `PRALAYA-X-Field-debug.apk` (git-ignored binary; generated locally and served by `GET /api/v1/agent/apk`).
- **To rebuild & export into this folder**:
  ```powershell
  cd frontend
  npm run cap:sync
  cd android
  .\gradlew.bat assembleDebug
  Copy-Item .\app\build\outputs\apk\debug\app-debug.apk ..\..\apks\PRALAYA-X-Field-debug.apk -Force
  ```
- **To install via ADB in your lab**:
  ```powershell
  adb install -r "C:\Users\bhaskar\Desktop\Pralaya\apks\PRALAYA-X-Field-debug.apk"
  ```
