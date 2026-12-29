"""Provider-independent interfaces for the PRALAYA-X voice processing pipeline."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.schemas.enums import LanguageCode


@dataclass(frozen=True)
class AudioPayload:
    """Validated audio buffer metadata and bytes."""

    raw_bytes: bytes
    sample_rate_hz: int = 16000
    channels: int = 1
    format: str = "pcm16"


@dataclass(frozen=True)
class NoiseProcessingResult:
    cleaned_audio: AudioPayload
    noise_reduced: bool
    estimated_snr_db: float
    provider_name: str
    disclaimer: str = (
        "Noise reduction attenuates stationary noise but cannot eliminate all background sounds."
    )


@dataclass(frozen=True)
class VADResult:
    speech_detected: bool
    confidence: float
    speech_duration_ms: int
    provider_name: str


@dataclass(frozen=True)
class STTResult:
    transcript: str
    confidence: float
    detected_language: LanguageCode
    provider_name: str
    is_mock: bool = False


@dataclass(frozen=True)
class TTSResult:
    audio_bytes: bytes
    content_type: str
    language: LanguageCode
    provider_name: str
    is_mock: bool = False


class NoiseProcessorProvider(ABC):
    provider_name: str

    @abstractmethod
    async def process(self, audio: AudioPayload) -> NoiseProcessingResult:
        """Apply noise suppression and audio normalization."""


class VADProvider(ABC):
    provider_name: str

    @abstractmethod
    async def detect_speech(self, audio: AudioPayload) -> VADResult:
        """Detect speech segments in audio."""


class STTProvider(ABC):
    provider_name: str

    @abstractmethod
    async def transcribe(
        self, audio: AudioPayload, language_hint: LanguageCode
    ) -> STTResult:
        """Transcribe speech to text."""


class TTSProvider(ABC):
    provider_name: str

    @abstractmethod
    async def synthesize(self, text: str, language: LanguageCode) -> TTSResult:
        """Synthesize text into speech audio."""
