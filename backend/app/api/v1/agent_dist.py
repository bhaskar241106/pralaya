"""Download endpoint packaging the standalone PRALAYA-X Desktop Voice Agent."""

import io
import zipfile
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

router = APIRouter(prefix="/agent", tags=["desktop-agent"])


def _desktop_agent_dir() -> Path:
    # Resolves <repo>/desktop-agent cleanly regardless of working directory
    return Path(__file__).resolve().parents[4] / "desktop-agent"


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
