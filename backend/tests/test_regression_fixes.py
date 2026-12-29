"""Regression tests for WebSocket 4401 auth close, LocalSTT CPU fallback, and feed null safety."""

import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient
from starlette.websockets import WebSocketDisconnect

from app.config.settings import Settings, get_settings
from app.database.session import DatabaseManager, reset_db_manager
from app.main import create_app
from app.schemas.api import VoiceProcessRequest
from app.schemas.common import GeoPoint
from app.schemas.enums import HazardType, LanguageCode
from app.services import live_feeds
from app.voice.interfaces import AudioPayload
from app.voice.pipeline import VoicePipeline
from app.voice.providers import LocalSTTAdapter
from tests.conftest import login_as


def test_websocket_missing_invalid_and_empty_token_close_with_4401(
    test_settings: Settings,
) -> None:
    manager = DatabaseManager(test_settings)
    reset_db_manager(manager)
    app = create_app(test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings

    try:
        with TestClient(app) as tc:
            for bad_query in ("", "?token=invalid", "?token="):
                with pytest.raises(WebSocketDisconnect) as exc_info:
                    with tc.websocket_connect(f"/ws/incidents{bad_query}") as ws:
                        ws.receive_json()
                assert exc_info.value.code == 4401

            login_resp = tc.post(
                "/api/v1/auth/login",
                json={"username": "collector.ntr", "password": "PralayaDev!2026"},
            )
            assert login_resp.status_code == 200
            token = login_resp.json()["access_token"]

            with tc.websocket_connect(f"/ws/incidents?token={token}") as ws:
                msg = ws.receive_json()
                assert msg["event"] == "connected"
    finally:
        reset_db_manager(None)


@pytest.mark.asyncio
async def test_local_stt_falls_back_to_cpu_on_cuda_runtime_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    load_calls: list[tuple[str, str, bool]] = []

    class FakeModel:
        def __init__(self, device: str) -> None:
            self.device = device

        def transcribe(self, _path: str, language: str | None = None, beam_size: int = 3):
            if self.device == "auto":
                raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
            return [SimpleNamespace(text="Canal level rising near Vijayawada")], SimpleNamespace(
                language_probability=0.91
            )

    def fake_whisper_model(
        model_size: str,
        *,
        device: str = "auto",
        compute_type: str = "int8",
        local_files_only: bool = False,
    ) -> FakeModel:
        load_calls.append((model_size, device, local_files_only))
        return FakeModel(device)

    monkeypatch.setitem(
        sys.modules,
        "faster_whisper",
        SimpleNamespace(WhisperModel=fake_whisper_model),
    )
    LocalSTTAdapter._model_instances.clear()
    LocalSTTAdapter._prefer_cpu = False

    try:
        adapter = LocalSTTAdapter("small")
        audio = AudioPayload(raw_bytes=b"RIFF" + b"\x00" * 64)
        res1 = await adapter.transcribe(audio, LanguageCode.ENGLISH)
        assert res1.transcript == "Canal level rising near Vijayawada"
        assert res1.is_mock is False
        assert LocalSTTAdapter._prefer_cpu is True
        assert ("small", "auto", True) in load_calls
        assert ("small", "cpu", True) in load_calls

        # Second call should go directly to cached CPU model without retrying CUDA
        calls_before = len(load_calls)
        res2 = await adapter.transcribe(audio, LanguageCode.ENGLISH)
        assert res2.transcript == "Canal level rising near Vijayawada"
        assert len(load_calls) == calls_before
    finally:
        LocalSTTAdapter._model_instances.clear()
        LocalSTTAdapter._prefer_cpu = False


@pytest.mark.asyncio
async def test_live_osm_handles_null_tags_and_center(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_query(_lat: float, _lon: float, _radius: int):
        return [
            {"type": "node", "id": 1, "tags": None, "center": None},
            {
                "type": "way",
                "id": 2,
                "tags": {"amenity": "hospital", "name": "GGH"},
                "center": None,
            },
            {
                "type": "way",
                "id": 3,
                "tags": {"amenity": "hospital", "name": "NTR General Hospital"},
                "center": {"lat": 16.51, "lon": 80.64},
            },
        ]

    monkeypatch.setattr(live_feeds, "_query_overpass_elements", fake_query)
    live_feeds._FEED_CACHE.clear()
    cfg = Settings(_env_file=None, app_env="development", enable_live_osm=True)
    assets = await live_feeds.fetch_live_osm_infrastructure(
        GeoPoint(latitude=16.5062, longitude=80.6480, district="NTR"),
        settings=cfg,
    )
    assert len(assets) == 1
    assert "NTR General Hospital" in assets[0].name


@pytest.mark.asyncio
async def test_field_report_survives_enrichment_exception(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.v1 import voice as voice_router

    async def boom_assets(*_args, **_kwargs):
        raise RuntimeError("Overpass temporary failure")

    monkeypatch.setattr(voice_router, "fetch_live_osm_infrastructure", boom_assets)
    token = await login_as(client, "field.operator", "PralayaField!2026")
    resp = await client.post(
        "/api/v1/voice/field-report",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "sample_transcript": "Bridge flooded near Vijayawada bus stand",
            "reported_location": "Vijayawada",
            "coordinates": {"latitude": 16.5062, "longitude": 80.6480, "district": "NTR"},
            "language_hint": "en-IN",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["incident"]["status"] == "reported"
    assert body["nearby_assets"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("keyword", "expected_hazard"),
    [
        ("sos", HazardType.PUBLIC_SAFETY),
        ("fire", HazardType.PUBLIC_SAFETY),
        ("వరద", HazardType.FLOOD),
    ],
)
async def test_short_hazard_keywords_accepted_by_pipeline_and_assistant(
    client: AsyncClient,
    keyword: str,
    expected_hazard: HazardType,
) -> None:
    pipeline = VoicePipeline.from_settings(Settings())
    pipe_res = await pipeline.process(
        VoiceProcessRequest(
            sample_transcript=keyword,
            coordinates=GeoPoint(latitude=16.5062, longitude=80.6480),
        ),
        actor_id="field.operator",
    )
    assert pipe_res.extracted_incident is not None
    assert pipe_res.extracted_incident.hazard_type == expected_hazard
    assert pipe_res.transcript == keyword

    token = await login_as(client, "field.operator", "PralayaField!2026")
    resp = await client.post(
        "/api/v1/voice/assistant",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "transcript": keyword,
            "coordinates": {"latitude": 16.5062, "longitude": 80.6480},
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["intent"] == "report_hazard"
    assert body["report_recorded"] is True
    assert body["incident_id"] is not None
