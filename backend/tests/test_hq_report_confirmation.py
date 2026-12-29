"""Headquarters hears a whole room: nothing becomes a report until someone says "confirm"."""

import pytest
import pytest_asyncio
from httpx import AsyncClient

from app.api.v1 import voice
from app.voice.commands import VoiceIntent, interpret_command
from tests.conftest import login_as
from tests.test_voice_assistant import Speaker

FLOOD = "Flood water is rising rapidly in Vijayawada, people are trapped"
PUNE = {
    "latitude": 18.57,
    "longitude": 73.77,
    "display_name": "Balewadi High Street, Pune, Maharashtra, India",
    "district": "Pune",
    "state": "Maharashtra",
}


@pytest_asyncio.fixture
async def hq(client: AsyncClient) -> Speaker:
    return Speaker(client, await login_as(client, "collector.ntr", "PralayaDev!2026"))


async def _saved(speaker: Speaker) -> list[dict]:
    res = await speaker.client.get("/api/v1/incidents", headers=speaker.headers)
    return res.json()["items"]


@pytest.mark.asyncio
async def test_a_report_is_read_back_and_saved_once_after_confirm(hq: Speaker) -> None:
    asked = await hq.say(FLOOD)
    assert "Flood at Vijayawada" in asked["speech"] and "Say confirm" in asked["speech"]
    assert len(asked["speech"].split()) <= 24
    assert await _saved(hq) == []

    saved = await hq.say("confirm")
    assert saved["report_recorded"] is True
    assert "nothing to confirm" in (await hq.say("confirm"))["speech"]
    (incident,) = await _saved(hq)
    assert incident["description"] == FLOOD
    assert incident["reported_location"].startswith("Vijayawada")


@pytest.mark.asyncio
async def test_a_telugu_report_is_read_back_in_telugu(hq: Speaker) -> None:
    asked = await hq.say("విజయవాడలో వరద నీరు వేగంగా పెరుగుతోంది")
    assert "వరద" in asked["speech"] and "కన్ఫర్మ్" in asked["speech"]
    assert await _saved(hq) == []
    assert (await hq.say("కన్ఫర్మ్"))["report_recorded"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("then", ["cancel", "yes", "okay", "I will call you later", "approve"])
async def test_nothing_else_saves_it(hq: Speaker, then: str) -> None:
    await hq.say(FLOOD)
    assert (await hq.say(then))["report_recorded"] is False
    assert await _saved(hq) == []


@pytest.mark.asyncio
async def test_an_old_question_cannot_be_confirmed(hq: Speaker) -> None:
    await hq.say(FLOOD)
    hq.context["pending"]["expires_at"] = "2020-01-01T00:00:00Z"
    assert "nothing to confirm" in (await hq.say("confirm"))["speech"]
    assert await _saved(hq) == []


@pytest.mark.asyncio
async def test_the_place_asked_for_separately_is_kept(hq: Speaker) -> None:
    asked = await hq.say("Flood water is rising rapidly", coordinates=None)
    assert "Where is it?" in asked["speech"]
    assert "Flood at Guntur" in (await hq.say("Guntur", coordinates=None))["speech"]
    assert await _saved(hq) == []
    assert (await hq.say("confirm", coordinates=None))["report_recorded"] is True
    assert (await _saved(hq))[0]["reported_location"].startswith("Guntur")


@pytest.mark.asyncio
async def test_room_talk_heard_as_a_place_in_another_state_is_refused(
    hq: Speaker, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def finds_pune(_place: str, **_options: object) -> dict:
        return PUNE

    monkeypatch.setattr(voice, "forward_geocode_place", finds_pune)
    await hq.say("There is a fire", coordinates=None)
    refused = await hq.say("হ্যাঁ।", coordinates=None)
    assert "not in Andhra Pradesh" in refused["speech"] or "ఆంధ్రప్రదేశ్‌లో లేదు" in refused["speech"]
    # Asking again must not add time: talk in the room could keep it going for ever.
    until = refused["context"]["pending"]["expires_at"]
    again = await hq.say("Balewadi", coordinates=None)
    assert again["context"]["pending"]["expires_at"] == until
    assert (await hq.say("confirm", coordinates=None))["report_recorded"] is False
    assert await _saved(hq) == []


@pytest.mark.asyncio
async def test_confirm_after_something_not_understood_reads_it_back_first(hq: Speaker) -> None:
    missed = "People are in trouble at Guntur"
    assert (await hq.say(missed))["speech"] == ""
    asked = await hq.say("confirm")
    assert f"I heard: {missed}" in asked["speech"] and "Say confirm to save it" in asked["speech"]
    assert await _saved(hq) == []
    assert (await hq.say("confirm"))["report_recorded"] is True
    assert (await _saved(hq))[0]["description"] == missed


@pytest.mark.asyncio
async def test_old_talk_is_not_brought_back(hq: Speaker) -> None:
    await hq.say("People are in trouble at Guntur")
    hq.context["unclear"]["expires_at"] = "2020-01-01T00:00:00Z"
    assert "nothing to confirm" in (await hq.say("confirm"))["speech"]
    await hq.say("People are in trouble at Guntur")
    await hq.say("help")
    assert "nothing to confirm" in (await hq.say("confirm"))["speech"]


@pytest.mark.parametrize(
    "heard",
    ["Confirm.", "Confirm?", "Conform.", "Con firm", "కన్ఫర్మ్?", "కన్‌ఫర్మ్", "కన్ఫార్మ్.", "కాన్ఫర్మ్"],
)
def test_confirm_is_understood_however_it_is_spelled(heard: str) -> None:
    assert interpret_command(heard) == VoiceIntent.CONFIRM


@pytest.mark.parametrize(
    "heard", ["Should I confirm?", "Do not conform", "కన్‌ఫర్మ్ చేయొద్దు", "Come from", "Comfort"]
)
def test_other_words_do_not_confirm(heard: str) -> None:
    assert interpret_command(heard) != VoiceIntent.CONFIRM


@pytest.mark.parametrize(
    "heard",
    [
        "Heavy rain in Vizag.",
        "Water is entering houses in Gajuwaka",
        "Vizag-లో భారీ వర్షం పడుతోంది.",
        "ఇళ్లలోకి నీళ్లు వస్తున్నాయి.",
    ],
)
def test_rain_and_water_in_houses_are_reports(heard: str) -> None:
    assert interpret_command(heard) == VoiceIntent.REPORT_HAZARD
