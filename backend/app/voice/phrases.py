"""Short wording for things that are said aloud. The screen still shows every detail."""

import re

from app.schemas.enums import HazardType, SeverityLevel
from app.schemas.incident import Incident

# English, Telugu
HAZARDS: dict[HazardType, tuple[str, str]] = {
    HazardType.FLOOD: ("Flood", "వరద"),
    HazardType.URBAN_WATERLOGGING: ("Waterlogging", "నీటి ముంపు"),
    HazardType.DAM_CANAL_OVERFLOW: ("Canal or dam overflow", "కాలువ పొంగింది"),
    HazardType.CYCLONE: ("Cyclone", "తుఫాను"),
    HazardType.COASTAL_SURGE: ("Storm surge", "ఉప్పెన"),
    HazardType.LANDSLIDE: ("Landslide", "కొండచరియలు"),
    HazardType.ROAD_DISRUPTION: ("Road blocked", "రోడ్డు సమస్య"),
    HazardType.POWER_OUTAGE: ("Power failure", "కరెంట్ సమస్య"),
    HazardType.PUBLIC_SAFETY: ("Public safety problem", "ప్రజా భద్రత సమస్య"),
    HazardType.MULTI_HAZARD: ("Several dangers", "పలు ప్రమాదాలు"),
    HazardType.OTHER: ("Incident", "ప్రమాదం"),
}
SEVERITIES: dict[SeverityLevel, tuple[str, str]] = {
    SeverityLevel.LOW: ("low", "తక్కువ"),
    SeverityLevel.MODERATE: ("moderate", "మధ్యస్థం"),
    SeverityLevel.HIGH: ("high", "ఎక్కువ"),
    SeverityLevel.CRITICAL: ("critical", "అత్యంత తీవ్రం"),
}
JOINT_CHECK, JOINT_CHECK_TELUGU = "a joint field check", "ఉమ్మడి తనిఖీ"
_HEADLINE_MIN_WORDS = 4
_HEADLINE_BREAK = re.compile(
    r"[;,]\s|\s(?:to|and|so|for|because|due|ensuring|while|until)\s", re.IGNORECASE
)


def short_place(location: str) -> str:
    """Geocoder labels run to a full postal address; two parts are enough to say aloud."""
    parts = [part.strip() for part in location.split(",")[:2]]
    if len(parts) == 2 and parts[1].lower().startswith(parts[0].lower()):
        return parts[0]  # "Vijayawada, Vijayawada Urban"
    return ", ".join(parts)


def town_name(location: str) -> str:
    """Only the town or landmark, unless that is just a house number."""
    first = location.split(",")[0].strip()
    return first if len(re.findall(r"[^\W\d_]", first)) >= 3 else short_place(location)


def full_action(summary: str, incident: Incident) -> str:
    """Everything an official is about to decide on, without the repeated address."""
    text = summary.replace(incident.reported_location, short_place(incident.reported_location))
    text = text.strip().removeprefix("Approve ").rstrip(". ")
    joint = re.fullmatch(rf"({JOINT_CHECK}) of the .+? at .+? by (.+)", text)
    if joint:
        teams = re.sub(r" (?:intelligence|administration)\b", "", joint.group(2)).split(", ")
        listed = " and ".join([", ".join(teams[:-1]), teams[-1]] if len(teams) > 1 else teams)
        return f"{joint.group(1)} by the {listed} team{'s' if len(teams) > 1 else ''}"
    return text


def headline(summary: str, incident: Incident) -> str:
    """The start of an action. The whole of it is read out before anyone can confirm it."""
    text = full_action(summary, incident)
    if text.startswith(JOINT_CHECK):
        return JOINT_CHECK
    for cut in _HEADLINE_BREAK.finditer(text):
        if len(text[: cut.start()].split()) >= _HEADLINE_MIN_WORDS:
            return text[: cut.start()]
    return text
