"""Thread-safe multi-key rotation with temporary cooldown on 429/auth failures."""

import time
from collections import deque
from threading import Lock


def mask_key(key: str) -> str:
    """Return a non-sensitive prefix/suffix mask for observability logs."""
    cleaned = key.strip()
    if len(cleaned) <= 10:
        return "***"
    return f"{cleaned[:6]}...{cleaned[-4:]}"


class KeyPoolRotator:
    """Round-robin API key rotator with automatic cooldown for rate-limited keys."""

    def __init__(self, keys: list[str], cooldown_seconds: float = 60.0) -> None:
        unique_keys = [k.strip() for k in dict.fromkeys(keys) if k.strip()]
        self._keys: deque[str] = deque(unique_keys)
        self._cooldown_seconds = cooldown_seconds
        self._cooldowns: dict[str, float] = {}
        self._lock = Lock()

    def __len__(self) -> int:
        return len(self._keys)

    def has_keys(self) -> bool:
        return len(self._keys) > 0

    def get_candidate_keys(self) -> list[str]:
        """Return active keys in rotated order, putting cooled-down keys last if needed."""
        now = time.monotonic()
        with self._lock:
            if not self._keys:
                return []
            ordered = list(self._keys)
            self._keys.rotate(-1)

        ready = [k for k in ordered if self._cooldowns.get(k, 0.0) <= now]
        cooling = [k for k in ordered if self._cooldowns.get(k, 0.0) > now]
        return ready + cooling

    def mark_cooldown(self, key: str, duration_seconds: float | None = None) -> None:
        dur = duration_seconds if duration_seconds is not None else self._cooldown_seconds
        with self._lock:
            self._cooldowns[key] = time.monotonic() + dur
