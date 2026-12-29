"""Integration tests for auth, RBAC, LangGraph orchestrator, workflow, and human approval."""

import pytest
from httpx import AsyncClient

from tests.conftest import login_as


@pytest.mark.asyncio
async def test_health_endpoint(client: AsyncClient) -> None:
    res = await client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["service"] == "PRALAYA-X"
    assert body["database"]["connected"] is True
    assert body["providers"]["ai"] == "mock"


@pytest.mark.asyncio
async def test_minimal_demonstrable_workflow_and_human_approval(client: AsyncClient) -> None:
    collector_token = await login_as(client, "collector.ntr", "PralayaDev!2026")
    field_token = await login_as(client, "field.operator", "PralayaField!2026")

    # Field operator cannot execute approval decisions (RBAC check)
    payload = {
        "hazard_type": "multi_hazard",
        "description": (
            "మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది. "
            "దగ్గరలోని రోడ్డు కూడా నీటితో నిండుతోంది. Contact 9876543210."
        ),
        "reported_location": "Bandar Canal Road near Benz Circle, Vijayawada",
        "coordinates": {
            "latitude": 16.5062,
            "longitude": 80.6480,
            "district": "NTR / Krishna",
            "mandal": "Vijayawada Central",
        },
        "language": "te-IN",
        "source": "citizen_voice",
        "severity": "high",
        "confidence": 0.86,
        "affected_people": 240,
    }

    # Field operator lacks WORKFLOW_EXECUTE permission
    forbidden_res = await client.post(
        "/api/v1/incidents/workflow",
        json=payload,
        headers={"Authorization": f"Bearer {field_token}"},
    )
    assert forbidden_res.status_code == 403

    # Collector executes full workflow: validate -> store -> orchestrate -> specialist findings
    wf_res = await client.post(
        "/api/v1/incidents/workflow",
        json=payload,
        headers={"Authorization": f"Bearer {collector_token}"},
    )
    assert wf_res.status_code == 201, wf_res.text
    wf = wf_res.json()

    assert wf["is_simulated_workflow"] is True
    assert wf["status"] == "awaiting_approval"
    assert "[REDACTED_PHONE]" in wf["incident"]["description"]
    assert "9876543210" not in wf["incident"]["description"]
    assert len(wf["tasks"]) >= 3
    assert len(wf["findings"]) >= 4
    assert all(f["information_tier"] == "agent_analysis" for f in wf["findings"])
    assert all(e["verification_status"] == "unverified" for e in wf["evidence"])
    assert len(wf["approvals"]) >= 1
    assert all(a["decision"] == "pending" for a in wf["approvals"])

    # Human official approves one pending coordination proposal
    approval_id = wf["approvals"][0]["approval_id"]
    dec_res = await client.post(
        f"/api/v1/approvals/{approval_id}/decision",
        json={
            "decision": "approved",
            "decision_reason": (
                "Verified with local mandal revenue officer; place teams on standby."
            ),
        },
        headers={"Authorization": f"Bearer {collector_token}"},
    )
    assert dec_res.status_code == 200, dec_res.text
    assert dec_res.json()["decision"] == "approved"
    assert dec_res.json()["reviewed_by"] == "collector.ntr"

    # GeoJSON endpoint exports the stored incident
    geo_res = await client.get(
        "/api/v1/incidents/geojson",
        headers={"Authorization": f"Bearer {collector_token}"},
    )
    assert geo_res.status_code == 200
    geojson = geo_res.json()
    assert geojson["type"] == "FeatureCollection"
    assert len(geojson["features"]) == 1

    # Audit log captures creation, swarm execution, and approval decision
    audit_res = await client.get(
        "/api/v1/audit",
        headers={"Authorization": f"Bearer {collector_token}"},
    )
    assert audit_res.status_code == 200
    actions = {ev["action"] for ev in audit_res.json()}
    assert {"incident.created", "swarm.workflow_completed", "approval.approved"}.issubset(actions)
