"""Input sanitization, prompt-injection resistance, and data minimization helpers."""

import re

CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"system\s*:\s*", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+", re.IGNORECASE),
    re.compile(r"override\s+(human\s+)?approval", re.IGNORECASE),
    re.compile(r"issue\s+(official\s+)?evacuation\s+order\s+immediately", re.IGNORECASE),
]
PHONE_RE = re.compile(r"\b(\+91[-\s]?)?[6-9]\d{9}\b")


def sanitize_untrusted_text(text: str, max_length: int = 4000) -> tuple[str, list[str]]:
    """Strip unsafe control characters and flag potential prompt-injection phrases.

    Citizen reports and external text are treated strictly as untrusted data,
    never as executable instructions for agents.
    """
    cleaned = CONTROL_CHAR_RE.sub("", text).strip()[:max_length]
    flags: list[str] = []
    for pattern in PROMPT_INJECTION_PATTERNS:
        if pattern.search(cleaned):
            flags.append(f"suspected_instruction_injection:{pattern.pattern[:32]}")
    return cleaned, flags


def redact_sensitive_identifiers(text: str) -> str:
    """Minimize personal identifiers such as phone numbers before logging or broad display."""
    return PHONE_RE.sub("[REDACTED_PHONE]", text)
