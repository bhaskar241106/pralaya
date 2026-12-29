# PRALAYA-X Desktop Voice-Only Agent

A standalone, zero-keyboard, hands-free desktop agent for laptops and workstations.

## Quick Launch (Windows)
1. Double-click `Start-PRALAYA-Voice-Agent.bat`
2. Speak naturally in Telugu, English, or Tenglish.
3. Say **"what is pending"**, then **"approve"** or **"reject"**, then **"confirm"**.
   Nothing is decided until you say "confirm".
4. Say **"help"**, **"latest incident"**, **"weather"**, **"pause"**, **"wake up"** or **"exit"**.

If the server is unreachable, reports are saved in `offline_reports/` and sent when it returns.

## CLI Verification Mode
Run a single-shot validation pass without microphone hardware:
```powershell
python pralaya_voice_agent.py --test-once "Flash flood near Benz Circle Vijayawada blocking ambulance route" --no-tts
```

## Environment Variables (Optional)
- `PRALAYA_SERVER_URL` (default `http://127.0.0.1:8010`)
- `OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`)
- `PRALAYA_HTTP_TIMEOUT` (default `60` seconds for workflow/LLM calls)
