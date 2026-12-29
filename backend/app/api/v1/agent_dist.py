"""Download endpoint packaging the standalone Desktop Voice Agent & Android APK."""

import io
import zipfile
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, StreamingResponse

router = APIRouter(prefix="/agent", tags=["desktop-agent"])


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _desktop_agent_dir() -> Path:
    return _repo_root() / "desktop-agent"


def _android_apk_path() -> Path:
    packaged = _repo_root() / "apks" / "PRALAYA-X-Field-debug.apk"
    if packaged.exists():
        return packaged
    return (
        _repo_root()
        / "frontend"
        / "android"
        / "app"
        / "build"
        / "outputs"
        / "apk"
        / "debug"
        / "app-debug.apk"
    )


@router.get("/apk")
async def download_android_apk() -> FileResponse:
    """Serve the compiled Android Capacitor APK directly for wireless mobile installation."""
    apk = _android_apk_path()
    if not apk.exists():
        raise HTTPException(status_code=404, detail="Android APK has not been built yet.")
    return FileResponse(
        path=apk,
        media_type="application/vnd.android.package-archive",
        filename="PRALAYA-X.apk",
    )


@router.get("/download")
async def download_desktop_voice_agent() -> StreamingResponse:
    """Package and download the standalone voice-only desktop agent as a ZIP archive."""
    agent_dir = _desktop_agent_dir()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_name in (
            "pralaya_voice_agent.py",
            "Start-PRALAYA-Voice-Agent.bat",
            "requirements.txt",
            "README.md",
        ):
            file_path = agent_dir / file_name
            if file_path.exists():
                zf.write(file_path, arcname=f"PRALAYA-X-Voice-Agent/{file_name}")
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="PRALAYA-X-Voice-Agent.zip"',
        },
    )
