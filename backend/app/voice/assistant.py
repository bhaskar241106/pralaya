"""Hands-free conversation: turns one utterance into an action and a spoken reply.

Shared by the web, mobile, and desktop clients so that every device understands the same
words and applies the same rule: a decision needs a named action and then "confirm".
"""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings
from app.core.exceptions import ConflictError, LocationNeededError, ResourceNotFoundError
from app.schemas.api import IncidentDetailResponse, UserProfile
from app.schemas.approval import Approval, ApprovalDecisionInput
from app.schemas.assistant import (
    AssistantContext,
    AssistantReply,
    AssistantRequest,
    PendingConfirmation,
)
from app.schemas.enums import ApprovalDecision, IncidentStatus, LanguageCode
from app.schemas.incident import Incident
from app.security.rbac import Permission, has_permission
from app.services.incident_service import IncidentService
from app.services.live_feeds import (
    extract_place_from_transcript,
    fetch_live_osm_infrastructure,
    fetch_point_weather_live,
)
from app.voice.commands import VoiceIntent, interpret_command, reply_language
from app.workflows.incident_workflow import IncidentWorkflowCoordinator

CONFIRMATION_WINDOW = timedelta(seconds=60)
MIN_DECISION_CONFIDENCE = 0.45  # One clear word scores about 0.6, a guess below 0.4
LOCATION_WINDOW = timedelta(minutes=3)
MAX_PLACE_WORDS = 8
_AID_TYPES = {"hospital", "emergency_station", "relief_shelter"}

# Records a spoken report (transcript, speech confidence, place named separately) and returns
# the stored incident. Raises LocationNeededError when nobody knows where it is.
ReportHandler = Callable[[str, float, str | None], Awaitable[Incident]]


def short_place(location: str) -> str:
    """Geocoder labels run to a full postal address; two parts are enough to say aloud."""
    return ", ".join(part.strip() for part in location.split(",")[:2])


def place_answer(transcript: str) -> str:
    """The place in an answer such as "It is near Mangalagiri"."""
    found = extract_place_from_transcript(transcript)
    if found:
        return found
    return re.sub(
        r"^(?:(?:it|this|that)(?:'s| is)?\s+|(?:the )?(?:place|location|town|area) is\s+"
        r"|(?:in|at|near|around)\s+|the\s+)+",
        "",
        transcript.strip().rstrip(".!?,"),
        flags=re.IGNORECASE,
    )[:120]


def spoken_action(item: Approval, incident: Incident) -> str:
    """The action as a short phrase, so "approve" is not said twice around a full address."""
    text = item.action_summary.replace(
        incident.reported_location, short_place(incident.reported_location)
    )
    return text.removeprefix("Approve ").rstrip(". ")


@dataclass
class _Turn:
    """Everything the reply needs, filled in while handling one utterance."""

    speech: str = ""
    view: str | None = None
    tab: str | None = None
    control: str | None = None
    incident: Incident | None = None
    recorded: bool = False
    keep_pending: bool = False


class VoiceAssistant:
    def __init__(
        self,
        *,
        session: AsyncSession,
        user: UserProfile,
        settings: Settings,
        request: AssistantRequest,
        workflow: IncidentWorkflowCoordinator,
        record_report: ReportHandler,
        telugu_voice_available: bool = True,
    ) -> None:
        self.session = session
        self.user = user
        self.settings = settings
        self.request = request
        self.workflow = workflow
        self.record_report = record_report
        self.telugu_voice_available = telugu_voice_available
        self.incidents = IncidentService()
        self.context: AssistantContext = request.context.model_copy(deep=True)
        self.is_hq = has_permission(user.role, Permission.WORKFLOW_EXECUTE)
        self.can_decide = has_permission(user.role, Permission.APPROVAL_DECIDE)
        self.language = LanguageCode.TELUGU

    def _say(self, english: str, telugu: str) -> str:
        return english if self.language == LanguageCode.ENGLISH else telugu

    async def respond(
        self,
        transcript: str,
        *,
        detected_language: LanguageCode,
        confidence: float,
    ) -> AssistantReply:
        intent = interpret_command(transcript)
        if intent == VoiceIntent.SPEAK_ENGLISH:
            self.context.preferred_language = LanguageCode.ENGLISH
        elif intent == VoiceIntent.SPEAK_TELUGU:
            self.context.preferred_language = LanguageCode.TELUGU
        self.language = reply_language(detected_language, self.context.preferred_language)
        if not self.telugu_voice_available:
            # An English answer is better than a Telugu one that nobody can hear.
            self.language = LanguageCode.ENGLISH

        if self.context.paused and intent != VoiceIntent.RESUME:
            turn = _Turn(keep_pending=True)
        elif self.request.from_offline_queue:
            turn = await self._replay_offline(intent, transcript, confidence)
        else:
            turn = await self._handle(intent, transcript, confidence)

        if turn.control is not None:
            self.context.paused = turn.control != "resume"
        # A report still missing its place survives side questions such as "help" or "weather".
        waiting_for_place = (
            self._awaiting_place() and intent != VoiceIntent.CANCEL and not turn.recorded
        )
        if not turn.keep_pending and not waiting_for_place:
            self.context.pending = None
        if turn.incident is not None:
            self.context.incident_id = turn.incident.incident_id
        speech = turn.speech[:1900]
        if speech and intent != VoiceIntent.REPEAT:
            self.context.last_speech = speech
        return AssistantReply(
            transcript=transcript,
            intent=intent.value,
            speech=speech,
            speech_language=self.language,
            ui_view=turn.view,
            ui_tab=turn.tab,
            control=turn.control,
            incident_id=turn.incident.incident_id if turn.incident else None,
            incident_location=turn.incident.reported_location if turn.incident else None,
            report_recorded=turn.recorded,
            context=self.context,
        )

    async def _replay_offline(
        self, intent: VoiceIntent, transcript: str, confidence: float
    ) -> _Turn:
        # A field officer spoke this with no signal, so keep anything that was not a command.
        if intent == VoiceIntent.REPORT_HAZARD or (
            intent == VoiceIntent.UNKNOWN and len(transcript) >= 5
        ):
            incident = await self.record_report(transcript, confidence, None)
            return _Turn(incident=incident, recorded=True)
        return _Turn()

    async def _handle(self, intent: VoiceIntent, transcript: str, confidence: float) -> _Turn:
        if (
            self._awaiting_place()
            and intent in {VoiceIntent.UNKNOWN, VoiceIntent.REPORT_HAZARD, VoiceIntent.CONFIRM}
            and len(transcript.split()) <= MAX_PLACE_WORDS
        ):
            return await self._answer_place(intent, transcript)
        match intent:
            case VoiceIntent.SILENCE:
                return _Turn(keep_pending=True)
            case VoiceIntent.UNKNOWN:
                return self._unknown(transcript)
            case VoiceIntent.REPORT_HAZARD:
                return await self._report(transcript, confidence)
            case VoiceIntent.APPROVE | VoiceIntent.REJECT:
                return await self._ask_decision(intent, confidence)
            case VoiceIntent.CONFIRM:
                return await self._confirm(transcript, confidence)
            case VoiceIntent.CANCEL:
                return self._cancel()
            case VoiceIntent.SKIP:
                return await self._skip()
            case VoiceIntent.READ_PENDING | VoiceIntent.SHOW_APPROVALS:
                return await self._read_pending()
            case VoiceIntent.READ_BRIEFING:
                return await self._briefing(await self._current_incident())
            case VoiceIntent.LATEST_INCIDENT:
                return await self._briefing(await self._latest_incident())
            case VoiceIntent.LIST_INCIDENTS:
                return await self._list_incidents()
            case VoiceIntent.ANALYZE_INCIDENT:
                return await self._analyze()
            case VoiceIntent.WEATHER:
                return await self._weather()
            case VoiceIntent.NEARBY_HELP:
                return await self._nearby()
            case VoiceIntent.REPEAT:
                return _Turn(
                    speech=self.context.last_speech
                    or self._say("I have not said anything yet.", "ఇంకా ఏమీ చెప్పలేదు."),
                    keep_pending=True,
                )
            case _:
                return self._simple(intent)

    def _simple(self, intent: VoiceIntent) -> _Turn:
        say = self._say
        match intent:
            case VoiceIntent.OPEN_OVERVIEW:
                return _Turn(
                    speech=say("Opening overview.", "ఓవర్‌వ్యూ తెరుస్తున్నాను."), view="overview"
                )
            case VoiceIntent.OPEN_VOICE:
                return _Turn(
                    speech=say("Opening voice page.", "వాయిస్ పేజీ తెరుస్తున్నాను."), view="voice"
                )
            case VoiceIntent.OPEN_MAP:
                return _Turn(speech=say("Opening the map.", "మ్యాప్ తెరుస్తున్నాను."), view="map")
            case VoiceIntent.SHOW_AGENTS:
                return _Turn(
                    speech=say("Here is the hero team.", "ఇదిగో హీరోల టీమ్."),
                    view="team",
                )
            case VoiceIntent.SHOW_ROUTES:
                return _Turn(
                    speech=say(
                        "Showing routes and knock-on risks.", "మార్గాలు, ప్రమాదాలు చూపిస్తున్నాను."
                    ),
                    view="map",
                    tab="cascade",
                )
            case VoiceIntent.SPEAK_ENGLISH:
                return _Turn(speech="I will speak English.")
            case VoiceIntent.SPEAK_TELUGU:
                return _Turn(
                    speech=say(
                        "Telugu speech is not available on this device right now. "
                        "You can still speak to me in Telugu.",
                        "ఇకపై తెలుగులో మాట్లాడతాను.",
                    )
                )
            case VoiceIntent.PAUSE:
                return _Turn(
                    speech=say(
                        "Paused. Say wake up when you need me.",
                        "ఆపాను. మళ్ళీ కావాలంటే మేలుకో అనండి.",
                    ),
                    control="pause",
                )
            case VoiceIntent.RESUME:
                return _Turn(speech=say("I am listening.", "వింటున్నాను."), control="resume")
            case VoiceIntent.EXIT:
                return _Turn(speech=say("Goodbye.", "సెలవు."), control="exit")
            case _:
                return _Turn(speech=self._help_text())

    def _help_text(self) -> str:
        if self.is_hq:
            return self._say(
                "Describe any hazard and I will analyse it. You can also say: latest incident, "
                "what is pending, approve, reject, show routes, weather, "
                "nearest hospital, or pause.",
                "ఏదైనా ప్రమాదం గురించి చెప్పండి, నేను విశ్లేషిస్తాను. ఇంకా: తాజా రిపోర్ట్, పెండింగ్, అప్రూవ్, "
                "రిజెక్ట్, రూట్స్, వాతావరణం, దగ్గర ఆసుపత్రి, లేదా పాజ్ అని చెప్పవచ్చు.",  # noqa: E501
            )
        return self._say(
            "Describe the hazard and I will send it to headquarters. You can also say: "
            "nearest hospital, weather, updates, repeat, or pause.",
            "ప్రమాదం గురించి చెప్పండి, నేను హెడ్‌క్వార్టర్స్‌కు పంపుతాను. ఇంకా: దగ్గర ఆసుపత్రి, వాతావరణం, "
            "అప్‌డేట్స్, రిపీట్, లేదా పాజ్ అని చెప్పవచ్చు.",
        )

    # --- Reports -------------------------------------------------------------------------

    def _unknown(self, transcript: str) -> _Turn:
        # HQ rooms are noisy: stay quiet. In the field a missed report is worse, so ask.
        if self.is_hq or len(transcript.split()) < 3:
            return _Turn(keep_pending=True)
        self.context.pending = PendingConfirmation(
            kind="send_report",
            transcript=transcript,
            expires_at=datetime.now(UTC) + CONFIRMATION_WINDOW,
        )
        return _Turn(
            speech=self._say(
                f"I heard: {transcript[:200]}. Say confirm to send it to headquarters, or cancel.",
                f"నేను విన్నది: {transcript[:200]}. పంపడానికి కన్ఫర్మ్ అనండి, లేదా క్యాన్సిల్ అనండి.",
            ),
            keep_pending=True,
        )

    def _awaiting_place(self) -> bool:
        pending = self.context.pending
        return (
            pending is not None
            and pending.kind == "report_location"
            and pending.expires_at >= datetime.now(UTC)
        )

    async def _answer_place(self, intent: VoiceIntent, answer: str) -> _Turn:
        pending = self.context.pending
        if pending is None or not pending.transcript:
            return _Turn()
        place = None if intent == VoiceIntent.CONFIRM else place_answer(answer)
        if not place:
            return self._ask_place(pending.transcript, pending.report_confidence, None)
        return await self._report(pending.transcript, pending.report_confidence, place)

    def _ask_place(self, transcript: str, confidence: float, unknown: str | None) -> _Turn:
        self.context.pending = PendingConfirmation(
            kind="report_location",
            transcript=transcript,
            report_confidence=confidence,
            expires_at=datetime.now(UTC) + LOCATION_WINDOW,
        )
        if unknown:
            speech = self._say(
                f"I could not find {unknown[:80]} on the map. Which town is it in or near?",
                f"{unknown[:80]} మ్యాప్‌లో కనిపించలేదు. ఏ ఊరు లేదా దగ్గరి పట్టణం చెప్పండి.",
            )
        else:
            speech = self._say(
                "I heard your report, but I do not know where it is. Say the town or area.",
                "మీ రిపోర్ట్ విన్నాను, కానీ అది ఎక్కడో తెలియదు. ఊరు లేదా ప్రాంతం పేరు చెప్పండి.",
            )
        return _Turn(speech=speech, keep_pending=True)

    async def _report(
        self, transcript: str, confidence: float, place_name: str | None = None
    ) -> _Turn:
        try:
            incident = await self.record_report(transcript, confidence, place_name)
        except LocationNeededError as exc:
            return self._ask_place(transcript, confidence, exc.unknown_place)
        self.context.skipped_approval_ids = []
        if self.is_hq:
            turn = await self._briefing(incident)
            turn.recorded = True
            return turn

        aid = await self._nearest_aid(incident)
        place = short_place(incident.reported_location)
        nearest = (
            self._say(f" Nearest help: {aid}.", f" దగ్గరలోని సహాయం: {aid}.") if aid else ""
        )
        return _Turn(
            speech=self._say(
                f"Report sent to headquarters for {place}.{nearest}",
                f"{place} రిపోర్ట్ హెడ్‌క్వార్టర్స్‌కు పంపాను.{nearest}",
            ),
            incident=incident,
            recorded=True,
        )

    # --- Decisions -----------------------------------------------------------------------

    async def _ask_decision(self, intent: VoiceIntent, confidence: float) -> _Turn:
        if not self.can_decide:
            return self._not_allowed()
        if self._heard_poorly(confidence):
            return self._say_again()
        incident, waiting = await self._waiting_approvals()
        if incident is None or not waiting:
            return self._nothing_pending(incident)

        item = waiting[0]
        decision = (
            ApprovalDecision.APPROVED
            if intent == VoiceIntent.APPROVE
            else ApprovalDecision.REJECTED
        )
        self.context.pending = PendingConfirmation(
            kind="approval",
            approval_id=item.approval_id,
            decision=decision,
            expires_at=datetime.now(UTC) + CONFIRMATION_WINDOW,
        )
        place = short_place(incident.reported_location)
        verb_en = "approve" if intent == VoiceIntent.APPROVE else "reject"
        verb_te = "ఆమోదించాలా" if intent == VoiceIntent.APPROVE else "తిరస్కరించాలా"
        return _Turn(
            speech=self._say(
                f"You want to {verb_en} this for {place}: {spoken_action(item, incident)}. "
                "Say confirm, or cancel.",
                f"{place} కోసం ఈ చర్యను {verb_te}: {spoken_action(item, incident)}. "
                "కన్ఫర్మ్ అనండి, లేదా క్యాన్సిల్ అనండి.",
            ),
            incident=incident,
            view="map",
            tab="approvals",
            keep_pending=True,
        )

    async def _confirm(self, transcript: str, confidence: float) -> _Turn:
        pending = self.context.pending
        if pending is None or pending.expires_at < datetime.now(UTC):
            return _Turn(
                speech=self._say(
                    "There is nothing to confirm.", "కన్ఫర్మ్ చేయడానికి ఏమీ లేదు."
                )
            )
        if self._heard_poorly(confidence):
            return self._say_again()
        if pending.kind == "send_report" and pending.transcript:
            return await self._report(pending.transcript, confidence)
        if pending.approval_id is None or pending.decision is None or not self.can_decide:
            return self._not_allowed()

        try:
            decided = await self.workflow.decide_approval(
                self.session,
                pending.approval_id,
                ApprovalDecisionInput(
                    decision=pending.decision,
                    decision_reason=(
                        f"Voice decision by {self.user.full_name}, confirmed aloud: "
                        f'"{transcript[:200]}"'
                    ),
                ),
                reviewer_id=self.user.username,
            )
        except (ConflictError, ResourceNotFoundError):
            return _Turn(
                speech=self._say(
                    "That action was already decided.", "ఆ చర్యపై ఇప్పటికే నిర్ణయం తీసుకున్నారు."
                )
            )

        approved = decided.decision == ApprovalDecision.APPROVED
        self.context.incident_id = decided.incident_id
        done = self._say(
            "Approved and logged." if approved else "Rejected and logged.",
            "ఆమోదించి నమోదు చేశాను." if approved else "తిరస్కరించి నమోదు చేశాను.",
        )
        incident, waiting = await self._waiting_approvals(only_current=True)
        return _Turn(
            speech=f"{done} {self._next_action_text(waiting, incident)}",
            incident=incident,
            view="map",
            tab="approvals",
        )

    def _cancel(self) -> _Turn:
        if self.context.pending is None:
            return _Turn(speech=self._say("Okay. Nothing changed.", "సరే. ఏమీ మారలేదు."))
        return _Turn(
            speech=self._say("Cancelled. Nothing was changed.", "రద్దు చేశాను. ఏమీ మారలేదు.")
        )

    async def _skip(self) -> _Turn:
        if not self.can_decide:
            return _Turn()
        incident, waiting = await self._waiting_approvals()
        if waiting:
            self.context.skipped_approval_ids.append(waiting[0].approval_id)
            waiting = waiting[1:]
        return _Turn(
            speech=self._next_action_text(waiting, incident), incident=incident, tab="approvals"
        )

    async def _read_pending(self) -> _Turn:
        self.context.skipped_approval_ids = []
        incident, waiting = await self._waiting_approvals()
        if incident is None or not waiting:
            return self._nothing_pending(incident)
        place = short_place(incident.reported_location)
        return _Turn(
            speech=f"{place}. {self._next_action_text(waiting, incident)}",
            incident=incident,
            view="map",
            tab="approvals",
        )

    def _next_action_text(self, waiting: list[Approval], incident: Incident | None) -> str:
        if not waiting or incident is None:
            return self._say("No more actions are waiting.", "ఇంకే చర్యలు పెండింగ్‌లో లేవు.")
        summary = spoken_action(waiting[0], incident)
        count = len(waiting)
        if not self.can_decide:
            return self._say(
                f"{count} actions are waiting for headquarters.",
                f"{count} చర్యలు హెడ్‌క్వార్టర్స్ నిర్ణయం కోసం ఉన్నాయి.",
            )
        noun = "action needs" if count == 1 else "actions need"
        return self._say(
            f"{count} {noun} your decision. Next: {summary}. Say approve, reject, or skip.",
            f"{count} చర్యలకు మీ నిర్ణయం కావాలి. తదుపరి: {summary}. "
            "అప్రూవ్, రిజెక్ట్, లేదా స్కిప్ అనండి.",
        )

    def _nothing_pending(self, incident: Incident | None) -> _Turn:
        return _Turn(
            speech=self._say("No actions are waiting.", "పెండింగ్ చర్యలు ఏమీ లేవు."),
            incident=incident,
        )

    def _not_allowed(self) -> _Turn:
        return _Turn(
            speech=self._say(
                "Only headquarters can make that decision.",
                "ఆ నిర్ణయం హెడ్‌క్వార్టర్స్ మాత్రమే తీసుకోగలదు.",
            )
        )

    def _heard_poorly(self, confidence: float) -> bool:
        return self.request.audio_base64 is not None and confidence < MIN_DECISION_CONFIDENCE

    def _say_again(self) -> _Turn:
        return _Turn(
            speech=self._say(
                "I did not hear that clearly. Please say it again.",
                "సరిగ్గా వినపడలేదు. దయచేసి మళ్ళీ చెప్పండి.",
            ),
            keep_pending=True,
        )

    # --- Incidents -----------------------------------------------------------------------

    async def _latest_incident(self) -> Incident | None:
        rows = await self.incidents.list_incidents(self.session, limit=1)
        return rows[0] if rows else None

    async def _current_incident(self) -> Incident | None:
        if self.context.incident_id is not None:
            try:
                return await self.incidents.get_incident(self.session, self.context.incident_id)
            except ResourceNotFoundError:
                self.context.incident_id = None
        return await self._latest_incident()

    async def _detail(self, incident: Incident) -> IncidentDetailResponse:
        return await self.incidents.get_incident_detail(self.session, incident.incident_id)

    async def _waiting_approvals(
        self, *, only_current: bool = False
    ) -> tuple[Incident | None, list[Approval]]:
        """Undecided actions for the open incident, else for the newest one that has any."""
        candidates: list[Incident] = []
        current = await self._current_incident()
        if current is not None:
            candidates.append(current)
        if not only_current:
            candidates += [
                i
                for i in await self.incidents.list_incidents(self.session)
                if i.status == IncidentStatus.AWAITING_APPROVAL
                and (current is None or i.incident_id != current.incident_id)
            ]
        skipped = set(self.context.skipped_approval_ids)
        for incident in candidates:
            detail = await self._detail(incident)
            waiting = [
                a
                for a in detail.approvals
                if a.decision == ApprovalDecision.PENDING and a.approval_id not in skipped
            ]
            if waiting:
                return incident, waiting
        return current, []

    async def _briefing(self, incident: Incident | None) -> _Turn:
        if incident is None:
            return _Turn(speech=self._say("There are no incidents yet.", "ఇంకా రిపోర్టులు లేవు."))
        place = short_place(incident.reported_location)
        if not self.is_hq:
            return _Turn(speech=self._status_line(incident), incident=incident)

        detail = await self._detail(incident)
        self.context.incident_id = incident.incident_id
        if detail.intelligence is None:
            speech = self._say(
                f"Report from {place}: {incident.description[:300]}. "
                "It has not been analysed. Say analyse to start.",
                f"{place} నుండి రిపోర్ట్: {incident.description[:300]}. "
                "ఇంకా విశ్లేషించలేదు. మొదలుపెట్టడానికి అనలైజ్ అనండి.",
            )
            return _Turn(speech=speech, incident=incident, view="map", tab="swarm")

        assets = sum(1 for a in detail.intelligence.exposed_assets if a.within_hazard_buffer)
        hazard = incident.hazard_type.value.replace("_", " ")
        waiting = [a for a in detail.approvals if a.decision == ApprovalDecision.PENDING]
        speech = self._say(
            f"{hazard} at {place}, severity {incident.severity.value}. "
            f"{assets} facilities are in the risk area.",
            f"{place} వద్ద {hazard}, తీవ్రత {incident.severity.value}. "
            f"ప్రమాద పరిధిలో {assets} సదుపాయాలు ఉన్నాయి.",
        )
        return _Turn(
            speech=f"{speech} {self._next_action_text(waiting, incident)}",
            incident=incident,
            view="map",
            tab="approvals" if waiting else "swarm",
        )

    def _status_line(self, incident: Incident) -> str:
        place = short_place(incident.reported_location)
        english, telugu = {
            IncidentStatus.COORDINATED: ("approved by headquarters", "హెడ్‌క్వార్టర్స్ ఆమోదించింది"),
            IncidentStatus.AWAITING_APPROVAL: (
                "analysed, waiting for a decision",
                "విశ్లేషణ పూర్తైంది, నిర్ణయం కోసం వేచి ఉంది",
            ),
        }.get(incident.status, ("received by headquarters", "హెడ్‌క్వార్టర్స్‌కు చేరింది"))
        return self._say(f"{place}: {english}.", f"{place}: {telugu}.")

    async def _list_incidents(self) -> _Turn:
        rows = await self.incidents.list_incidents(self.session)
        if not rows:
            return await self._briefing(None)
        waiting = sum(1 for i in rows if i.status == IncidentStatus.AWAITING_APPROVAL)
        latest = " ".join(self._status_line(i) for i in rows[:3])
        return _Turn(
            speech=self._say(
                f"{len(rows)} incidents, {waiting} waiting for a decision. Latest: {latest}",
                f"{len(rows)} రిపోర్టులు, {waiting} నిర్ణయం కోసం ఉన్నాయి. తాజావి: {latest}",
            ),
            view="map" if self.is_hq else None,
        )

    async def _analyze(self) -> _Turn:
        if not self.is_hq:
            return self._not_allowed()
        incident = await self._current_incident()
        if incident is None:
            return await self._briefing(None)
        detail = await self._detail(incident)
        if detail.intelligence is None:
            await self.workflow.analyze_existing_incident(
                self.session, incident.incident_id, actor_id=self.user.username
            )
        return await self._briefing(incident)

    # --- Surroundings --------------------------------------------------------------------

    async def _nearest_aid(self, incident: Incident | None = None) -> str:
        coords = incident.coordinates if incident else self.request.coordinates
        if coords is None:
            return ""
        assets = await fetch_live_osm_infrastructure(
            coords, radius_meters=4500, settings=self.settings
        )
        names = [
            f"{a.name.replace(' [OSM Live]', '')}, {a.distance_km} km"
            for a in assets
            if a.asset_type in _AID_TYPES
        ]
        return "; ".join(names[:2])

    def _position_unknown(self) -> _Turn:
        return _Turn(
            speech=self._say(
                "I do not know where you are. Please turn on location.",
                "మీరు ఎక్కడ ఉన్నారో తెలియదు. దయచేసి లొకేషన్ ఆన్ చేయండి.",
            )
        )

    async def _nearby(self) -> _Turn:
        if self.request.coordinates is None:
            return self._position_unknown()
        aid = await self._nearest_aid()
        if not aid:
            return _Turn(
                speech=self._say(
                    "I could not find mapped help near you.", "దగ్గరలో సహాయ కేంద్రాలు కనుగొనలేకపోయాను."
                )
            )
        return _Turn(speech=self._say(f"Nearest help: {aid}.", f"దగ్గరలోని సహాయం: {aid}."))

    async def _weather(self) -> _Turn:
        point = self.request.coordinates
        if point is None:
            return self._position_unknown()
        weather = await fetch_point_weather_live(
            point.latitude, point.longitude, settings=self.settings
        )
        # The feed returns placeholder numbers when offline; never read those out as fact.
        if not weather.get("is_live"):
            return _Turn(
                speech=self._say(
                    "Live weather is not available right now.", "ప్రస్తుతం వాతావరణ సమాచారం అందుబాటులో లేదు."
                )
            )
        return _Turn(
            speech=self._say(
                f"{weather['temperature_c']} degrees, rain {weather['precipitation_mm']} "
                f"millimetres, wind {weather['wind_speed_kmh']} kilometres per hour.",
                f"ఉష్ణోగ్రత {weather['temperature_c']} డిగ్రీలు, వర్షం {weather['precipitation_mm']} "
                f"మిల్లీమీటర్లు, గాలి గంటకు {weather['wind_speed_kmh']} కిలోమీటర్లు.",
            )
        )
