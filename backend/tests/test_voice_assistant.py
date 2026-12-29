"""Hands-free assistant: command understanding, spoken approvals, and speech safety."""

import asyncio
import io
import wave

import pytest
from httpx import AsyncClient

from app.agents.base import AgentToolBoundary
from app.schemas.common import GeoPoint
from app.schemas.enums import HazardType, LanguageCode
from app.voice.commands import VoiceIntent, interpret_command
from app.voice.interfaces import AudioPayload
from app.voice.pipeline import extract_incident_fields
from app.voice.providers import HybridSTTProvider, MockSTTProvider, MockVADProvider
from tests.conftest import login_as

COORDS = {"latitude": 16.5062, "longitude": 80.6480}


@pytest.mark.parametrize(
    ("spoken", "expected"),
    [
        ("Approve", VoiceIntent.APPROVE),
        ("అప్రూవ్", VoiceIntent.APPROVE),
        ("ఆమోదించు", VoiceIntent.APPROVE),
        ("approve the evacuation of people near the flooded canal road today", VoiceIntent.APPROVE),
        ("Reject it.", VoiceIntent.REJECT),
        ("Yes, confirm", VoiceIntent.CONFIRM),
        ("కన్ఫర్మ్", VoiceIntent.CONFIRM),
        # Negated, cancel-prefixed, or contradictory words must never approve or confirm.
        ("Do not approve", VoiceIntent.CANCEL),
        ("don't approve that", VoiceIntent.CANCEL),
        ("Cancel approve", VoiceIntent.CANCEL),
        ("Nevermind, approve", VoiceIntent.CANCEL),
        ("Forget it, confirm", VoiceIntent.CANCEL),
        ("ఆమోదించవద్దు", VoiceIntent.CANCEL),
        ("అప్రూవ్ చేయొద్దు", VoiceIntent.CANCEL),
        ("కన్ఫర్మ్ చేయొద్దు", VoiceIntent.CANCEL),
        ("అప్రూవ్ వద్దండి", VoiceIntent.CANCEL),
        ("రద్దు అప్రూవ్", VoiceIntent.CANCEL),
        ("do not confirm", VoiceIntent.CANCEL),
        ("approve or reject", VoiceIntent.CANCEL),
        # Questions are not decisions.
        ("any pending approvals?", VoiceIntent.READ_PENDING),
        ("what is pending", VoiceIntent.READ_PENDING),
        ("Should I approve this?", VoiceIntent.READ_PENDING),
        ("Can I approve?", VoiceIntent.READ_PENDING),
        ("Do I approve?", VoiceIntent.READ_PENDING),
        ("Should I confirm?", VoiceIntent.READ_PENDING),
        ("sos", VoiceIntent.REPORT_HAZARD),
        ("fire", VoiceIntent.REPORT_HAZARD),
        ("వరద", VoiceIntent.REPORT_HAZARD),
        ("open the map", VoiceIntent.OPEN_MAP),
        ("show the team", VoiceIntent.SHOW_AGENTS),
        ("open pipeline", VoiceIntent.SHOW_AGENTS),
        ("latest incident", VoiceIntent.LATEST_INCIDENT),
        ("where is the nearest hospital", VoiceIntent.NEARBY_HELP),
        ("Canal water is rising fast", VoiceIntent.REPORT_HAZARD),
        ("fire exit blocked, people trapped", VoiceIntent.REPORT_HAZARD),
        (
            "Patient trapped by flood water, requesting evacuation to nearest hospital",
            VoiceIntent.REPORT_HAZARD,
        ),
        ("మా ప్రాంతంలో కాలువ నీరు చాలా వేగంగా పెరుగుతోంది", VoiceIntent.REPORT_HAZARD),
        ("lunch is at one today", VoiceIntent.UNKNOWN),
        ("", VoiceIntent.SILENCE),
    ],
)
def test_commands(spoken: str, expected: VoiceIntent) -> None:
    assert interpret_command(spoken) == expected


@pytest.mark.parametrize(
    ("spoken", "expected"),
    [
        ("Heavy cyclone hitting the coast", HazardType.CYCLONE),
        ("Transformer sparked and pole leaning", HazardType.POWER_OUTAGE),
        ("Landslide on ghat, people buried", HazardType.LANDSLIDE),
        ("Flood water on the road", HazardType.MULTI_HAZARD),
    ],
)
def test_spoken_hazards_are_classified(spoken: str, expected: HazardType) -> None:
    assert extract_incident_fields(spoken)[0] == expected


def _wav(sample: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(sample.to_bytes(2, "little", signed=True) * 16000)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_failed_transcription_never_invents_a_report() -> None:
    class Down:
        class key_pool:  # noqa: N801
            @staticmethod
            def has_ready_keys() -> bool:
                return False

        async def transcribe(self, *_args):
            raise RuntimeError("unavailable")

    result = await HybridSTTProvider(Down(), Down(), MockSTTProvider()).transcribe(
        AudioPayload(raw_bytes=_wav(5000)), LanguageCode.ENGLISH
    )
    assert result.transcript == ""


@pytest.mark.asyncio
async def test_silent_wav_is_not_speech() -> None:
    vad = MockVADProvider()
    assert (await vad.detect_speech(AudioPayload(raw_bytes=_wav(0)))).speech_detected is False
    assert (await vad.detect_speech(AudioPayload(raw_bytes=_wav(5000)))).speech_detected is True


@pytest.mark.asyncio
async def test_simultaneous_incidents_keep_their_own_assets() -> None:
    tools = AgentToolBoundary()
    point = GeoPoint(**COORDS)

    async def run(name: str) -> str:
        tools.set_live_spatial_context([{"name": name}])
        await asyncio.sleep(0)
        return tools.lookup_nearby_infrastructure(point)[0]["name"]

    assert await asyncio.gather(run("A"), run("B")) == ["A", "B"]


class Speaker:
    """Talks to the assistant and carries the conversation context like a real client."""

    def __init__(self, client: AsyncClient, token: str) -> None:
        self.client = client
        self.headers = {"Authorization": f"Bearer {token}"}
        self.context: dict = {}

    async def say(self, text: str, **extra) -> dict:
        res = await self.client.post(
            "/api/v1/voice/assistant",
            headers=self.headers,
            json={"transcript": text, "coordinates": COORDS, "context": self.context, **extra},
        )
        assert res.status_code == 200, res.text
        self.context = res.json()["context"]
        return res.json()

    async def report(self, text: str, **extra) -> dict:
        """Headquarters reads a report back and saves it only after "confirm"."""
        asked = await self.say(text, **extra)
        assert asked["report_recorded"] is False and asked["incident_id"] is None
        return await self.say("confirm")

    async def approvals(self, incident_id: str) -> list[dict]:
        res = await self.client.get(f"/api/v1/incidents/{incident_id}", headers=self.headers)
        return res.json()["approvals"]


@pytest.mark.asyncio
async def test_hq_reports_and_approves_entirely_by_voice(client: AsyncClient) -> None:
    hq = Speaker(client, await login_as(client, "collector.ntr", "PralayaDev!2026"))
    report = await hq.report("Canal water rising rapidly near the hospital, road is flooded")
    incident_id = report["incident_id"]
    assert report["report_recorded"] is True
    assert "3 decisions left. Next: a joint field check. Approve" in report["speech"]
    # The officials see real specialist recommendations, not only a generic one.
    items = await hq.approvals(incident_id)
    assert len(items) == 3
    assert sum(i["requested_by"].endswith("_agent") for i in items) == 2

    # "approve" alone changes nothing, and neither does a refusal, cancel, or question.
    asked = await hq.say("approve")
    assert "Say confirm" in asked["speech"]
    assert all(i["decision"] == "pending" for i in await hq.approvals(incident_id))
    await hq.say("do not approve")
    assert "nothing to confirm" in (await hq.say("confirm"))["speech"]
    assert all(i["decision"] == "pending" for i in await hq.approvals(incident_id))

    for unsafe in (
        "Cancel approve",
        "Nevermind, approve",
        "Forget it, confirm",
        "అప్రూవ్ చేయొద్దు",
        "కన్ఫర్మ్ చేయొద్దు",
        "రద్దు అప్రూవ్",
        "Should I approve this?",
    ):
        reply = await hq.say(unsafe)
        assert reply["intent"] not in {"approve", "confirm"}
        assert all(i["decision"] == "pending" for i in await hq.approvals(incident_id))

    await hq.say("approve")
    done = await hq.say("confirm")
    assert "Approved. 2 decisions left" in done["speech"]
    decided = [i for i in await hq.approvals(incident_id) if i["decision"] == "approved"]
    assert len(decided) == 1
    assert "confirmed aloud" in decided[0]["decision_reason"]

    await hq.say("reject")
    assert "Rejected. 1 decision left" in (await hq.say("confirm"))["speech"]
    # Decisions stay on the same incident and create no extra reports.
    listing = await client.get("/api/v1/incidents", headers=hq.headers)
    assert listing.json()["total"] == 1


@pytest.mark.asyncio
async def test_expired_confirmation_is_ignored(client: AsyncClient) -> None:
    hq = Speaker(client, await login_as(client, "collector.ntr", "PralayaDev!2026"))
    report = await hq.report("Flood water rising near the bridge")
    await hq.say("approve")
    hq.context["pending"]["expires_at"] = "2020-01-01T00:00:00Z"
    assert "nothing to confirm" in (await hq.say("confirm"))["speech"]
    assert all(i["decision"] == "pending" for i in await hq.approvals(report["incident_id"]))


@pytest.mark.asyncio
async def test_field_officer_reports_by_voice_but_cannot_approve(client: AsyncClient) -> None:
    field = Speaker(client, await login_as(client, "field.operator", "PralayaField!2026"))
    sent = await field.say("Bridge submerged near Guntur, ambulance cannot pass")
    assert sent["report_recorded"] is True
    assert "Sent to headquarters" in sent["speech"]

    # The report is analysed automatically, leaving only the human decision.
    items = await field.approvals(sent["incident_id"])
    assert items and all(i["decision"] == "pending" for i in items)
    assert "Only headquarters" in (await field.say("approve"))["speech"]

    # Speech it cannot classify is read back rather than dropped.
    unclear = await field.say("the old man here looks very unwell")
    assert unclear["report_recorded"] is False
    assert "Say confirm to send" in unclear["speech"]
    assert (await field.say("confirm"))["report_recorded"] is True


@pytest.mark.asyncio
async def test_offline_recordings_are_replayed_without_running_commands(
    client: AsyncClient,
) -> None:
    field = Speaker(client, await login_as(client, "field.operator", "PralayaField!2026"))
    kept = await field.say("the old man here looks very unwell", from_offline_queue=True)
    assert kept["report_recorded"] is True and kept["speech"] == ""
    ignored = await field.say("open the map", from_offline_queue=True)
    assert ignored["report_recorded"] is False


@pytest.mark.asyncio
async def test_replies_follow_the_spoken_language(client: AsyncClient) -> None:
    hq = Speaker(client, await login_as(client, "collector.ntr", "PralayaDev!2026"))
    assert (await hq.say("హెల్ప్"))["speech_language"] == "te-IN"
    assert (await hq.say("speak english"))["speech_language"] == "en-IN"
    assert (await hq.say("హెల్ప్"))["speech_language"] == "en-IN"
    # Placeholder weather must not be read out as if it were measured.
    assert "not available" in (await hq.say("weather"))["speech"]


@pytest.mark.asyncio
async def test_paused_assistant_only_answers_to_wake_up(client: AsyncClient) -> None:
    hq = Speaker(client, await login_as(client, "collector.ntr", "PralayaDev!2026"))
    assert (await hq.say("stop listening"))["control"] == "pause"
    ignored = await hq.say("Flood water rising near the bridge")
    assert ignored["report_recorded"] is False and ignored["speech"] == ""
    assert (await hq.say("wake up"))["control"] == "resume"
    assert (await hq.report("Flood water rising near the bridge"))["report_recorded"] is True


@pytest.mark.asyncio
async def test_device_without_a_telugu_voice_is_answered_in_english(client: AsyncClient) -> None:
    hq = Speaker(client, await login_as(client, "collector.ntr", "PralayaDev!2026"))
    reply = await hq.say("హెల్ప్", device_speaks_telugu=False)
    assert reply["speech_language"] == "en-IN"
    assert reply["speech"].isascii()


@pytest.mark.asyncio
async def test_pipeline_reports_live_and_survives_a_failed_agent(monkeypatch) -> None:
    from app.agents.orchestrator import graph
    from app.schemas.enums import IncidentSource, SeverityLevel
    from app.schemas.incident import Incident

    events: list[tuple[str, dict]] = []

    async def record(event: str, payload: dict) -> None:
        events.append((event, payload))

    async def broken(*_args, **_kwargs):
        raise RuntimeError("model crashed")

    monkeypatch.setattr(graph.ws_manager, "broadcast", record)
    swarm = graph.SwarmOrchestrator()
    first = next(iter(swarm.specialists.values()))
    monkeypatch.setattr(first, "execute", broken)
    incident = Incident(
        hazard_type=HazardType.MULTI_HAZARD,
        severity=SeverityLevel.HIGH,
        description="Flood water is rising and power is out near the hospital",
        reported_location="Vijayawada",
        language=LanguageCode.ENGLISH,
        coordinates=GeoPoint(**COORDS),
        source=IncidentSource.FIELD_OFFICER,
        confidence=0.9,
    )
    state = await swarm.run(incident, requested_by="tester")

    assert events[0][0] == "pipeline_started"
    seen: dict[str, list[str]] = {}
    for name, payload in events:
        if name == "agent_status":
            seen.setdefault(payload["agent_id"], []).append(payload["state"])
    broken_id = first.agent_role.value
    assert seen.pop(broken_id) == ["running", "failed"]
    assert seen.pop("revenue_coordination_agent") == ["running", "waiting"]
    assert all(s[0] == "running" and s[-1] == "done" for s in seen.values())
    # The other specialists still finish and produce something to approve.
    assert len(state["approvals"]) == 3
    assert [t.status.value for t in state["tasks"]].count("failed") == 1
