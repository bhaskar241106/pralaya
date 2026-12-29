"""Tests for SHA-256 integrity gate, spatial intersection, BFS cascades, Dijkstra & planner."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from app.geospatial.dependency_graph import traverse_dependency_cascades
from app.geospatial.routing import compute_alternative_routes
from app.geospatial.spatial import compute_spatial_intersection
from app.schemas.common import GeoPoint
from app.schemas.enums import (
    HazardType,
    IncidentSource,
    IntegrityStatus,
    LanguageCode,
    SeverityLevel,
)
from app.schemas.incident import Incident
from app.security.integrity import DataIntegrityGate
from app.services.planner import build_and_validate_scenarios
from app.services.weather_provider import fetch_weather_context
from tests.conftest import login_as


def test_data_integrity_gate_sha256_replay_and_quarantine() -> None:
    gate = DataIntegrityGate(replay_window_seconds=60)
    payload = {"location": "Benz Circle", "water_level": 4.2}

    first = gate.evaluate(payload=payload, text_to_check="Canal rising near Benz Circle")
    assert first.status == IntegrityStatus.ACCEPTED
    assert first.replay_detected is False
    assert len(first.sha256_digest) == 64

    replay = gate.evaluate(payload=payload, text_to_check="Canal rising near Benz Circle")
    assert replay.status == IntegrityStatus.FLAGGED
    assert replay.replay_detected is True

    stale_time = datetime.now(UTC) - timedelta(hours=48)
    stale_replay = gate.evaluate(
        payload=payload,
        text_to_check="Canal rising near Benz Circle",
        reported_at=stale_time,
    )
    assert stale_replay.status == IntegrityStatus.QUARANTINED
    assert stale_replay.timestamp_valid is False


def test_spatial_intersection_bfs_cascade_dijkstra_and_planner() -> None:
    coords = GeoPoint(latitude=16.5062, longitude=80.6480, district="NTR / Krishna")
    buffer_km, footprint, exposed = compute_spatial_intersection(
        coords, severity=SeverityLevel.HIGH
    )
    assert buffer_km == 5.5
    assert footprint["type"] == "Feature"
    assert any(a.within_hazard_buffer for a in exposed)

    cascades = traverse_dependency_cascades(exposed)
    assert len(cascades) >= 1
    assert any(c.hop_count >= 1 for c in cascades)

    routes, disrupted = compute_alternative_routes(exposed)
    assert len(routes) == 2
    assert len(disrupted) >= 1
    assert any(r.is_passable and len(r.coordinates) >= 2 for r in routes)

    incident = Incident(
        hazard_type=HazardType.MULTI_HAZARD,
        description="Flooding near Benz Circle affecting hospital access",
        reported_location="Benz Circle, Vijayawada",
        coordinates=coords,
        language=LanguageCode.ENGLISH,
        source=IncidentSource.CITIZEN_VOICE,
        severity=SeverityLevel.HIGH,
        confidence=0.88,
        affected_people=150,
    )
    scenarios = build_and_validate_scenarios(
        incident=incident,
        exposed_assets=exposed,
        cascades=cascades,
        routes=routes,
    )
    assert len(scenarios) == 3
    assert scenarios[0].rank == 1
    assert all(opt.requires_human_approval for opt in scenarios)


@pytest.mark.asyncio
async def test_voice_auto_workflow_and_tts_synthesis(client: AsyncClient) -> None:
    token = await login_as(client, "collector.ntr", "PralayaDev!2026")
    auto_res = await client.post(
        "/api/v1/voice/auto-workflow",
        json={
            "sample_transcript": (
                "మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది. "
                "దగ్గరలోని రోడ్డు కూడా నీటితో నిండుతోంది."
            ),
            "reported_location": "Bandar Canal Corridor, Vijayawada",
            "coordinates": {
                "latitude": 16.5062,
                "longitude": 80.6480,
                "district": "NTR / Krishna",
                "mandal": "Vijayawada Central",
            },
            "language_hint": "te-IN",
            "consent_to_retain_audio": False,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert auto_res.status_code == 201, auto_res.text
    body = auto_res.json()
    intel = body["intelligence"]
    assert intel is not None
    assert intel["integrity"]["status"] == "accepted"
    assert len(intel["exposed_assets"]) >= 1
    assert len(intel["cascade_paths"]) >= 1
    assert len(intel["alternative_routes"]) >= 1
    assert len(intel["scenario_options"]) >= 2
    assert intel["evaluation_metrics"]["capabilities_activated"] >= 6

    tts_res = await client.post(
        "/api/v1/voice/synthesize",
        json={"text": intel["spoken_briefing_text"], "language": "te-IN"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert tts_res.status_code == 200, tts_res.text
    assert tts_res.json()["audio_base64"]

    # Evidence verification blocks marking simulated evidence as VERIFIED, allows CORROBORATING
    ev_id = body["evidence"][0]["evidence_id"]
    bad_verify = await client.post(
        f"/api/v1/evidence/{ev_id}/verify",
        json={"verification_status": "verified", "note": "Attempted override"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert bad_verify.status_code == 409

    ok_verify = await client.post(
        f"/api/v1/evidence/{ev_id}/verify",
        json={"verification_status": "corroborating", "note": "Officer noted field alignment"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert ok_verify.status_code == 200
    assert ok_verify.json()["verification_status"] == "corroborating"


@pytest.mark.asyncio
async def test_visakhapatnam_cascade_and_weather_fallback() -> None:
    from app.config.settings import Settings

    vizag = GeoPoint(latitude=17.7105, longitude=83.3168, district="Visakhapatnam")
    weather = await fetch_weather_context(vizag, settings=Settings(enable_live_weather=False))
    assert weather.is_simulated is True

    _, _, exposed = compute_spatial_intersection(vizag, severity=SeverityLevel.HIGH)
    assert any("vizag" in a.asset_id for a in exposed)
    cascades = traverse_dependency_cascades(exposed)
    assert any("vizag" in c.trigger_asset_id for c in cascades)
    routes, _ = compute_alternative_routes(exposed)
    assert routes[0].route_id == "route-vzg-kgh"
    assert routes[0].is_passable is True


@pytest.mark.asyncio
async def test_dynamic_place_extraction_and_public_telemetry(client: AsyncClient) -> None:
    from app.services.live_feeds import extract_place_from_transcript

    assert extract_place_from_transcript("గుంటూరు ప్రాంతంలో కాలువ నీరు పెరుగుతోంది") == "Guntur"
    assert extract_place_from_transcript("Flooding in Mangalagiri bypass") == "Mangalagiri"
    vizag_hit = extract_place_from_transcript("Flooding near Visakhapatnam Beach Road")
    assert vizag_hit == "Visakhapatnam"

    pub_res = await client.get("/api/v1/feeds/public?lat=17.6868&lon=83.2185")
    assert pub_res.status_code == 200
    body = pub_res.json()
    assert body["sector"]["latitude"] == 17.6868
    assert body["sector"]["longitude"] == 83.2185
    assert "temperature_c" in body["point_weather"]
    assert "river_discharge_m3s" in body["point_weather"]

    # Live OSM assets in another city (e.g., Guntur) must not pull hardcoded Vijayawada roads
    from app.schemas.intelligence import ExposedAsset

    guntur_osm = [
        ExposedAsset(
            asset_id="osm-node-9991",
            name="Guntur General Hospital [OSM Live]",
            asset_type="hospital",
            department="health_intelligence",
            district="Guntur",
            latitude=16.3067,
            longitude=80.4365,
            distance_km=0.5,
            within_hazard_buffer=True,
            is_simulated=False,
        )
    ]
    guntur_routes, _ = compute_alternative_routes(guntur_osm)
    assert guntur_routes == []
