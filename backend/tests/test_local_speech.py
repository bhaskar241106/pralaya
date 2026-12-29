"""Local speech recognition: only our languages, one recording at a time, honest certainty."""

import asyncio
import math
import time
from types import SimpleNamespace

import pytest

from app.schemas.enums import LanguageCode
from app.voice.interfaces import AudioPayload
from app.voice.providers import LocalSTTAdapter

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
