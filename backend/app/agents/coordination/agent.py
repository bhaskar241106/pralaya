"""Revenue and Coordination Layer for cross-departmental synthesis."""

from app.schemas.agent import AgentFinding, RecommendedAction
from app.schemas.approval import Approval
from app.schemas.enums import (
    AgentRole,
    ApprovalActionType,
    ApprovalDecision,
    Department,
    FindingType,
    InformationTier,
)
from app.schemas.incident import Incident
from app.services.assessment import LEAD_DEPARTMENT


class RevenueCoordinationAgent:
    """Consolidates specialist findings into a district-level operational picture."""

    agent_role = AgentRole.COORDINATION

    def consolidate(
        self,
        incident: Incident,
        findings: list[AgentFinding],
        *,
        requested_by: str,
    ) -> tuple[AgentFinding, str, list[Approval]]:
        involved_agents = [f.agent_id.value for f in findings]
        # The security check only proves the report was not altered, so it is not evidence.
        scored = [f.confidence for f in findings if f.agent_id != AgentRole.SECURITY]
        avg_conf = round(sum(scored) / len(scored), 2) if scored else 0.0
        hazard = incident.hazard_type.value.replace("_", " ")
        # The team responsible for this hazard first, then whoever has the most evidence
        lead = LEAD_DEPARTMENT.get(incident.hazard_type)
        with_actions = sorted(
            (f for f in findings if f.recommended_actions),
            key=lambda f: (f.recommended_actions[0].target_department != lead, -f.confidence),
        )
        teams = ", ".join(
            f.recommended_actions[0].target_department.value.replace("_", " ")
            for f in with_actions[:3]
        )
        joint_action = (
            f"joint field check of the {hazard} at {incident.reported_location}"
            + (f" by {teams}" if teams else "")
        )

        cascading_notes = (
            "Potential cascading risk across water drainage, road accessibility, "
            "and emergency response corridors."
            if len(findings) >= 2
            else "Single-department preliminary analysis completed."
        )

        summary = (
            f"[SIMULATED COORDINATION PICTURE] Incident at {incident.reported_location} "
            f"({incident.hazard_type.value}, severity={incident.severity.value}). "
            f"Departments consulted: {', '.join(involved_agents) or 'none'}. "
            f"{cascading_notes} All findings remain unverified until official human review."
        )

        evidence_refs = [ref for f in findings for ref in f.evidence_references]
        consolidated_finding = AgentFinding(
            incident_id=incident.incident_id,
            agent_id=self.agent_role,
            finding_type=FindingType.COORDINATION_SUMMARY,
            finding_summary=summary,
            evidence_references=evidence_refs,
            confidence=avg_conf,
            uncertainty=(
                "Consolidated from simulated/preliminary specialist reports; "
                "no official action has been executed."
            ),
            information_tier=InformationTier.AGENT_ANALYSIS,
            is_simulated=any(f.is_simulated for f in findings) if findings else True,
            recommended_actions=[
                RecommendedAction(
                    action_type=ApprovalActionType.INTER_DEPARTMENT_COORDINATION,
                    summary=f"Start a {joint_action}"[:1000],
                    target_department=Department.REVENUE_AND_COORDINATION,
                    requires_human_approval=True,
                )
            ],
        )

        # Every consequential action enters PENDING human approval; never auto-executed
        approvals: list[Approval] = [
            Approval(
                incident_id=incident.incident_id,
                action_type=ApprovalActionType.INTER_DEPARTMENT_COORDINATION,
                action_summary=f"Approve a {joint_action}"[:1000],
                requested_by=requested_by,
                decision=ApprovalDecision.PENDING,
            )
        ]

        for f in with_actions[:2]:
            for rec in f.recommended_actions[:1]:
                approvals.append(
                    Approval(
                        incident_id=incident.incident_id,
                        action_type=rec.action_type,
                        action_summary=rec.summary,
                        requested_by=f.agent_id.value,
                        decision=ApprovalDecision.PENDING,
                    )
                )

        return consolidated_finding, summary, approvals
