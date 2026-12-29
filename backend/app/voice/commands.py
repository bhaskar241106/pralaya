# ruff: noqa: E501  (phrase tables read better on one line)
"""Spoken command understanding for hands-free operation (Telugu, English, Tenglish).

Deterministic by design: approvals are consequential, so the same words must always
produce the same intent. Telugu entries include English words as speech-to-text writes
them in Telugu script (for example "approve" heard as "అప్రూవ్").
"""

import re
from enum import StrEnum

from app.schemas.enums import LanguageCode


class VoiceIntent(StrEnum):
    REPORT_HAZARD = "report_hazard"
    APPROVE = "approve"
    REJECT = "reject"
    CONFIRM = "confirm"
    CANCEL = "cancel"
    SKIP = "skip"
    READ_PENDING = "read_pending"
    READ_BRIEFING = "read_briefing"
    REPEAT = "repeat"
    LATEST_INCIDENT = "latest_incident"
    LIST_INCIDENTS = "list_incidents"
    ANALYZE_INCIDENT = "analyze_incident"
    WEATHER = "weather"
    NEARBY_HELP = "nearby_help"
    OPEN_OVERVIEW = "open_overview"
    OPEN_VOICE = "open_voice"
    OPEN_MAP = "open_map"
    SHOW_AGENTS = "show_agents"
    SHOW_ROUTES = "show_routes"
    SHOW_APPROVALS = "show_approvals"
    SPEAK_TELUGU = "speak_telugu"
    SPEAK_ENGLISH = "speak_english"
    PAUSE = "pause"
    RESUME = "resume"
    HELP = "help"
    EXIT = "exit"
    UNKNOWN = "unknown"
    SILENCE = "silence"


# English fragments are regular expressions matched on whole words; Telugu is matched as text.
_HAZARD_EN = (
    r"flood\w*|waterlogg\w*|inundat\w*|submerg\w*|overflow\w*|water (?:is |level )?\w* ?rising|"
    r"rising (?:rapidly|fast)|cyclone\w*|storm\w*|surge|tsunami|landslide\w*|mudslide\w*|"
    r"earthquake\w*|collaps\w*|breach\w*|trapped|stranded|stuck in|drown\w*|buried|injur\w*|"
    r"bleeding|casualt\w*|rescue|evacuat\w*|sos|emergency|need help|help me|on fire|fires?\b|"
    r"spark\w*|electrocut\w*|power (?:cut|outage|failure|line down)|no power|"
    r"(?:road|bridge|route)s? (?:is |are |has been )?(?:blocked|closed|damaged|broken|cut off)|"
    r"tree fell|fallen tree|gas leak|heavy rain\w*|cloudburst|downpour|"
    r"water (?:is |has |was )?(?:entering|entered|coming in\w*|came in\w*|filling|filled)"
)
_HAZARD_TE = (
    "వరద", "మునిగి", "నిండుతోంది", "నిండిపోయింది", "పెరుగుతోంది", "పొంగి", "పొంగుతోంది",
    "తుఫాను", "ఉప్పెన", "కొండచరియ", "భూకంపం", "కూలిపో", "కూలింది", "చిక్కుకు", "గాయ",
    "రక్షించ", "కాపాడ", "ప్రమాదం", "మంటలు", "నీరు నిలిచ", "అత్యవసర", "సహాయం కావాలి",
    "ఫ్లడ్", "సైక్లోన్", "ఎమర్జెన్సీ", "ఓవర్‌ఫ్లో", "ఓవర్ఫ్లో", "కరెంట్ పోయింది", "తెగిపో",
    "భారీ వర్ష", "కుండపోత", "నీళ్లు వస్తున్న", "నీళ్ళు వస్తున్న", "నీరు వస్తోంది",
    "నీళ్లు వచ్చ", "నీళ్ళు వచ్చ", "నీరు వచ్చ", "నీళ్లు చేర", "నీరు చేర",
)

_NEGATION_EN = r"\b(?:not|don'?t|do not|never|no|stop|without|cannot|can'?t|won'?t)\b"
_NEGATION_TE = (
    "వద్దు",
    "వద్దండి",
    "చేయొద్దు",
    "చేయకండి",
    "చేయకు",
    "ఆమోదించకండి",
    "ఆమోదించొద్దు",
    "నిర్ధారించొద్దు",
    "కాదు",
    "ఆమోదించను",
)

_APPROVE_EN = r"\b(?:approve|approved|authori[sz]e|sanction)\b"
_APPROVE_TE = ("ఆమోదించ", "ఆమోదం", "అప్రూవ్")
_REJECT_EN = r"\b(?:reject|rejected|decline|deny|refuse)\b"
_REJECT_TE = ("తిరస్కరించ", "రిజెక్ట్")
# With the ways speech-to-text spells the same word. It only ever answers a question just asked.
_CONFIRM_EN = r"\b(?:con ?firm(?:ed)?|conform(?:ed)?|confom|conferm|confirmo)\b"
_CONFIRM_TE = (
    "నిర్ధారించ", "ధృవీకరించ", "ఖరారు", "కన్ఫర్మ్", "కన్ఫామ్",
    "కన్ఫార్మ్", "కన్ఫమ్", "కాన్ఫర్మ్", "కాన్ఫామ్", "కంఫర్మ్", "కంఫామ్", "కన్ఫ్ర్మ్", "कन्फर्म",
)
_CANCEL_EN = r"\b(?:cancel|never ?mind|forget it|discard)\b"
_CANCEL_TE = ("రద్దు", "క్యాన్సిల్", "క్యాన్సల్", "వద్దు", "వద్దండి")
_QUESTION_DECISION_EN = (
    r"^(?:should|shall|can|could|may|do|does|did|must|would|is|are|was|were|have|has|"
    r"what|which|who|how|why|when|where|whether|am)\b|"
    r"\b(?:should|shall|can|could|may|do|does|did|must|would)\s+(?:i|we)\b|"
    r"\b(?:i|we)\s+(?:should|shall|can|could)\s+(?:approve|confirm|reject)\b|"
    r"\b(?:whether|if)\s+(?:to|i|we)\b"
)
_QUESTION_DECISION_TE = (
    "చేయాలా",
    "చేయొచ్చా",
    "ఆమోదించాలా",
    "నిర్ధారించాలా",
    "తిరస్కరించాలా",
    "ఏది",
    "ఎప్పుడు",
    "ఎందుకు",
    "ఎలా",
)

# Checked in order; the first match wins, so specific phrases come before general ones.
_COMMANDS: tuple[tuple[VoiceIntent, str, tuple[str, ...]], ...] = (
    (
        VoiceIntent.RESUME,
        r"\b(?:wake up|melu?ko+|start listening|resume listening|resume|hello pralaya|hey pralaya)\b",
        ("మేలుకో", "వినడం మొదలు", "వేకప్", "వేక్ అప్"),
    ),
    (
        VoiceIntent.PAUSE,
        r"\b(?:pause|stop listening|go to sleep|sleep mode|be quiet|mute)\b",
        ("వినడం ఆపు", "నిశ్శబ్ద", "పాజ్", "స్టాప్ లిజనింగ్"),
    ),
    (
        VoiceIntent.EXIT,
        r"\b(?:exit|quit|shut ?down|stop agent|close (?:the )?agent)\b",
        ("ఎగ్జిట్", "మూసివేయి", "క్లోజ్ ఏజెంట్"),
    ),
    (
        VoiceIntent.SPEAK_TELUGU,
        r"\b(?:speak|switch to|change to|use|in) telugu\b",
        ("తెలుగులో మాట్లాడు", "తెలుగులో చెప్పు"),
    ),
    (
        VoiceIntent.SPEAK_ENGLISH,
        r"\b(?:speak|switch to|change to|use|in) english\b",
        ("ఇంగ్లీష్‌లో", "ఇంగ్లీషులో", "ఇంగ్లీష్ లో", "స్పీక్ ఇంగ్లీష్"),
    ),
    (
        VoiceIntent.READ_PENDING,
        r"\b(?:what(?:'s| is| needs?)?|read|any|tell me|list)\b.*"
        r"\b(?:pending|approvals?|decisions?|waiting)\b|^pending (?:actions?|approvals?)$",
        ("పెండింగ్", "ఏం ఆమోదించాలి"),
    ),
    (
        VoiceIntent.SHOW_APPROVALS,
        r"\b(?:show|open|go to)\b.*\b(?:approvals?|decisions?|evidence)\b",
        ("అప్రూవల్స్ చూపించు", "ఆమోదాలు చూపించు"),
    ),
    (
        VoiceIntent.SHOW_ROUTES,
        r"\b(?:show|open|go to|read)\b.*\b(?:routes?|cascades?|impacts?|facilities)\b|\bsafe routes?\b",
        ("దారి చూపించు", "మార్గం చూపించు", "రూట్ చూపించు", "రూట్స్"),
    ),
    (
        VoiceIntent.SHOW_AGENTS,
        r"\b(?:show|open|go to)\b.*\b(?:agents?|swarm|findings?|assistant|team|heroe?s?|pipeline|avengers)\b",
        ("టీమ్ చూపించు", "హీరోలను చూపించు", "ఏజెంట్లను చూపించు", "ఏజెంట్స్"),
    ),
    (
        VoiceIntent.OPEN_MAP,
        r"\b(?:show|open|go to)\b.*\b(?:map|command|dashboard|console)\b|^(?:command )?map$",
        ("మ్యాప్", "పటం చూపించు", "డాష్‌బోర్డ్"),
    ),
    (
        VoiceIntent.OPEN_OVERVIEW,
        r"\b(?:show|open|go to|go)\b.*\b(?:overview|home|globe|start page)\b",
        ("హోమ్", "మొదటి పేజీ"),
    ),
    (
        VoiceIntent.OPEN_VOICE,
        r"\b(?:show|open|go to)\b.*\bvoice\b",
        ("వాయిస్ పేజీ", "వాయిస్ ఏజెంట్"),
    ),
    (
        VoiceIntent.ANALYZE_INCIDENT,
        r"\b(?:analy[sz]e|run (?:the )?swarm|run analysis|assess)\b",
        ("విశ్లేషించ", "అనలైజ్"),
    ),
    (
        VoiceIntent.LATEST_INCIDENT,
        r"\b(?:latest|newest|last|most recent)\b.*\b(?:incident|report|alert)\b|^open latest$",
        ("తాజా నివేదిక", "తాజా రిపోర్ట్", "చివరి రిపోర్ట్", "లేటెస్ట్"),
    ),
    (
        VoiceIntent.LIST_INCIDENTS,
        r"\b(?:list|how many|all|any new|read|status of|show)\b.*\b(?:incidents?|reports?|alerts?)\b|"
        r"\b(?:hq|command) (?:updates?|status|decisions?)\b|^(?:updates?|status)$",
        ("ఎన్ని నివేదికలు", "నివేదికలు చెప్పు", "అప్‌డేట్స్", "అప్డేట్స్", "స్టేటస్"),
    ),
    (
        VoiceIntent.NEARBY_HELP,
        r"\b(?:nearest|nearby|closest)\b.*\b(?:hospitals?|help|aid|police|shelters?|fire stations?)\b|"
        r"\bwhere is\b.*\b(?:hospital|shelter|police)\b",
        ("దగ్గరలో ఆసుపత్రి", "దగ్గర ఆసుపత్రి", "ఆసుపత్రి ఎక్కడ", "హాస్పిటల్ ఎక్కడ", "నియరెస్ట్"),
    ),
    (
        VoiceIntent.WEATHER,
        r"\b(?:weather|temperature|rainfall|forecast|wind speed)\b",
        ("వాతావరణం", "ఉష్ణోగ్రత", "వెదర్"),
    ),
    (
        VoiceIntent.READ_BRIEFING,
        r"\b(?:briefing|brief me|situation|summary|summari[sz]e|what happened)\b",
        ("పరిస్థితి", "సారాంశం", "బ్రీఫింగ్"),
    ),
    (
        VoiceIntent.REPEAT,
        r"\b(?:repeat|say (?:that|it) again|once more|pardon)\b",
        ("మళ్ళీ చెప్పు", "మళ్లీ చెప్పు", "రిపీట్"),
    ),
    (VoiceIntent.SKIP, r"^(?:skip|next|later|skip (?:it|this))$", ("స్కిప్", "తర్వాత చూద్దాం")),
    (
        VoiceIntent.HELP,
        r"\b(?:what can i say|voice help|list commands|help commands|commands)\b|^help$",
        ("ఏం చెప్పవచ్చు", "ఏమి చెప్పాలి", "హెల్ప్"),
    ),
)

_REPORT_PREFIX_EN = r"^(?:please )?(?:report(?:ing)?|new report|i want to report|record (?:a )?report)\b"
_REPORT_PREFIX_TE = ("రిపోర్ట్ చేయ", "నివేదించ", "ఫిర్యాదు")
# Short utterances are commands; longer ones that mention a hazard describe an event.
_MAX_COMMAND_WORDS = 7
_YIELDS_TO_HAZARD = {
    VoiceIntent.EXIT,
    VoiceIntent.PAUSE,
    VoiceIntent.RESUME,
    VoiceIntent.REPEAT,
    VoiceIntent.SKIP,
    VoiceIntent.HELP,
}


def _hit(text: str, english: str, telugu: tuple[str, ...]) -> bool:
    return bool(re.search(english, text)) or any(word in text for word in telugu)


def normalize_utterance(transcript: str) -> str:
    # Speech-to-text sometimes joins two words: "LatestIncident."
    # Telugu is sometimes written with invisible joiners inside a word.
    transcript = re.sub("[\u200b-\u200d]", "", transcript)
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", transcript).lower().replace("’", "'")
    text = re.sub(r"[.,!?;:\"“”।]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def mentions_hazard(transcript: str) -> bool:
    return _hit(normalize_utterance(transcript), rf"\b(?:{_HAZARD_EN})", _HAZARD_TE)


def interpret_command(transcript: str) -> VoiceIntent:
    """Map one utterance to an intent. Anything negated can never approve or confirm."""
    text = normalize_utterance(transcript)
    if not text:
        return VoiceIntent.SILENCE

    if _hit(text, _REPORT_PREFIX_EN, _REPORT_PREFIX_TE) and len(text.split()) > 2:
        return VoiceIntent.REPORT_HAZARD

    hazard = mentions_hazard(text)
    opening = " ".join(text.split()[:3])
    decision_first = _hit(opening, _APPROVE_EN, _APPROVE_TE) or _hit(
        opening, _REJECT_EN, _REJECT_TE
    )
    if hazard and not decision_first and len(text.split()) > _MAX_COMMAND_WORDS:
        return VoiceIntent.REPORT_HAZARD

    # Questions about approvals ("any pending approvals") must not count as an approval.
    for intent, english, telugu in _COMMANDS:
        if intent in {VoiceIntent.READ_PENDING, VoiceIntent.SHOW_APPROVALS} and _hit(
            text, english, telugu
        ):
            return intent

    approve = _hit(text, _APPROVE_EN, _APPROVE_TE)
    reject = _hit(text, _REJECT_EN, _REJECT_TE)
    confirm = _hit(text, _CONFIRM_EN, _CONFIRM_TE)
    if approve or reject or confirm:
        if (
            _hit(text, _CANCEL_EN, _CANCEL_TE)
            or _hit(text, _NEGATION_EN, _NEGATION_TE)
            or (approve and reject)
        ):
            return VoiceIntent.CANCEL
        # "Confirm?" by itself is a rising voice, not a question about what to do.
        only_confirm = confirm and len(text.split()) == 1
        if (transcript.strip().endswith("?") and not only_confirm) or _hit(
            text, _QUESTION_DECISION_EN, _QUESTION_DECISION_TE
        ):
            return VoiceIntent.READ_PENDING
        if confirm:
            return VoiceIntent.CONFIRM
        return VoiceIntent.APPROVE if approve else VoiceIntent.REJECT

    for intent, english, telugu in _COMMANDS:
        if _hit(text, english, telugu):
            # "Fire exit blocked" is a hazard, not a request to close the assistant.
            return VoiceIntent.REPORT_HAZARD if hazard and intent in _YIELDS_TO_HAZARD else intent
    if hazard:
        return VoiceIntent.REPORT_HAZARD
    if _hit(text, _CANCEL_EN, _CANCEL_TE):
        return VoiceIntent.CANCEL
    return VoiceIntent.UNKNOWN


def reply_language(detected: LanguageCode, preferred: LanguageCode | None) -> LanguageCode:
    """Answer in the language the person chose, otherwise in the one they just used."""
    chosen = preferred or detected
    return LanguageCode.ENGLISH if chosen == LanguageCode.ENGLISH else LanguageCode.TELUGU
