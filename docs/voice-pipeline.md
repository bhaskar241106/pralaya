# Voice Pipeline Architecture

## Processing Sequence

```text
Audio Input
  -> Audio Validation (base64/buffer validation)
  -> Noise Processing (NoiseProcessorProvider)
  -> Voice Activity Detection (VADProvider)
  -> Speech-to-Text (STTProvider)
  -> Transcript Validation & Sanitization
  -> Language Identification (te-IN / en-IN / te-en-mixed)
  -> Incident Extraction
  -> Structured Incident (citizen_reported)
```

## Provider Independence

All speech components sit behind abstract classes in `backend/app/voice/interfaces.py`:
- `NoiseProcessorProvider`: Mock (Milestone 1), RNNoise / WebRTC Audio Processing targets (Milestone 2).
- `VADProvider`: Mock Silero-compatible (Milestone 1), Silero VAD ONNX/Torch (Milestone 2).
- `STTProvider`: Mock Multilingual (Milestone 1), Sarvam Saaras / Local Whisper (Milestone 2).
- `TTSProvider`: Mock (Milestone 1), Sarvam Bulbul / Local TTS (Milestone 2).

## Privacy & Limitations

- Audio retention requires **both** `AUDIO_RETENTION_ENABLED=true` and explicit `consent_to_retain_audio=true`.
- Low STT confidence (`< 0.65`) sets `low_confidence_warning=true` so operators know to verify transcripts manually.
- Noise reduction attenuates stationary noise and does not claim to eliminate all emergency background sounds.
