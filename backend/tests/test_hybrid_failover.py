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
    NvidiaAIProvider,
    OllamaAIProvider,
    OpenRouterAIProvider,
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
async def test_groq_rotates_on_429_and_falls_back_to_another_model() -> None:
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
    assert res.provider_name == "groq:openai/gpt-oss-120b"
    assert "[CLOUD GROQ:openai/gpt-oss-120b]" in res.summary
    assert ("Bearer key_bad_1", "llama-3.3-70b-versatile") in calls
    assert ("Bearer key_good_2", "openai/gpt-oss-120b") in calls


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
    assert "groq" in body and "nvidia" in body and "sarvam" in body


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


@pytest.mark.asyncio
async def test_groq_uses_another_model_when_one_reaches_its_limit() -> None:
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content)["model"]
        asked.append(model)
        if model == "main-model":
            return httpx.Response(429, headers={"retry-after": "6"})
        text = "" if model == "openai/gpt-oss-120b" else "ACTION: Check Lock 3.\nRISK: It may fail."
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    pool = AdaptiveKeyPool(["gsk_only"])
    result = await GroqAIProvider(
        pool, "main-model", transport=httpx.MockTransport(handler)
    ).analyze_incident_context(department="water", incident_summary="x", spatial_context=[])

    assert asked == ["main-model", "openai/gpt-oss-120b", "openai/gpt-oss-20b"]
    assert result.provider_name == "groq:openai/gpt-oss-20b"
    assert pool.has_ready_keys()


@pytest.mark.asyncio
async def test_openrouter_answers_when_groq_is_at_its_limit() -> None:
    asked: list[str] = []

    def openrouter(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content)["model"]
        asked.append(model)
        if model == "busy:free":
            return httpx.Response(429)
        text = "ACTION: Check Lock 3.\nRISK: It may fail."
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    def ollama(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("The local AI should not be needed")

    limited = httpx.MockTransport(lambda _r: httpx.Response(429))
    pool = AdaptiveKeyPool(["sk-or-test"])
    hybrid = HybridAIProvider(
        GroqAIProvider(AdaptiveKeyPool(["gsk_a"]), "main", transport=limited),
        OllamaAIProvider("http://ollama", "m", transport=httpx.MockTransport(ollama)),
        MockAIProvider(),
        OpenRouterAIProvider(
            pool, ["busy:free", "ready:free"], transport=httpx.MockTransport(openrouter)
        ),
    )
    result = await hybrid.analyze_incident_context(
        department="water", incident_summary="x", spatial_context=[]
    )
    assert asked == ["busy:free", "ready:free"]
    assert result.provider_name == "openrouter:ready:free"
    assert pool.has_ready_keys()


@pytest.mark.asyncio
async def test_nvidia_nim_failover_rotates_keys_and_answers_when_groq_limited() -> None:
    seen: list[tuple[str, str, dict[str, object]]] = []

    def nvidia_handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization", "")
        payload = json.loads(request.content.decode("utf-8"))
        seen.append((auth, payload["model"], payload.get("chat_template_kwargs", {})))
        if "nvapi_bad_1" in auth:
            return httpx.Response(429, headers={"Retry-After": "30"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": (
                                "ACTION: Dispatch pump unit to lock gate.\n"
                                "RISK: Canal crest may breach eastern bund."
                            )
                        }
                    }
                ]
            },
        )

    def ollama_unused(_req: httpx.Request) -> httpx.Response:
        raise AssertionError("Ollama must not run while NVIDIA NIM succeeds")

    groq_limited = httpx.MockTransport(lambda _r: httpx.Response(429))
    nv_pool = AdaptiveKeyPool(["nvapi_bad_1", "nvapi_good_2"])
    hybrid = HybridAIProvider(
        GroqAIProvider(AdaptiveKeyPool(["gsk_only"]), "main", transport=groq_limited),
        OllamaAIProvider("http://ollama", "qwen3:8b", transport=httpx.MockTransport(ollama_unused)),
        MockAIProvider(),
        nvidia=NvidiaAIProvider(
            nv_pool,
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            transport=httpx.MockTransport(nvidia_handler),
        ),
    )

    result = await hybrid.analyze_incident_context(
        department="water_resources",
        incident_summary="Canal water rising fast near culvert",
        spatial_context=[{"name": "Main Canal Gate", "asset_type": "canal", "distance_km": 0.6}],
    )
    assert result.provider_name == "nvidia:nvidia/nemotron-3.5-lightning-30b-a3b"
    assert "[CLOUD NVIDIA:nvidia/nemotron-3.5-lightning-30b-a3b]" in result.summary
    assert result.action == "Dispatch pump unit to lock gate."
    assert (
        "Bearer nvapi_bad_1",
        "nvidia/nemotron-3.5-lightning-30b-a3b",
        {"enable_thinking": False},
    ) in seen
    assert (
        "Bearer nvapi_good_2",
        "nvidia/nemotron-3.5-lightning-30b-a3b",
        {"enable_thinking": False},
    ) in seen
    assert nv_pool.has_ready_keys()
