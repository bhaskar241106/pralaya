"""Asleep, the assistant hears the whole room. None of that may leave this computer."""

import base64
from types import SimpleNamespace

import httpx
import pytest
from httpx import AsyncClient

from app.config.settings import Settings
from app.schemas.api import VoiceProcessRequest
from app.voice.pipeline import VoicePipeline
from app.voice.providers import LocalSTTAdapter, SarvamSaarasSTTAdapter
from tests.conftest import login_as
from tests.test_voice_assistant import COORDS, _wav

AUDIO = base64.b64encode(_wav(5000)).decode()
ONLINE = Settings(
    _env_file=None,
    app_env="development",
    voice_stt_provider="hybrid",
    voice_vad_provider="hybrid",
    sarvam_api_keys="test-key",
)


def _whisper_hears(monkeypatch: pytest.MonkeyPatch, words: str, logprob: float = -0.4) -> None:
    def transcribe(_path: str, **_options: object):
        return iter([SimpleNamespace(text=words, avg_logprob=logprob)]), None

    model = SimpleNamespace(transcribe=transcribe)
    monkeypatch.setattr(LocalSTTAdapter, "_get_or_load_model", lambda *_a: model)


@pytest.fixture
def no_internet(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    tried: list[str] = []

    async def refuse(_self: object, request: httpx.Request, **_kw: object) -> httpx.Response:
        tried.append(str(request.url))
        raise httpx.ConnectError("The test does not allow this")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refuse)
    return tried


async def _listen(*, asleep: bool) -> str:
    pipeline = VoicePipeline.from_settings(ONLINE, asleep=asleep)
    return (await pipeline.process(VoiceProcessRequest(audio_base64=AUDIO))).transcript


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("words", "logprob", "kept"),
    [
        ("Meluko.", -0.4, "మేలుకో"),
        ("Wake up.", -0.4, "Wake up."),
        ("Hello Pralaya.", -0.6, "Hello Pralaya."),
        ("My bank password is", -0.2, ""),
        ("Canal water is rising", -0.2, ""),
        ("Wake up.", -0.9, ""),  # Only a guess, such as from noise
        ("I told him to wake up early for school", -0.2, ""),
    ],
)
async def test_only_a_clear_wake_phrase_is_kept(
    monkeypatch: pytest.MonkeyPatch,
    no_internet: list[str],
    words: str,
    logprob: float,
    kept: str,
) -> None:
    _whisper_hears(monkeypatch, words, logprob)
    assert await _listen(asleep=True) == kept
    assert no_internet == []


@pytest.mark.asyncio
async def test_a_broken_local_model_never_falls_back_to_the_internet(
    monkeypatch: pytest.MonkeyPatch, no_internet: list[str]
) -> None:
    def broken(*_a: object) -> None:
        raise RuntimeError("no model")

    monkeypatch.setattr(LocalSTTAdapter, "_get_or_load_model", broken)
    monkeypatch.setattr(LocalSTTAdapter, "_prefer_cpu", False)
    assert await _listen(asleep=True) == ""
    assert no_internet == []


@pytest.mark.asyncio
async def test_awake_speech_still_uses_the_online_service(
    monkeypatch: pytest.MonkeyPatch, no_internet: list[str]
) -> None:
    _whisper_hears(monkeypatch, "Open overview")
    await _listen(asleep=False)
    assert no_internet and all("sarvam" in url for url in no_internet)


@pytest.mark.asyncio
async def test_a_sleeping_client_is_woken_locally(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def online(*_a: object) -> None:
        raise AssertionError("A sleeping recording was sent online")

    monkeypatch.setattr(SarvamSaarasSTTAdapter, "transcribe", online)
    headers = {
        "Authorization": f"Bearer {await login_as(client, 'field.operator', 'PralayaField!2026')}"
    }
    body = {"audio_base64": AUDIO, "coordinates": COORDS, "context": {"paused": True}}

    _whisper_hears(monkeypatch, "Flood water is rising near the bridge", -0.1)
    ignored = (await client.post("/api/v1/voice/assistant", headers=headers, json=body)).json()
    assert ignored["transcript"] == "" and ignored["speech"] == "" and ignored["context"]["paused"]

    _whisper_hears(monkeypatch, "Meluko.")
    woken = (await client.post("/api/v1/voice/assistant", headers=headers, json=body)).json()
    assert woken["control"] == "resume" and not woken["context"]["paused"]
