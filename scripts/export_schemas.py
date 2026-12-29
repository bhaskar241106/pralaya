"""Export Pydantic v2 data contract JSON schemas to shared/contracts/."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.schemas import AgentFinding, AgentTask, Approval, AuditEvent, Evidence, Incident  # noqa: E402


def main() -> None:
    out_dir = ROOT / "shared" / "contracts"
    out_dir.mkdir(parents=True, exist_ok=True)
    models = {
        "incident.schema.json": Incident,
        "agent_task.schema.json": AgentTask,
        "agent_finding.schema.json": AgentFinding,
        "evidence.schema.json": Evidence,
        "approval.schema.json": Approval,
        "audit_event.schema.json": AuditEvent,
    }
    for filename, model in models.items():
        (out_dir / filename).write_text(
            json.dumps(model.model_json_schema(), indent=2),
            encoding="utf-8",
        )
    print(f"Exported {len(models)} JSON schemas to {out_dir}")


if __name__ == "__main__":
    main()
