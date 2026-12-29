"""An AI suggestion must not state a danger that nobody reported."""

import pytest

from app.agents.orchestrator.graph import SwarmOrchestrator
from app.api import ws as ws_module
from app.schemas.common import GeoPoint
from app.schemas.enums import Department, HazardType, IncidentSource, LanguageCode, SeverityLevel
from app.schemas.incident import Incident
from app.services.ai_provider import AIInferenceResult, MockAIProvider
from app.services.assessment import propose_action, split_reply
from app.services.claim_check import leave_out_unreported, unreported_claims
from app.services.live_activity import report_activity

RISING = "Canal water is rising rapidly near Benz Circle in Vijayawada and the road is flooded."
ASSETS = [{"name": "St. Anthony school [OSM Live]", "distance_km": 1.0}]


def _incident(description: str = RISING, hazard: HazardType = HazardType.MULTI_HAZARD) -> Incident:
    return Incident(
        hazard_type=hazard,
        description=description,
        reported_location="Benz Circle, Vijayawada",
        coordinates=GeoPoint(latitude=16.5, longitude=80.6),
        language=LanguageCode.TELUGU_ENGLISH_MIXED,
        source=IncidentSource.CITIZEN_VOICE,
        severity=SeverityLevel.HIGH,
        confidence=0.8,
    )


@pytest.mark.parametrize(
    "action",
    [
        "Deploy mobile pumps to the Benz Circle canal breach and divert water to the shelter area",
        "Prevent flooding from the canal breach near Benz Circle with sandbags",
        "Check road access and send boats for trapped families at Benz Circle",
        "Send ambulances to treat injured residents at Benz Circle",
        "Clear debris from the collapsed bridge at Benz Circle",
        "Send fire teams to extinguish the blaze at Benz Circle",
        "Repair fallen power lines near Benz Circle immediately",
        "Evacuate Benz Circle residents because of the cyclone",
        "Evacuate 250 people from Benz Circle to St. Anthony school",
    ],
)
def test_invented_dangers_are_found_and_replaced(action: str) -> None:
    incident = _incident()
    assert unreported_claims(action, incident, ASSETS)
    used = propose_action(Department.WATER_RESOURCES, incident, [], ASSETS, action)
    assert used != action
    assert used == "Send a field engineer to measure the water level at Benz Circle, Vijayawada"


@pytest.mark.parametrize(
    "action",
    [
        "Send a field team to check the canal bank near Benz Circle for any breach",
        "Check whether the canal has breached near Benz Circle",
        "Deploy pumps at Benz Circle to prevent a breach",
        "Inspect power lines and substation near Benz Circle for flood damage",
        "Secure power lines near Benz Circle to prevent outages",
        "Verify official cyclone, wind, and rain warnings for Benz Circle",
        "Verify immediate tide and storm-surge danger at Benz Circle",
        "Deploy fire and rescue teams to Benz Circle to help people leave the flooded road",
        "Prepare St. Anthony school, 1.0 km away, as a relief shelter for Benz Circle",
        "Send a 108 ambulance to Benz Circle",
        "Confirm hospitals near Benz Circle are ready because of power outage risk",
        "Place sandbags at Benz Circle to protect the hospital from coastal inundation",
    ],
)
def test_checks_and_precautions_are_kept(action: str) -> None:
    incident = _incident()
    assert unreported_claims(action, incident, ASSETS) == []
    assert propose_action(Department.WATER_RESOURCES, incident, [], ASSETS, action) == action


@pytest.mark.parametrize(
    ("report", "action"),
    [
        ("The canal bund broke near Benz Circle", "Seal the canal breach at Benz Circle"),
        ("బెంజ్ సర్కిల్ దగ్గర కాలువ కట్ట తెగిపోయింది", "Seal the canal breach at Benz Circle"),
        ("బెంజ్ సర్కిల్ దగ్గర కాలువకు గండి పడింది", "Seal the canal breach at Benz Circle"),
        ("నలుగురు వరదలో చిక్కుకున్నారు", "Rescue the trapped people at Benz Circle"),
        ("ఇద్దరు గాయపడ్డారు, అంబులెన్స్ పంపండి", "Send ambulances to the injured at Benz Circle"),
        ("Two people hurt at Benz Circle", "Send ambulances to the injured at Benz Circle"),
        ("20 people are stuck on a roof", "Rescue 20 stranded people at Benz Circle"),
        ("కరెంట్ పోయింది, రోడ్డు మునిగింది", "Restore the power outage area at Benz Circle"),
    ],
)
def test_reported_dangers_may_be_acted_on(report: str, action: str) -> None:
    assert unreported_claims(action, _incident(report), ASSETS) == []


@pytest.mark.parametrize(
    "report",
    [
        "Water is rising at Benz Circle but nobody is injured",
        "Water is rising at Benz Circle, no injuries",
        "నీరు పెరుగుతోంది కానీ ఎవరూ గాయపడలేదు",
        "నీరు స్కూల్ దగ్గర పెరుగుతోంది",
    ],
)
def test_a_report_that_denies_a_danger_does_not_support_it(report: str) -> None:
    action = "Send ambulances to the injured people at Benz Circle"
    assert unreported_claims(action, _incident(report), ASSETS) == ["injured or dead people"]


def test_school_in_telugu_is_not_heard_as_collapsed() -> None:
    report = "స్కూల్ దగ్గర, స్కూలికి వెళ్ళే రోడ్డు మీద నీరు ఉంది"
    action = "Search the collapsed building at Benz Circle"
    assert unreported_claims(action, _incident(report), ASSETS) == ["collapse"]


def test_the_chosen_hazard_type_counts_as_reported() -> None:
    action = "Evacuate Benz Circle residents because of the cyclone"
    assert unreported_claims(action, _incident(hazard=HazardType.CYCLONE), ASSETS) == []


def test_a_place_name_is_not_a_claim() -> None:
    assets = [{"name": "Burning Ghat Road [OSM Live]", "distance_km": 0.4}]
    action = "Close Burning Ghat Road and divert traffic away from Benz Circle"
    assert unreported_claims(action, _incident(), assets) == []


@pytest.mark.parametrize(
    "note",
    [
        "Rapidly rising water threatens road collapse and loss of life.",
        "Flooding may damage access roads to the hospital.",
        "High risk of vehicle submersion and pedestrian drowning due to rapid water rise.",
        "High probability of infrastructure damage from rising waters.",
        "The full extent of damage and required repairs are unknown.",
        "Actual water volume and breach potential unknown.",
        "Coastal surge may overwhelm local drainage near St. Anthony school.",
        "No injuries reported yet.",
    ],
)
def test_honest_warnings_in_risk_notes_are_kept(note: str) -> None:
    assert leave_out_unreported(note, _incident(), ASSETS) == note


@pytest.mark.parametrize(
    "note",
    [
        "Unknown is the exact breach point and flow rate.",
        "The number of trapped citizens is unknown.",
        "The unverified data suggests a cyclone approaching the coast.",
        "Flooded roads delay help for injured residents.",
        "High risk to trapped residents near St. Anthony school.",
        "The bridge has collapsed.",
        "Rising water may block roads, injured people need help.",
        "Water is already 3 metres deep.",
    ],
)
def test_invented_facts_in_risk_notes_are_left_out(note: str) -> None:
    cleaned = leave_out_unreported(f"Roads may flood. {note} Depth unknown.", _incident(), ASSETS)
    assert cleaned.startswith("Roads may flood. [Left out, not in the report: ")
    assert cleaned.endswith("] Depth unknown.")


def test_reported_facts_stay_in_risk_notes() -> None:
    note = "The breach is flooding Benz Circle. Injured people need ambulances."
    incident = _incident("The canal bund broke at Benz Circle and two people are hurt")
    assert leave_out_unreported(note, incident, ASSETS) == note


def test_an_action_is_judged_more_strictly_than_a_note() -> None:
    text = "ACTION: Seal the canal breach at Benz Circle.\nRISK: Water may damage the road."
    assert leave_out_unreported(text, _incident(), ASSETS) == (
        "ACTION: [Left out, not in the report: breach]\nRISK: Water may damage the road."
    )


class _InventingAI(MockAIProvider):
    """Answers like a cloud model that makes something up."""

    async def analyze_incident_context(self, **_: object) -> AIInferenceResult:
        text = (
            "ACTION: Send boats to the trapped families at Benz Circle now.\n"
            "RISK: Water may enter homes. The canal breach is widening."
        )
        await report_activity(text=text, model="Test AI")
        action, risk = split_reply(text)
        return AIInferenceResult(
            summary=f"[CLOUD TEST:model] {risk}",
            ai_written=True,
            action=action,
            uncertainty="",
            provider_name="test",
            is_simulated=False,
        )


@pytest.mark.asyncio
async def test_no_screen_ever_receives_the_invented_text(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict] = []

    async def record(event: str, payload: dict) -> None:
        sent.append({"event": event, **payload})

    monkeypatch.setattr(ws_module.ws_manager, "broadcast", record)
    result = await SwarmOrchestrator(ai_provider=_InventingAI()).run(
        _incident(), requested_by="test"
    )

    drafts = [m["text"] for m in sent if m["event"] == "agent_activity" and m.get("text")]
    assert len(drafts) == 8
    everything = " ".join([str(sent), str(result)]).lower()
    assert "trapped families" not in everything and "widening" not in everything
    assert "[cloud test:model] water may enter homes. [left out, not in the report: breach]" in (
        everything
    )
