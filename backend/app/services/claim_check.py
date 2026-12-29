"""Finds things an AI suggestion states as fact although nobody reported them.

A suggestion may ask someone to look for a danger ("inspect the bank for cracks") or to
prevent one. It may not treat a breach, a collapse or injured people as real unless the
report says so. Risk notes may also warn ("may damage the road", "risk of collapse").
"""

import re
from collections.abc import Sequence
from typing import Any, NamedTuple

from app.schemas.enums import HazardType
from app.schemas.incident import Incident


class _Claim(NamedTuple):
    label: str
    claimed: str  # how a suggestion states it
    reported: str  # how a report, in English or Telugu, may say it
    hazards: frozenset[HazardType] = frozenset()  # hazard types that already mean it


_CLAIMS = tuple(
    _Claim(label, claimed, f"{claimed}|{also_reported}", frozenset(hazards))
    for label, claimed, also_reported, hazards in (
        (
            "breach",
            r"\bbreach\w*|\bburst\w*|\bruptur\w*"
            r"|\b(?:broken|failed) (?:\w+ )?(?:bund|bank|embankment|levee|dam|gate|wall)\b"
            r"|\b(?:bund|bank|embankment|levee|dam|gate) (?:failure|break)\b",
            r"\bbrok\w+|\bbreak\w*|\bcut (?:off|open)|\bgave way" r"|తెగి|తెగిం|గండి(?!పేట|కోట)|బద్దల|పగిలి",
            (),
        ),
        (
            "collapse",
            r"\bcollaps\w*|\bcaved in|\bwashed (?:away|out)|\bdestroyed|\brubble|\bdebris",
            r"\bfell\b|\bfallen|\bfalling|\bgave way|(?<!స్)కూలి|కొట్టుకుపో|కొట్టుకొనిపో|ధ్వంస|శిథిల",
            (HazardType.LANDSLIDE,),
        ),
        (
            "damage",
            r"\bdamage[ds]?\b|\bcrack(?:s|ed)\b",
            r"\bbrok\w+|\bbreach\w*|\bburst|\bcollaps\w*|\bdestroyed|\bwashed (?:away|out)"
            r"|దెబ్బతి|పగుళ్|ధ్వంస|నష్టం|పాడై|డ్యామేజ్|తెగి|కూలిపో",
            (),
        ),
        (
            "injured or dead people",
            r"\binjur\w+|\bwounded|\bcasualt\w+|\bvictims?\b|\bdead\b|\bdeaths?\b|\bkilled"
            r"|\bbodies\b|\bdrown\w*",
            r"\bhurt\b|\bbleeding|\bdied\b|\bunconscious|గాయ|మృతి|మృత|చనిపో|మరణ|రక్త",
            (),
        ),
        (
            "trapped or missing people",
            r"\btrapped|\bstranded|\bmarooned|\bstuck\b"
            r"|\bmissing (?:people|persons?|residents|children|villagers)",
            r"\bmissing\b|\bcannot (?:get|come) out|\bcan't (?:get|come) out"
            r"|చిక్కుకు|చిక్కుకొ|చిక్కుకున్న|ఇరుక్కు|గల్లంతు|తప్పిపో",
            (),
        ),
        (
            "fire",
            r"\bon fire\b|\bblaze|\bburning|\bflames?\b|\bextinguish\w*|\bput out\b"
            r"|\b(?:the|a|active|spreading) fires?\b(?! (?:and|team|station|rescue|service"
            r"|brigade|department|crew|unit|engine|truck|tender|personnel))",
            r"\bfires?\b|\bburn\w*|\bsmoke|మంట|అగ్ని|నిప్పు|కాలిపో",
            (),
        ),
        (
            "fallen lines, poles or trees",
            r"\b(?:fallen|downed|snapped|broken|exposed|live) (?:\w+ )?"
            r"(?:lines?|wires?|cables?|poles?|trees?)\b",
            r"\b(?:lines?|wires?|cables?|poles?|trees?)\b" r"|తీగ|వైర్|స్తంభ|చెట్టు|చెట్లు",
            (),
        ),
        (
            "power failure",
            r"\boutages?\b|\bblackouts?\b|\bpower (?:cuts?|failure|loss)\b",
            r"\bno (?:power|current|electricity)\b"
            r"|\b(?:power|current|electricity) (?:is |has )?(?:gone|out|off|failed|cut)\b"
            r"|(?:కరెంట్|కరెంటు|విద్యుత్|పవర్)\s*(?:పో|లే|కట్|అంతరాయ|నిలిచి|సరఫరా)",
            (HazardType.POWER_OUTAGE,),
        ),
        (
            "electric shock",
            r"\belectrocut(?:ed|ions?)\b",
            r"\belectric shock|\bshock\b|షాక్|విద్యుదాఘా",
            (),
        ),
        (
            "leak or explosion",
            r"\b(?:gas|chemical|oil|fuel|toxic) (?:leak\w*|spill\w*)|\bexplo(?:sion|ded)\w*",
            r"\bleak\w*|\bspill\w*|\bblast|\bgas smell|లీక్|పేలుడు|పేలి",
            (),
        ),
        (
            "landslide",
            r"\blandslides?\b|\bmudslides?\b|\brockfall",
            r"\b(?:hill|rocks?|boulders?|mud)\b|కొండచరియ|మట్టిపెళ్",
            (HazardType.LANDSLIDE,),
        ),
        (
            "cyclone or storm surge",
            r"\bcyclon\w*|\bstorm[- ]surge\w*|\bcoastal (?:surge|flood\w*|inundation)",
            r"\bsurge|\btide|\bhurricane|\bsea water|తుఫాను|తుపాను|తుఫాన్|తుపాన్|సైక్లోన్|ఉప్పెన",
            (HazardType.CYCLONE, HazardType.COASTAL_SURGE),
        ),
        (
            "disease or unsafe water",
            r"\bcontaminat(?:ed|ion)\b|\boutbreaks?\b|\bepidemic",
            r"\bdisease|\bcholera|\bdirty water|కలుషిత|వ్యాధి",
            (),
        ),
    )
)

_LOOKING = r"\b(?:check|inspect|verify|assess|survey|examine|monitor|confirm|evaluate|look)\b"
_LINK = r"(?:the|this|that|at|in|on|of|to|from|near|by|with|for|and|has|have|is|are|was)"
_PLAIN = rf"(?:(?!{_LINK}\b)[\w-]+\s+)"  # a describing word, as in "for minor flood damage"
_ORDERING = (
    r"\b(?:send|deploy|dispatch|rescue|evacuate|move|treat|divert|close|repair|clear|seal|open)\b"
)
# "... to prevent a breach", "for any injuries", "possible outages"
_NOT_YET = re.compile(
    r"\b(?:prevent|avoid|possible|potential|any|signs of|risk of|threat of|in case of|against"
    rf"|may|might|could)\s+(?:an?\s+)?{_PLAIN}{{0,2}}$"
)
# "... whether the canal has breached"
_WHETHER = re.compile(
    r"\b(?:whether|if)\b[^,;.]*\b(?:has|have|is|are|was|were|will|could|may)\b"
    r"(?:\s+(?:been|any|a|an|be))*\s+$"
)
_NEGATED_BEFORE = re.compile(
    r"(?:\bno|\bnot|n't|\bnever|\bnobody|\bwithout)"
    r"(?:\s+(?:one|body|is|are|was|were|has|have|been|got|yet|any|reported|seriously))*\s*$"
)
_NEGATED_AFTER = re.compile(r"\S*(?:లేదు|లేరు|లేవు)|\S*\s+(?:లేదు|లేరు|లేవు)(?!\S)")
_WARNING_AFTER = re.compile(
    r"[\s,\w/-]{0,40}\b(?:warnings?|bulletins?|alerts?|advisor(?:y|ies)|forecasts?)\b"
)
_RISK_AFTER = re.compile(r"\s+(?:risks?|threats?|dangers?|hazards?)\b")
# "... to protect the hospital from storm surge"
_PROTECT = re.compile(rf"\bprotect\b[^,;.]*\b(?:from|against)\s+(?:an?\s+)?{_PLAIN}{{0,2}}$")
# Risk notes: "may damage roads", "risk of flooding and collapse", "unknown extent of damage"
_WARNING_BEFORE = re.compile(
    r"\b(?:may|might|could|can|would|risk\w*|threat\w*|pos(?:e|es|ing)|unknown|unclear|uncertain"
    r"|probab\w+|chance|(?:unconfirmed|unverified)(?! (?:data|reports?|information))"
    r"|potential\w*|possib\w+|likely|likelihood|whether|if)\b[^;]*$"
)
_UNKNOWN_AFTER = re.compile(
    r"[^;]*\b(?:unknown|unclear|uncertain|unconfirmed|unverified"
    r"|not (?:known|reported|confirmed))\b"
)
_MAY_AFTER = re.compile(r"\s+(?:may|might|could)\b")
# Still a statement, even next to a warning: "the breach", "breach point", "risk to the injured"
_DEFINITE_BEFORE = re.compile(rf"\b(?:the|this|that)\s+{_PLAIN}{{0,3}}$")
_PLACE_AFTER = re.compile(r"\s+(?:points?|sites?|locations?|width|size)\b")
_STATE = re.compile(
    r"(?:trapped|stranded|marooned|stuck|missing|wounded|injured|victim|dead\b|killed|bodies"
    r"|drowned|fallen|downed|snapped|broken|exposed|live|failed|cracked|damaged|breached"
    r"|collapsed|contaminated|rubble)"
)
_ABOUT_BEFORE = re.compile(rf"\b(?:to|of|for|from|near|with|by|help|reach)\s+{_PLAIN}?$")
_NEW_CLAUSE_BEFORE = re.compile(rf",\s+(?:and\s+|but\s+)?{_PLAIN}?$")
_VERB_AFTER = re.compile(r"\s+(?:\w+\s+){0,2}(?:is|are|was|were|has|have|needs?|requires?)\b")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_HELPLINES = {"108", "112"}


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("’", "'").replace("\u2011", "-")).strip().lower()


def _is_only_a_precaution(claim: _Claim, action: str, start: int, end: int) -> bool:
    """True if this part looks for the danger, or prevents it, instead of stating it."""
    before = action[:start]
    if any(rule.search(before) for rule in (_NOT_YET, _WHETHER, _PROTECT)):
        return True
    if _RISK_AFTER.match(action[end:]):
        return True
    looking = list(re.finditer(_LOOKING, before))
    if not looking:
        return False
    since = before[looking[-1].end() :]
    if re.search(_ORDERING, since):
        return False
    if claim.label == "cyclone or storm surge":
        # Checking the warnings is what these teams are for, whatever was reported.
        return bool(_WARNING_AFTER.match(action[end:])) or len(since.split()) <= 4
    return bool(re.search(rf"\bfor\s+(?:an?\s+)?{_PLAIN}{{0,2}}$", since))


def _is_only_a_warning(claim: _Claim, note: str, start: int, end: int) -> bool:
    """True if this part of a risk note says what might happen, or what is not known."""
    before, after = note[:start], note[end:]
    if _NEGATED_BEFORE.search(before):
        return True
    if _DEFINITE_BEFORE.search(before) or _PLACE_AFTER.match(after):
        return False
    if _NEW_CLAUSE_BEFORE.search(before) and _VERB_AFTER.match(after):
        return False
    unknown = re.search(r"\b(?:unknown|unclear|whether|if)\b[^;]*$", before)
    if _STATE.match(note[start:end]) and _ABOUT_BEFORE.search(before) and not unknown:
        return False
    if _WARNING_BEFORE.search(before) or _UNKNOWN_AFTER.match(after):
        return True
    return claim.label == "cyclone or storm surge" and bool(_MAY_AFTER.match(after))


def _is_reported(claim: _Claim, incident: Incident, report: str) -> bool:
    if incident.hazard_type in claim.hazards:
        return True
    return any(
        not _NEGATED_BEFORE.search(report[: found.start()])
        and not _NEGATED_AFTER.match(report[found.end() :])
        for found in re.finditer(claim.reported, report)
    )


def unreported_claims(
    action: str, incident: Incident, assets: Sequence[dict[str, Any]], *, is_note: bool = False
) -> list[str]:
    """What `action` states as fact that the report never said. Empty means it is fine.

    With `is_note` the text is a risk note, which may also warn about what could happen.
    """
    text, report = _plain(action), _plain(incident.description)
    # A name such as "Burning Ghat Road" is not a claim that something is burning.
    names = [str(asset.get("name", "")) for asset in assets]
    for name in (*incident.reported_location.split(","), *names):
        bare = _plain(re.sub(r"\s*[\[(].*$", "", name))
        if len(bare) > 3:
            text = text.replace(bare, "place")

    problems = [
        claim.label
        for claim in _CLAIMS
        if any(
            not _is_only_a_precaution(claim, text, found.start(), found.end())
            and not (is_note and _is_only_a_warning(claim, text, found.start(), found.end()))
            for found in re.finditer(claim.claimed, text)
        )
        and not _is_reported(claim, incident, report)
    ]
    known = " ".join(
        [report, incident.reported_location, *names]
        + [str(asset.get("distance_km", "")) for asset in assets]
    )
    invented = set(_NUMBER.findall(text)) - set(_NUMBER.findall(known)) - _HELPLINES
    if invented:
        problems.append(f"number {', '.join(sorted(invented))}")
    return problems


# Sentence ends, but not the dot in "St. Anthony".
_SENTENCES = re.compile(r"(\n+|(?<!\bst\.)(?<!\bdr\.)(?<!\bmr\.)(?<!\bno\.)(?<=[.!?])\s+)", re.I)
_LABEL = re.compile(r"\W*(action|risk|unknown)\W*:\W*", re.I)


def leave_out_unreported(text: str, incident: Incident, assets: Sequence[dict[str, Any]]) -> str:
    """The same AI text, with every sentence that states an unreported danger left out."""
    in_action = False
    kept: list[str] = []
    for part in _SENTENCES.split(re.sub(r"(?<=\S) +(?=RISK\s*:)", "\n", text)):
        label = _LABEL.match(part)
        if label:
            in_action = label.group(1).lower() == "action"
        problems = unreported_claims(part, incident, assets, is_note=not in_action)
        if problems:
            part = f"{label.group(0) if label else ''}[Left out, not in the report: "
            part += f"{', '.join(problems)}]"
        kept.append(part)
    return "".join(kept)
