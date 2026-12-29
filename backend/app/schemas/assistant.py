"""Request and reply contracts for the hands-free voice assistant."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import GeoPoint
from app.schemas.enums import ApprovalDecision, LanguageCode


class PendingConfirmation(BaseModel):
    """Something the assistant asked about and will only do after a spoken "confirm"."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["approval", "send_report", "report_location"]
    approval_id: UUID | None = None
    decision: ApprovalDecision | None = None
    transcript: str | None = Field(default=None, max_length=4000)
    place: str | None = Field(
        default=None, max_length=200, description="Where the report is, if it was asked separately."
    )
    report_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    expires_at: datetime


class UnclearSpeech(BaseModel):
    """Something said at headquarters that was not understood, in case it was a report."""

    model_config = ConfigDict(extra="forbid")
    transcript: str = Field(max_length=4000)
    confidence: float = Field(ge=0.0, le=1.0)
    expires_at: datetime


class AssistantContext(BaseModel):
    """Conversation memory. The client stores it and sends it back unchanged."""

    model_config = ConfigDict(extra="forbid")
    incident_id: UUID | None = None
    pending: PendingConfirmation | None = None
    unclear: UnclearSpeech | None = None
    skipped_approval_ids: list[UUID] = Field(default_factory=list, max_length=200)
    last_speech: str | None = Field(default=None, max_length=2000)
    preferred_language: LanguageCode | None = None
    paused: bool = False


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    audio_base64: str | None = None
    transcript: str | None = Field(default=None, max_length=4000)
    language_hint: LanguageCode = LanguageCode.TELUGU_ENGLISH_MIXED
    reported_location: str = Field(default="Voice-Active Field Sector", max_length=500)
    coordinates: GeoPoint | None = Field(
        default=None, description="Leave out when the position is unknown; never send a guess."
    )
    context: AssistantContext = Field(default_factory=AssistantContext)
    device_speaks_telugu: bool = Field(
        default=True, description="False if the device itself has no Telugu voice."
    )
    from_offline_queue: bool = Field(
        default=False, description="Audio saved while offline: record it, do not converse."
    )
    listener_id: str | None = Field(
        default=None, max_length=64, description="Random name of this open page."
    )
    attention: int = Field(
        default=0, ge=0, le=2, description="2: page in use, 1: only visible, 0: hidden."
    )


class AssistantReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transcript: str
    intent: str
    speech: str = Field(description="What to say aloud; empty means stay quiet.")
    speech_language: LanguageCode
    ui_view: Literal["overview", "voice", "map", "team"] | None = None
    ui_tab: Literal["swarm", "cascade", "approvals"] | None = None
    control: Literal["pause", "resume", "exit"] | None = None
    incident_id: UUID | None = None
    incident_location: str | None = None
    report_recorded: bool = False
    context: AssistantContext
