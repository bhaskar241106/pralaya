"""Adaptive health-scored key pool with exponential backoff, Retry-After, and circuit breaker."""

import time
from collections import deque
from dataclasses import dataclass
from threading import Lock


def mask_key(key: str) -> str:
    """Return a non-sensitive prefix/suffix mask for observability logs."""
    cleaned = key.strip()
    if len(cleaned) <= 10:
        return "***"
    return f"{cleaned[:6]}...{cleaned[-4:]}"


@dataclass
class KeyStats:
    successes: int = 0
    failures: int = 0
    consecutive_failures: int = 0
    last_status: str = "ready"
    ewma_latency_ms: float = 0.0
    cooldown_until: float = 0.0


class AdaptiveKeyPool:
    """Thread-safe adaptive round-robin pool with health scoring and circuit-breaker fast-fail."""

    def __init__(
        self,
        keys: list[str],
        *,
        base_cooldown_seconds: float = 30.0,
        auth_cooldown_seconds: float = 600.0,
        cooldown_seconds: float | None = None,
    ) -> None:
        unique_keys = [k.strip() for k in dict.fromkeys(keys) if k.strip()]
        self._keys: deque[str] = deque(unique_keys)
        self._base_cooldown = (
            cooldown_seconds if cooldown_seconds is not None else base_cooldown_seconds
        )
        self._auth_cooldown = auth_cooldown_seconds
        self._stats: dict[str, KeyStats] = {k: KeyStats() for k in unique_keys}
        self._model_rests_until: dict[tuple[str, str], float] = {}
        self._lock = Lock()

    def __len__(self) -> int:
        return len(self._keys)

    def has_keys(self) -> bool:
        return len(self._keys) > 0

    def has_ready_keys(self) -> bool:
        now = time.monotonic()
        with self._lock:
            return any(self._stats[k].cooldown_until <= now for k in self._keys)

    @property
    def circuit_open(self) -> bool:
        """True when keys exist but all are currently in cooldown/exhausted."""
        return self.has_keys() and not self.has_ready_keys()

    def get_candidate_keys(self, *, include_cooling: bool = False) -> list[str]:
        """Return healthy keys rotated and ordered by health score + EWMA latency."""
        now = time.monotonic()
        with self._lock:
            if not self._keys:
                return []
            rotated = list(self._keys)
            self._keys.rotate(-1)

            ready = [k for k in rotated if self._stats[k].cooldown_until <= now]
            # Sort ready keys by consecutive_failures ascending, then EWMA latency ascending
            ready.sort(
                key=lambda k: (
                    self._stats[k].consecutive_failures,
                    self._stats[k].ewma_latency_ms,
                )
            )
            if not include_cooling:
                return ready
            cooling = [k for k in rotated if self._stats[k].cooldown_until > now]
            cooling.sort(key=lambda k: self._stats[k].cooldown_until)
            return ready + cooling

    def rest_model(self, key: str, model: str, retry_after_seconds: float | None) -> None:
        """One model of a key is over its limit; the key's other models still work."""
        rest = min(retry_after_seconds or self._base_cooldown, 600.0)
        with self._lock:
            self._model_rests_until[(key, model)] = time.monotonic() + rest

    def model_resting(self, key: str, model: str) -> bool:
        with self._lock:
            return self._model_rests_until.get((key, model), 0.0) > time.monotonic()

    def record_success(self, key: str, latency_ms: float) -> None:
        with self._lock:
            st = self._stats.setdefault(key, KeyStats())
            st.successes += 1
            st.consecutive_failures = 0
            st.last_status = "healthy"
            st.cooldown_until = 0.0
            st.ewma_latency_ms = (
                latency_ms
                if st.ewma_latency_ms == 0.0
                else round(0.7 * st.ewma_latency_ms + 0.3 * latency_ms, 1)
            )

    def record_failure(
        self,
        key: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
        reason: str | None = None,
    ) -> float:
        """Put a key in exponential or auth/billing cooldown and return cooldown seconds."""
        with self._lock:
            st = self._stats.setdefault(key, KeyStats())
            st.failures += 1
            st.consecutive_failures += 1

            if status_code in {401, 402, 403}:
                cooldown = self._auth_cooldown
                st.last_status = f"http_{status_code}"
            elif retry_after_seconds is not None and retry_after_seconds > 0:
                cooldown = min(retry_after_seconds, 600.0)
                st.last_status = f"http_{status_code or 429}"
            else:
                # Exponential backoff: 30s, 60s, 120s, 240s capped at 300s
                exponent = min(st.consecutive_failures - 1, 3)
                cooldown = min(self._base_cooldown * (2**exponent), 300.0)
                st.last_status = (
                    f"http_{status_code}" if status_code else (reason or "transient_error")
                )

            st.cooldown_until = time.monotonic() + cooldown
            return cooldown

    def mark_cooldown(self, key: str, duration_seconds: float | None = None) -> None:
        """Explicit cooldown helper (backwards compatible)."""
        with self._lock:
            st = self._stats.setdefault(key, KeyStats())
            dur = duration_seconds if duration_seconds is not None else self._base_cooldown
            st.failures += 1
            st.consecutive_failures += 1
            st.last_status = "cooldown"
            st.cooldown_until = time.monotonic() + dur

    def snapshot(self) -> dict:
        """Return safe masked telemetry for all keys in the pool."""
        now = time.monotonic()
        with self._lock:
            items = []
            ready_count = 0
            for key in self._keys:
                st = self._stats[key]
                rem = max(0.0, round(st.cooldown_until - now, 1))
                is_ready = rem == 0.0
                if is_ready:
                    ready_count += 1
                items.append(
                    {
                        "key_mask": mask_key(key),
                        "state": "ready" if is_ready else "cooldown",
                        "last_status": st.last_status,
                        "successes": st.successes,
                        "failures": st.failures,
                        "ewma_latency_ms": st.ewma_latency_ms,
                        "cooldown_remaining_sec": rem,
                    }
                )
            return {
                "total_keys": len(self._keys),
                "ready_keys": ready_count,
                "circuit_open": len(self._keys) > 0 and ready_count == 0,
                "keys": items,
            }


# Backwards-compatible alias
KeyPoolRotator = AdaptiveKeyPool
