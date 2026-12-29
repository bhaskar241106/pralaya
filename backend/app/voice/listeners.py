"""One headquarters page answers at a time.

Two browsers on one desk each hear every word, talk over each other and hear each other's
replies. The page the person is looking at answers; the other one goes to sleep.
"""

import time
from dataclasses import dataclass

STILL_LISTENING_S = 30.0
SAME_SOUND_S = 5.0
LOOKED_AT = 2


@dataclass
class _Listener:
    listener_id: str
    attention: int
    heard_at: float


_answering: dict[str, _Listener] = {}


def may_answer(username: str, listener_id: str | None, attention: int) -> bool:
    """False when another page of the same person is answering and deserves it at least as much.

    `attention` is 2 for the page being used, 1 for one that is only visible, 0 for a hidden one.
    Two pages in use at once are on two computers, so both may answer.
    """
    if listener_id is None:  # A client from before this rule
        return True
    now = time.monotonic()
    current = _answering.get(username)
    if (
        current is not None
        and current.listener_id != listener_id
        and now - current.heard_at < STILL_LISTENING_S
        and current.attention >= attention
        and attention < LOOKED_AT
    ):
        return False
    _answering[username] = _Listener(listener_id, attention, now)
    return True


def woken(username: str, listener_id: str | None, attention: int) -> None:
    """The page just woken answers from now on, even if another one was closed a moment ago.

    Unless a page in better view heard the same sound: then that one keeps answering.
    """
    if listener_id is None:
        return
    now = time.monotonic()
    current = _answering.get(username)
    if (
        current is None
        or now - current.heard_at >= SAME_SOUND_S
        or attention > current.attention
    ):
        _answering[username] = _Listener(listener_id, attention, now)
