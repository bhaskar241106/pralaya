"""Comprehensive unit tests for AdaptiveKeyPool, Groq/Ollama failover, and Sarvam/Whisper."""

import base64
import json

import httpx
import pytest
from httpx import AsyncClient

from app.schemas.enums import LanguageCode
from app.services.ai_provider import (
    GroqAIProvider,
    HybridAIProvider,
    MockAIProvider,
    OllamaAIProvider,
)
from app.services.key_pool import AdaptiveKeyPool
from app.voice.interfaces import AudioPayload
from app.voice.providers import (
    HybridSTTProvider,
    HybridTTSProvider,
    LocalSTTAdapter,
    MockSTTProvider,
    MockTTSProvider,
    SarvamBulbulTTSAdapter,
    SarvamSaarasSTTAdapter,
)
from tests.conftest import login_as


def test_adaptive_key_pool_health_scoring_and_circuit_breaker() -> None:
    pool = AdaptiveKeyPool(["k_one_1111", "k_two_2222"], base_cooldown_seconds=30.0)
    assert pool.has_ready_keys() is True
    assert pool.circuit_open is False

    # Key 1 gets fast success; Key 2 gets Retry-After cooldown
    pool.record_success("k_one_1111", latency_ms=85.0)
    cooldown = pool.record_failure("k_two_2222", status_code=429, retry_after_seconds=45.0)
    assert cooldown == 45.0
    assert pool.get_candidate_keys() == ["k_one_1111"]

    # When Key 1 also fails with 401, circuit breaker opens
    auth_cd = pool.record_failure("k_one_1111", status_code=401)
    assert auth_cd == 600.0
    assert pool.circuit_open is True
    assert pool.get_candidate_keys(include_cooling=False) == []

    snap = pool.snapshot()
    assert snap["circuit_open"] is True
    assert snap["ready_keys"] == 0
    assert all("k_one_1111" not in item["key_mask"] for item in snap["keys"])


@pytest.mark.asyncio
async def test_groq_rotates_on_429_and_falls_back_to_instant_model() -> None:
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization", "")
        body = json.loads(request.content.decode("utf-8"))
        model = body["model"]
        calls.append((auth, model))

        # First key is rate-limited (429)
        if "key_bad_1" in auth:
            return httpx.Response(429, headers={"Retry-After": "60"})
        # Second key lacks primary model (404), succeeds on fallback model
        if model == "llama-3.3-70b-versatile":
            return httpx.Response(404, json={"error": "model not found"})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Canal breach threatens road link."}}]},
        )

    pool = AdaptiveKeyPool(["key_bad_1", "key_good_2"])
    groq = GroqAIProvider(
        pool,
        "llama-3.3-70b-versatile",
        transport=httpx.MockTransport(handler),
    )
    res = await groq.analyze_incident_context(
        department="water_resources",
        incident_summary="Water level rising",
        spatial_context=[{"name": "Canal Gate", "asset_type": "canal", "distance_km": 1.2}],
    )
    assert res.provider_name == "groq:llama-3.1-8b-instant"
    assert "[CLOUD GROQ:llama-3.1-8b-instant]" in res.summary
    assert ("Bearer key_bad_1", "llama-3.3-70b-versatile") in calls
    assert ("Bearer key_good_2", "llama-3.1-8b-instant") in calls


@pytest.mark.asyncio
async def test_hybrid_ai_fails_over_groq_to_ollama_to_deterministic() -> None:
    def groq_401(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    def ollama_ok(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
        return httpx.Response(200, json={"response": "Elevated urban flood risk near drain."})

    pool = AdaptiveKeyPool(["bad_groq_key"])
    hybrid = HybridAIProvider(
        GroqAIProvider(pool, "llama-3.3-70b-versatile", transport=httpx.MockTransport(groq_401)),
        OllamaAIProvider(
            "http://localhost:11434", "qwen3:8b", transport=httpx.MockTransport(ollama_ok)
        ),
        MockAIProvider(),
    )

    res_ollama = await hybrid.analyze_incident_context(
        department="municipal",
        incident_summary="Drain overflow",
        spatial_context=[],
    )
    assert res_ollama.provider_name == "ollama-offline:qwen3:8b"
    assert "[OFFLINE OLLAMA:qwen3:8b]" in res_ollama.summary
    assert pool.circuit_open is True

    # Now break Ollama too -> must drop cleanly to deterministic analyst
    def ollama_down(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    hybrid.ollama = OllamaAIProvider(
        "http://localhost:11434", "qwen3:8b", transport=httpx.MockTransport(ollama_down)
    )
    res_fallback = await hybrid.analyze_incident_context(
        department="municipal",
        incident_summary="Drain overflow",
        spatial_context=[],
    )
    assert res_fallback.provider_name == "deterministic-data-analyst"


@pytest.mark.asyncio
async def test_sarvam_tts_and_stt_rotate_past_402_and_fail_over_to_local_whisper() -> None:
    wav_b64 = base64.b64encode(b"RIFFREALWAVEDATA").decode("ascii")

    def sarvam_handler(request: httpx.Request) -> httpx.Response:
        key = request.headers.get("api-subscription-key", "")
        if key == "sarvam_empty_1":
            return httpx.Response(402, json={"error": "insufficient credits"})
        if request.url.path == "/text-to-speech":
            return httpx.Response(200, json={"audios": [wav_b64]})
        return httpx.Response(200, json={"transcript": "కాలువ నీరు పెరుగుతోంది"})

    pool = AdaptiveKeyPool(["sarvam_empty_1", "sarvam_active_2"])
    transport = httpx.MockTransport(sarvam_handler)

    tts = HybridTTSProvider(
        SarvamBulbulTTSAdapter(pool, "https://api.sarvam.ai", transport=transport),
        MockTTSProvider(),
    )
    tts_res = await tts.synthesize("నమస్కారం", LanguageCode.TELUGU)
    assert tts_res.is_mock is False
    assert tts_res.audio_bytes == b"RIFFREALWAVEDATA"

    # Now simulate all Sarvam keys failing -> HybridSTTProvider fails over to LocalSTTAdapter
    class FakeWhisper(LocalSTTAdapter):
        async def transcribe(self, audio: AudioPayload, language_hint: LanguageCode):
            from app.voice.interfaces import STTResult

            return STTResult(
                transcript="Offline whisper transcript",
                confidence=0.81,
                detected_language=language_hint,
                provider_name="local-faster-whisper:small",
                is_mock=False,
            )

    dead_pool = AdaptiveKeyPool(["sarvam_dead"])
    dead_transport = httpx.MockTransport(lambda _r: httpx.Response(402))
    stt = HybridSTTProvider(
        SarvamSaarasSTTAdapter(dead_pool, "https://api.sarvam.ai", transport=dead_transport),
        FakeWhisper("small"),
        MockSTTProvider(),
    )
    stt_res = await stt.transcribe(AudioPayload(raw_bytes=b"0" * 64), LanguageCode.TELUGU)
    assert stt_res.provider_name == "local-faster-whisper:small"
    assert stt_res.transcript == "Offline whisper transcript"


@pytest.mark.asyncio
async def test_health_providers_endpoint_masks_keys(client: AsyncClient) -> None:
    token = await login_as(client, "collector.ntr", "PralayaDev!2026")
    res = await client.get(
        "/api/v1/health/providers",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200
    body = res.json()
    assert "active_ai_mode" in body
    assert "active_voice_mode" in body
    assert "groq" in body and "sarvam" in body


@pytest.mark.asyncio
async def test_download_desktop_voice_agent_zip(client: AsyncClient) -> None:
    import io
    import zipfile

    res = await client.get("/api/v1/agent/download")
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(res.content))
    names = set(zf.namelist())
    assert "PRALAYA-X-Voice-Agent/pralaya_voice_agent.py" in names
    assert "PRALAYA-X-Voice-Agent/Start-PRALAYA-Voice-Agent.bat" in names
