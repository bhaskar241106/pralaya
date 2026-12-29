"""Spoken replies are short, but an official always hears a whole action before confirming it."""

import pytest
from httpx import AsyncClient

from app.schemas.common import GeoPoint
from app.schemas.enums import HazardType, IncidentSource, LanguageCode, SeverityLevel
from app.schemas.incident import Incident
from app.voice.phrases import (
    HAZARDS,
    SEVERITIES,
    full_action,
    headline,
    short_place,
    town_name,
)
from tests.conftest import login_as
from tests.test_voice_assistant import Speaker

PLACE = "Vijayawada, Vijayawada Urban, NTR, Andhra Pradesh, 520001, India"
INCIDENT = Incident(
    hazard_type=HazardType.MULTI_HAZARD,
    description="Canal water is rising",
    reported_location=PLACE,
    coordinates=GeoPoint(latitude=16.5, longitude=80.6),
    language=LanguageCode.ENGLISH,
    source=IncidentSource.CITIZEN_VOICE,
    severity=SeverityLevel.HIGH,
    confidence=0.8,
)


def test_places_are_short_but_never_only_a_house_number() -> None:
    assert town_name(PLACE) == short_place(PLACE) == "Vijayawada"
    assert short_place("Mangalagiri, Amaravati, Guntur") == "Mangalagiri, Amaravati"
    assert town_name("Mangalagiri, Amaravati, Guntur") == "Mangalagiri"
    assert town_name("12-4, Temple Road, Guntur") == "12-4, Temple Road"
    assert town_name("మంగళగిరి, గుంటూరు") == "మంగళగిరి"


def test_joint_check_names_its_teams_only_when_deciding() -> None:
    summary = (
        f"Approve a joint field check of the multi hazard at {PLACE} by municipal administration,"
        " health intelligence, cyclone intelligence"
    )
    assert headline(summary, INCIDENT) == "a joint field check"
    assert full_action(summary, INCIDENT) == (
        "a joint field check by the municipal, health and cyclone teams"
    )


@pytest.mark.parametrize(
    ("action", "start"),
    [
        (
            "Deploy mobile pumps at Ben Circle to divert water and prepare St. Anthony school",
            "Deploy mobile pumps at Ben Circle",
        ),
        (
            "Close Beach Road and divert traffic to the bypass",
            "Close Beach Road and divert traffic",
        ),
        ("Send police to Benz Circle", "Send police to Benz Circle"),
    ],
)
def test_headline_is_the_start_of_the_action(action: str, start: str) -> None:
    assert headline(action, INCIDENT) == start
    assert full_action(action, INCIDENT) == action


def test_every_danger_and_level_has_words_in_both_languages() -> None:
    assert set(HAZARDS) == set(HazardType) and set(SEVERITIES) == set(SeverityLevel)
    assert all(
        english.isascii() and not telugu.isascii()
        for english, telugu in [*HAZARDS.values(), *SEVERITIES.values()]
    )


@pytest.mark.asyncio
async def test_replies_are_short_and_the_whole_action_is_read_first(client: AsyncClient) -> None:
    hq = Speaker(client, await login_as(client, "collector.ntr", "PralayaDev!2026"))
    report = await hq.report("Canal water rising rapidly near the hospital, road is flooded")
    latest = await hq.say("latest incident")
    pending = await hq.say("what is pending")
    for reply in (report, latest, pending):
        assert len(reply["speech"].split()) <= 24, reply["speech"]

    for _ in range(3):
        waiting = [
            a for a in await hq.approvals(report["incident_id"]) if a["decision"] == "pending"
        ]
        asked = (await hq.say("approve"))["speech"]
        whole = [full_action(a["action_summary"], await _incident(hq, report)) for a in waiting]
        assert any(f": {action}. Say confirm" in asked for action in whole), asked
        assert len((await hq.say("confirm"))["speech"].split()) <= 24
    assert "No more actions" in (await hq.say("repeat"))["speech"]


async def _incident(hq: Speaker, report: dict) -> Incident:
    res = await hq.client.get(f"/api/v1/incidents/{report['incident_id']}", headers=hq.headers)
    return Incident(**res.json()["incident"])


@pytest.mark.asyncio
async def test_telugu_result_is_short_and_in_telugu(client: AsyncClient) -> None:
    hq = Speaker(client, await login_as(client, "collector.ntr", "PralayaDev!2026"))
    await hq.say("speak telugu")
    speech = (await hq.report("Canal water rising rapidly near the hospital, road is flooded"))[
        "speech"
    ]
    assert "ఉమ్మడి తనిఖీ" in speech and "తీవ్రత" in speech
    assert "severity" not in speech and "hazard" not in speech and len(speech.split()) <= 20
