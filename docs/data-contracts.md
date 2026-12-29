# Foundation Data Contracts

All core domain contracts live in `backend/app/schemas/` using Pydantic v2 with `extra="forbid"`, UUIDv4 identifiers, UTC timestamps, and explicit domain enums.

## Core Entities

- **`Incident`**: Citizen or operator hazard report (`information_tier = citizen_reported`).
- **`AgentTask`**: Departmental assignment created by the Central Orchestrator.
- **`AgentFinding`**: Structured specialist output (`information_tier = agent_analysis`). Validator explicitly rejects `verified_evidence`.
- **`Evidence`**: Traceable observation (`source_type`, `reliability`, `verification_status`). Validator prevents simulated or agent-analysis items from being marked `verified`.
- **`Approval`**: Human-in-the-loop decision gate (`pending`, `approved`, `rejected`, `deferred`) with `requested_by`, `reviewed_by`, and `decision_reason`.
- **`AuditEvent`**: Immutable governance log for authentication, incident creation, swarm runs, and approvals.

Run `python scripts/export_schemas.py` from `backend/` to export JSON Schema definitions into `shared/contracts/`.
