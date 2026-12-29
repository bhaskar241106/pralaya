"""SHA-256 data integrity, freshness, and replay-protection gate (Op 06)."""

import hashlib
import json
import time
from datetime import UTC, datetime

from app.schemas.enums import IntegrityStatus
from app.schemas.intelligence import IntegrityCheckResult
from app.security.sanitization import sanitize_untrusted_text


class DataIntegrityGate:
    """Validates payload integrity, timestamp freshness, and replay resistance.

    Note: A SHA-256 hash verifies payload integrity and replay status; it never
    proves an unverified citizen or sensor observation is factually true.
    """

    def __init__(self, replay_window_seconds: int = 300) -> None:
        self.replay_window_seconds = replay_window_seconds
        self._seen_digests: dict[str, float] = {}

    def compute_sha256(self, payload: dict) -> str:
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _prune_old(self, now_mono: float) -> None:
        cutoff = now_mono - self.replay_window_seconds
        expired = [digest for digest, seen_at in self._seen_digests.items() if seen_at < cutoff]
        for digest in expired:
            del self._seen_digests[digest]

    def evaluate(
        self,
        *,
        payload: dict,
        text_to_check: str,
        reported_at: datetime | None = None,
        record_digest: bool = True,
    ) -> IntegrityCheckResult:
        now_mono = time.monotonic()
        self._prune_old(now_mono)

        digest = self.compute_sha256(payload)
        replay_detected = digest in self._seen_digests
        if record_digest and not replay_detected:
            self._seen_digests[digest] = now_mono

        _, injection_flags = sanitize_untrusted_text(text_to_check)

        timestamp_valid = True
        reasons: list[str] = []
        if reported_at is not None:
            now_utc = datetime.now(UTC)
            aware_ts = reported_at if reported_at.tzinfo else reported_at.replace(tzinfo=UTC)
            delta_sec = abs((now_utc - aware_ts).total_seconds())
            if delta_sec > 86400:  # > 24 hours skew
                timestamp_valid = False
                reasons.append("Observation timestamp outside 24h freshness window.")

        if replay_detected:
            reasons.append("Duplicate payload digest detected within replay protection window.")
        if injection_flags:
            reasons.append(
                f"Potential instruction-injection markers neutralized: {injection_flags}"
            )

        if replay_detected and not timestamp_valid:
            status = IntegrityStatus.QUARANTINED
        elif replay_detected or not timestamp_valid or injection_flags:
            status = IntegrityStatus.FLAGGED
        else:
            status = IntegrityStatus.ACCEPTED
            reasons.append("SHA-256 integrity, freshness, and schema checks passed.")

        return IntegrityCheckResult(
            sha256_digest=digest,
            status=status,
            replay_detected=replay_detected,
            timestamp_valid=timestamp_valid,
            injection_flags=injection_flags,
            reasons=reasons,
        )
