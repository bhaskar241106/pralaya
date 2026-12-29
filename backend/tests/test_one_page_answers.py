"""PRALAYA-X open in two browsers: only the page in use answers, and only it is heard online."""

import base64
import time

import pytest
from httpx import AsyncClient

from app.services.key_pool import AdaptiveKeyPool
from app.voice import listeners
from app.voice.providers import MockSTTProvider
from tests.conftest import login_as
from tests.test_voice_assistant import _wav

AUDIO = base64.b64encode(_wav(5000)).decode()


@pytest.fixture(autouse=True)
def fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(listeners, "_answering", {})


def test_the_page_in_use_takes_over() -> None:
    assert listeners.may_answer("hq", "edge", 0)
    assert listeners.may_answer("hq", "chrome", 2)
    assert not listeners.may_answer("hq", "edge", 0)
    assert not listeners.may_answer("hq", "edge", 1)
    assert listeners.may_answer("hq", "chrome", 2)
    assert listeners.may_answer("hq", "edge", 2)  # The person moved to it
    assert listeners.may_answer("someone else", "chrome", 0)
    assert listeners.may_answer("hq", None, 0)


def test_one_page_keeps_answering_when_neither_is_in_use() -> None:
    assert listeners.may_answer("hq", "chrome", 1)
    assert not listeners.may_answer("hq", "edge", 1)
    assert listeners.may_answer("hq", "chrome", 0)


def test_a_closed_page_is_forgotten(monkeypatch: pytest.MonkeyPatch) -> None:
    assert listeners.may_answer("hq", "chrome", 2)
    monkeypatch.setattr(listeners, "STILL_LISTENING_S", 0.0)
    assert listeners.may_answer("hq", "edge", 0)


def test_a_page_opened_after_closing_another_answers_once_woken() -> None:
    assert listeners.may_answer("hq", "closed page", 2)
    listeners._answering["hq"].heard_at -= listeners.SAME_SOUND_S
    listeners.woken("hq", "new page", 1)
    assert listeners.may_answer("hq", "new page", 1)


@pytest.mark.parametrize("order", [("chrome", "edge"), ("edge", "chrome")])
def test_when_both_wake_the_page_in_use_answers(order: tuple[str, str]) -> None:
    attention = {"chrome": 2, "edge": 1}
    for page in order:
        listeners.woken("hq", page, attention[page])
    assert not listeners.may_answer("hq", "edge", 1)
    assert listeners.may_answer("hq", "chrome", 2)


def test_a_key_skips_only_the_model_that_is_resting() -> None:
    pool = AdaptiveKeyPool(["key-a", "key-b"])
    pool.rest_model("key-a", "big", 30)
    assert pool.model_resting("key-a", "big")
    assert not pool.model_resting("key-a", "small")
    assert not pool.model_resting("key-b", "big")
    pool.rest_model("key-a", "big", 0.0001)
    time.sleep(0.02)
    assert not pool.model_resting("key-a", "big")


@pytest.mark.asyncio
async def test_the_other_page_sleeps_without_being_listened_to(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = await login_as(client, "collector.ntr", "PralayaDev!2026")

    async def send(listener: str, attention: int) -> dict:
        res = await client.post(
            "/api/v1/voice/assistant",
            headers={"Authorization": f"Bearer {token}"},
            json={"audio_base64": AUDIO, "listener_id": listener, "attention": attention},
        )
        assert res.status_code == 200, res.text
        return res.json()

    assert (await send("chrome", 2))["control"] is None

    async def listened(*_a: object) -> None:
        raise AssertionError("The page that should sleep was listened to")

    monkeypatch.setattr(MockSTTProvider, "transcribe", listened)
    other = await send("edge", 0)
    assert other["control"] == "pause" and other["context"]["paused"] and other["speech"] == ""
