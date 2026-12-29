# Security and Trust Boundaries

## Five-Tier Information Separation

PRALAYA-X enforces strict separation between:
1. `citizen_reported` — Untrusted raw field or voice reports.
2. `external_information` — Telemetry, weather, or simulated infrastructure feeds.
3. `agent_analysis` — AI/agent synthesis (`AgentFinding`).
4. `verified_evidence` — Authoritatively verified observations.
5. `official_decision` — Human-signed `Approval` actions.

## Controls Implemented in Milestone 1

- **Authentication:** Signed JWT tokens (`PyJWT`) with `bcrypt`-hashed passwords.
- **RBAC & Department Permissions:** `Permission` enum matrix (`system_admin`, `district_collector`, `revenue_coordinator`, `department_officer`, `field_operator`, `auditor`).
- **Prompt Injection Defense:** Control-character stripping and injection pattern flagging in `sanitize_untrusted_text`.
- **Sensitive Data Minimization:** Indian mobile phone number redaction (`[REDACTED_PHONE]`) prior to persistence and logging.
- **Tool Boundaries:** Agents interact solely with `AgentToolBoundary` (no SQL sessions, shell execution, or outbound HTTP dispatch).
- **Rate Limiting:** Sliding-window per-client middleware (`RateLimitMiddleware`).
- **Secrets Management:** Environment variables via Pydantic `BaseSettings`; staging/production rejects default dev JWT secrets.
- **Auditability:** All login attempts, incident creations, swarm executions, voice calls, and approval decisions write `AuditEvent` records.
