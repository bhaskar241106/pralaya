"""Consoles see each agent's work as it happens, and can catch up part-way through."""

import json

import httpx
import pytest

from app.api import ws as ws_module
from app.api.ws import OperationalWebSocketManager
from app.services import live_activity
from app.services.ai_provider import OllamaAIProvider
from app.services.live_activity import report_activity, set_live_agent


class FakeSocket:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, message: dict) -> None:
        self.sent.append(message)


@pytest.mark.asyncio
async def test_ollama_draft_is_shown_while_it_is_written(monkeypatch: pytest.MonkeyPatch) -> None:
    manager, console = OperationalWebSocketManager(), FakeSocket()
    manager._connections.add(console)
    monkeypatch.setattr(live_activity, "ws_manager", manager)
    monkeypatch.setattr("app.services.ai_provider._DRAFT_INTERVAL_S", 0.0)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "m"}]})
        assert json.loads(request.content)["stream"] is True
        words = ["ACTION: Check ", "Lock 3 now.\n", "RISK: It may fail."]
        return httpx.Response(200, text="\n".join(json.dumps({"response": w}) for w in words))

    set_live_agent("i1", "water")
    result = await OllamaAIProvider(
        "http://ollama", "m", transport=httpx.MockTransport(handler)
    ).analyze_incident_context(department="water", incident_summary="x", spatial_context=[])

    payloads = [m["payload"] for m in console.sent]
    assert all(p["incident_id"] == "i1" and p["agent_id"] == "water" for p in payloads)
    drafts = [p["text"] for p in payloads if "text" in p]
    assert drafts[0] == "ACTION: Check " and drafts[-1].endswith("It may fail.")
    assert result.action == "Check Lock 3 now." and result.ai_written


@pytest.mark.asyncio
async def test_ollama_error_during_reply_is_not_treated_as_an_answer() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "m"}]})
        return httpx.Response(200, text='{"response": "ACTION"}\n{"error": "out of memory"}')

    with pytest.raises(RuntimeError, match="out of memory"):
        await OllamaAIProvider(
            "http://ollama", "m", transport=httpx.MockTransport(handler)
        ).analyze_incident_context(department="water", incident_summary="x", spatial_context=[])


@pytest.mark.asyncio
async def test_console_opened_midway_catches_up_until_the_run_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [100.0]
    monkeypatch.setattr(ws_module.time, "monotonic", lambda: clock[0])
    manager = OperationalWebSocketManager()
    base = {"incident_id": "i1", "agent_id": "a"}
    await manager.broadcast("pipeline_started", {"incident_id": "i1"})
    await manager.broadcast("agent_status", {**base, "state": "running"})
    await manager.broadcast("agent_activity", {**base, "text": "Che"})
    await manager.broadcast("agent_activity", {**base, "text": "Check"})
    clock[0] += 2.0

    late = FakeSocket()
    await manager.send_runs_in_progress(late)
    assert [m["event"] for m in late.sent] == [
        "pipeline_started",
        "agent_status",
        "agent_activity",
    ]
    assert late.sent[-1]["payload"]["text"] == "Check"
    assert late.sent[1]["payload"]["age_ms"] == 2000

    await manager.broadcast("incident_analyzed", {"incident_id": "i1"})
    after = FakeSocket()
    await manager.send_runs_in_progress(after)
    assert after.sent == []


@pytest.mark.asyncio
async def test_activity_outside_an_analysis_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    manager, console = OperationalWebSocketManager(), FakeSocket()
    manager._connections.add(console)
    monkeypatch.setattr(live_activity, "ws_manager", manager)
    live_activity._current.set(None)
    await report_activity(text="x")
    assert console.sent == []
