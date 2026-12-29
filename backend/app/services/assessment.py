"""Turns what is known about one incident into its proposed action and evidence score."""

import re
from collections.abc import Sequence
from typing import Any

from app.core.logging import get_logger
from app.schemas.enums import Department, HazardType
from app.schemas.incident import Incident
from app.security.sanitization import sanitize_untrusted_text
from app.services.claim_check import unreported_claims

logger = get_logger(__name__)

# What each department may propose. The model words the action; it cannot widen this.
ACTION_SCOPE: dict[str, str] = {
    Department.CYCLONE_INTELLIGENCE.value: "checking official cyclone, wind and rain warnings",
    Department.COASTAL_INTELLIGENCE.value: "checking tide and storm-surge danger on the coast",
    Department.WATER_RESOURCES.value: "a field check of canal, drain, river or dam water levels",
    Department.MUNICIPAL_ADMINISTRATION.value: "drainage, pumping or preparing a relief shelter",
    Department.TRANSPORT_AND_ROADS.value: "road checks, traffic diversion or road closure",
    Department.HOME_AND_PUBLIC_SAFETY.value: "sending police, fire or rescue teams",
    Department.HEALTH_INTELLIGENCE.value: "ambulance access and hospital readiness",
    Department.ENERGY_INTELLIGENCE.value: "power line and substation safety",
}

_WATER_HAZARDS = {
    HazardType.FLOOD,
    HazardType.URBAN_WATERLOGGING,
    HazardType.DAM_CANAL_OVERFLOW,
    HazardType.COASTAL_SURGE,
    HazardType.CYCLONE,
}
# The team that must answer first; mixed or unclear hazards have no single lead.
LEAD_DEPARTMENT: dict[HazardType, Department] = {
    HazardType.FLOOD: Department.WATER_RESOURCES,
    HazardType.DAM_CANAL_OVERFLOW: Department.WATER_RESOURCES,
    HazardType.URBAN_WATERLOGGING: Department.MUNICIPAL_ADMINISTRATION,
    HazardType.CYCLONE: Department.CYCLONE_INTELLIGENCE,
    HazardType.COASTAL_SURGE: Department.COASTAL_INTELLIGENCE,
    HazardType.LANDSLIDE: Department.HOME_AND_PUBLIC_SAFETY,
    HazardType.PUBLIC_SAFETY: Department.HOME_AND_PUBLIC_SAFETY,
    HazardType.ROAD_DISRUPTION: Department.TRANSPORT_AND_ROADS,
    HazardType.POWER_OUTAGE: Department.ENERGY_INTELLIGENCE,
}
_WIND_HAZARDS = {HazardType.CYCLONE, HazardType.COASTAL_SURGE}

# Too common to prove that an action is about this incident.
_GENERIC_WORDS = {
    "road", "bridge", "canal", "drain", "river", "water", "hospital", "school", "station",
    "police", "fire", "power", "substation", "shelter", "waterway", "facility", "medical",
    "mapped", "grid", "live", "urban", "district", "india", "andhra", "pradesh", "government",
    "general", "sector", "near", "arterial", "simulated", "corridor", "emergency", "relief",
    "health", "centre", "center", "stream", "main", "street", "field", "active", "voice",
}


def involves_water(hazard: HazardType) -> bool:
    return hazard in _WATER_HAZARDS or hazard == HazardType.MULTI_HAZARD


def clean_name(name: str) -> str:
    return re.sub(r"\s*[\[(](?:OSM Live|OSM|Simulated Ref)[\])]", "", name).strip()


def short_location(location: str) -> str:
    return ", ".join(part.strip() for part in location.split(",")[:2])


def action_instructions(department: str) -> str:
    """The end of a specialist prompt. ACTION comes first so a length limit cannot cut it."""
    scope = ACTION_SCOPE.get(department, "a field check")
    return (
        "Reply in exactly this form:\n"
        f"ACTION: one order of 8 to 25 words, only about {scope}. It must answer this report "
        "and name its location or one listed asset. Do not invent places, teams or numbers. Never "
        "state a breach, collapse, damage, fire or injured people unless the report says so.\n"
        "RISK: two short sentences: the specific risk for your department, then what is unknown."
    )


def split_reply(text: str) -> tuple[str | None, str]:
    """Separate the proposed action from the risk assessment in a model's reply."""
    plain = text.replace("**", "").strip()
    match = re.search(r"ACTION\s*:\s*(.+?)(?=\n|\bRISK\s*:|$)", plain, re.IGNORECASE | re.DOTALL)
    action = match.group(1).strip() if match else None
    rest = plain[: match.start()] + plain[match.end() :] if match else plain
    risk = re.sub(r"\bRISK\s*:\s*", "", rest, flags=re.IGNORECASE).strip()
    return action or None, risk or plain


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[^\W\d_]{4,}", text.lower()) if w not in _GENERIC_WORDS}


def _is_usable(action: str, incident: Incident, assets: Sequence[dict[str, Any]]) -> bool:
    """Accept model wording only if it is one short order about this place."""
    if not 5 <= len(action.split()) <= 40 or len(action) > 300:
        return False
    if re.search(r"https?:|[<>{}\[\]`]", action) or sanitize_untrusted_text(action)[1]:
        return False
    known = _words(incident.reported_location)
    for asset in assets:
        known |= _words(clean_name(str(asset.get("name", ""))))
    return bool(known & _words(action))


def _written_action(
    department: Department, incident: Incident, own_assets: Sequence[dict[str, Any]]
) -> str:
    """Compose the action from the incident's own facts when no usable model wording exists."""
    place = short_location(incident.reported_location)
    hazard = incident.hazard_type
    label = "reported hazard" if hazard == HazardType.OTHER else hazard.value.replace("_", " ")
    wet = involves_water(hazard)
    target = (
        f"{clean_name(str(own_assets[0]['name']))}, {own_assets[0].get('distance_km', '?')} km away"
        if own_assets
        else None
    )
    match department:
        case Department.CYCLONE_INTELLIGENCE:
            check = (
                "wind and rain warnings" if hazard in _WIND_HAZARDS else "rain warnings that could"
                f" worsen the {label}"
            )
            return f"Check the latest official {check} for {place}"
        case Department.COASTAL_INTELLIGENCE:
            return f"Check whether tide or storm surge can affect the {label} at {place}"
        case Department.WATER_RESOURCES:
            task = "measure the water level" if wet else f"check for damage from the {label}"
            return f"Send a field engineer to {task} at {target or place}"
        case Department.MUNICIPAL_ADMINISTRATION:
            if own_assets and own_assets[0].get("asset_type") == "relief_shelter":
                return f"Prepare {target} as a relief shelter for people near {place}"
            task = "clear drains and place pumps" if wet else "find and prepare a relief shelter"
            return f"Send a ward team to {task} near {target or place}"
        case Department.TRANSPORT_AND_ROADS:
            danger = "flooding" if wet else f"the {label}"
            return f"Check {target or f'roads around {place}'} for {danger} and divert traffic"
        case Department.HOME_AND_PUBLIC_SAFETY:
            source = f" from {target}" if target else ""
            return f"Send a rescue team{source} to assess the {label} at {place}"
        case Department.HEALTH_INTELLIGENCE:
            where = target or f"the nearest hospital to {place}"
            return f"Confirm ambulances can reach {where}, and that its backup power works"
        case Department.ENERGY_INTELLIGENCE:
            threat = "flood water" if wet else f"the {label}"
            return f"Check {target or f'power lines around {place}'} for danger from {threat}"
        case _:
            return f"Send an official to verify the {label} at {place}"


def propose_action(
    department: Department,
    incident: Incident,
    own_assets: Sequence[dict[str, Any]],
    nearby_assets: Sequence[dict[str, Any]],
    model_action: str | None,
) -> str:
    if model_action:
        action = model_action.strip().strip("\"'").rstrip(".")
        if _is_usable(action, incident, nearby_assets):
            unreported = unreported_claims(action, incident, nearby_assets)
            if not unreported:
                return action
            logger.warning(
                "ai_action_replaced", department=department.value, unreported=unreported
            )
    return _written_action(department, incident, own_assets)


# Points for each kind of evidence, out of 100. The last 20 need an official's field check,
# so an unverified assessment can never score above 80%.
_MAP, _WEATHER, _REPORT, _AI = 30, 20, 20, 10


def evidence_score(
    *,
    incident: Incident,
    map_quality: float,
    weather: dict[str, Any] | None = None,
    ai_written: bool | None = None,
) -> tuple[float, str]:
    """How much evidence backs a finding, and that reasoning in words.

    This measures the evidence at hand. It is not a probability that the finding is right.
    `ai_written` is None for steps that never use a model; their other points are scaled up.
    """
    map_text = (
        "live map data for this department"
        if map_quality >= 1
        else "live map data, but nothing mapped for this department"
        if map_quality >= 0.5
        else "sample map data only"
        if map_quality > 0
        else "no map data"
    )
    live_weather = bool(weather and weather.get("is_live"))
    supports = live_weather and _weather_supports(incident.hazard_type, weather or {})
    weather_text = (
        "live weather supports the report"
        if supports
        else "live weather neither confirms nor rules it out"
        if live_weather
        else "no live weather"
    )
    points = (
        _MAP * map_quality
        + _WEATHER * (1.0 if supports else 0.5 if live_weather else 0.0)
        + _REPORT * incident.confidence
    )
    possible = _MAP + _WEATHER + _REPORT
    parts = [map_text, weather_text, f"report clarity {round(incident.confidence * 100)}%"]
    if ai_written is not None:
        points += _AI if ai_written else 0
        parts.append("assessed by AI" if ai_written else "AI unavailable, basic rules used")
    else:
        points *= (possible + _AI) / possible
    score = round(points / 100, 2)
    return score, f"Evidence: {', '.join(parts)}. Not yet checked by an official."


def _weather_supports(hazard: HazardType, weather: dict[str, Any]) -> bool:
    raining = max(weather.get("precipitation_mm") or 0, weather.get("next_3h_rain_mm") or 0) >= 2
    windy = max(weather.get("wind_speed_kmh") or 0, weather.get("wind_gusts_kmh") or 0) >= 50
    if hazard in _WIND_HAZARDS:
        return windy
    if hazard in {HazardType.POWER_OUTAGE, HazardType.MULTI_HAZARD}:
        return raining or windy
    return raining and hazard in (_WATER_HAZARDS | {HazardType.LANDSLIDE})
