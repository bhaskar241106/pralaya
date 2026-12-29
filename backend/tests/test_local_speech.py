"""Local speech recognition: only our languages, one recording at a time, honest certainty."""

import asyncio
import math
import time
from types import SimpleNamespace

import pytest

from app.config.settings import Settings
from app.schemas.enums import LanguageCode
from app.voice.commands import VoiceIntent, interpret_command
from app.voice.interfaces import AudioPayload
from app.voice.providers import HybridSTTProvider, LocalSTTAdapter, build_voice_providers

AUDIO = AudioPayload(raw_bytes=b"RIFF" + b"\x00" * 64)


class FakeWhisper:
    def __init__(self, language: str, chances: dict[str, float], text: str = "heard") -> None:
        self.language, self.chances, self.text = language, chances, text
        self.asked: list[str | None] = []
        self.active = self.most_active = 0

    def transcribe(self, _path: str, language: str | None = None, **options: object):
        assert options["vad_filter"] is True
        self.asked.append(language)

        def segments():
            self.active += 1
            self.most_active = max(self.most_active, self.active)
            time.sleep(0.02)
            self.active -= 1
            if self.text:
                yield SimpleNamespace(text=self.text, avg_logprob=-0.2)

        info = SimpleNamespace(
            language=language or self.language, all_language_probs=list(self.chances.items())
        )
        return segments(), info


def use(monkeypatch: pytest.MonkeyPatch, model: FakeWhisper) -> LocalSTTAdapter:
    monkeypatch.setattr(LocalSTTAdapter, "_get_or_load_model", lambda *_a: model)
    return LocalSTTAdapter("small")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("guess", "chances", "asked"),
    [
        ("ko", {"ko": 0.6, "en": 0.2, "te": 0.1}, [None, "en"]),
        ("ta", {"ta": 0.5, "te": 0.3, "en": 0.1}, [None, "te"]),
        ("en", {"en": 0.9}, [None]),
    ],
)
async def test_speech_is_only_heard_as_english_or_telugu(
    monkeypatch: pytest.MonkeyPatch, guess: str, chances: dict[str, float], asked: list[str | None]
) -> None:
    model = FakeWhisper(guess, chances)
    result = await use(monkeypatch, model).transcribe(AUDIO, LanguageCode.TELUGU_ENGLISH_MIXED)
    assert model.asked == asked
    assert result.confidence == pytest.approx(math.exp(-0.2))


@pytest.mark.asyncio
async def test_noise_without_a_voice_gives_no_words(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = use(monkeypatch, FakeWhisper("nn", {"nn": 0.4}, text=""))
    result = await adapter.transcribe(AUDIO, LanguageCode.TELUGU_ENGLISH_MIXED)
    assert result.transcript == ""


@pytest.mark.asyncio
async def test_recordings_are_taken_one_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    model = FakeWhisper("en", {"en": 1.0})
    adapter = use(monkeypatch, model)
    await asyncio.gather(*(adapter.transcribe(AUDIO, LanguageCode.ENGLISH) for _ in range(4)))
    assert model.most_active == 1


@pytest.mark.parametrize(
    ("heard", "intent"),
    [
        ("LatestIncident.", VoiceIntent.LATEST_INCIDENT),
        ("ShowRoutes", VoiceIntent.SHOW_ROUTES),
        ("NearestHospital.", VoiceIntent.NEARBY_HELP),
        ("DoNotApprove", VoiceIntent.CANCEL),
    ],
)
def test_words_joined_by_speech_to_text_are_understood(heard: str, intent: VoiceIntent) -> None:
    assert interpret_command(heard) == intent


@pytest.mark.parametrize("heard", ["మేలుకో", "Melko.", "Meluko", "wake up"])
def test_wake_word_works_however_it_is_written(heard: str) -> None:
    assert interpret_command(heard) == VoiceIntent.RESUME


@pytest.mark.asyncio
async def test_local_only_listening_accepts_text_and_never_goes_online() -> None:
    settings = Settings(
        voice_stt_provider="local", voice_tts_provider="local", sarvam_api_keys="unused-key"
    )
    _, _, stt, tts = build_voice_providers(settings)
    assert isinstance(stt, HybridSTTProvider) and stt.sarvam is None
    typed = await stt.transcribe(
        AudioPayload(raw_bytes=b"SIM_SPEECH:Flood in Vijayawada"), LanguageCode.ENGLISH
    )
    assert typed.transcript == "Flood in Vijayawada"
    assert (await tts.synthesize("Saved.", LanguageCode.ENGLISH)).is_mock


def test_damaged_sound_does_not_turn_off_the_graphics_card(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(LocalSTTAdapter, "_prefer_cpu", False)

    def unreadable(*_args: object) -> tuple[str, float]:
        raise ValueError("Invalid data found when processing input")

    with pytest.raises(ValueError):
        LocalSTTAdapter()._on_best_device(b"not sound", unreadable)
    assert LocalSTTAdapter._prefer_cpu is False
