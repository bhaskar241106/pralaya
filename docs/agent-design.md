# Agentic Swarm Design

## Orchestration Model

PRALAYA-X uses a supervised LangGraph `StateGraph` (`SwarmOrchestrator`) rather than autonomous, free-form agent loops.

### Graph Flow

```text
START -> triage_and_route -> run_specialists -> coordinate_and_propose -> END
```

1. **`triage_and_route` (Central Orchestrator)**
   - Reads the sanitized `Incident` and determines relevant specialist departments based on `hazard_type`, `severity`, `affected_people`, and multilingual keywords.
   - Emits typed `AgentTask` records.
2. **`run_specialists` (Departmental Agents)**
   - Executes selected specialists:
     - `WaterResourcesAgent`
     - `MunicipalAdministrationAgent`
     - `TransportAndRoadsAgent`
     - `HomeAndPublicSafetyAgent`
   - Each specialist reads only bounded spatial context via `AgentToolBoundary` and generates an `AgentFinding` (`information_tier = agent_analysis`) plus unverified `Evidence` references.
3. **`coordinate_and_propose` (Revenue and Coordination Layer)**
   - `RevenueCoordinationAgent` synthesizes specialist outputs, flags potential cascading impacts across departments, and creates `Approval` records with `decision = pending`.

## Guardrails

- Agents **never** mark findings as `verified_evidence`.
- Agents **never** dispatch teams, close roads, or broadcast official warnings.
- Every consequential recommendation enters a human approval gate.
