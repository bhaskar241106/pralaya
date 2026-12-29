"""Deterministic constraint validation and scenario comparison (Op 04 & Op 05)."""

import math

from app.schemas.enums import ApprovalActionType, Department, LanguageCode
from app.schemas.incident import Incident
from app.schemas.intelligence import (
    CascadePath,
    ConstraintCheckResult,
    ExposedAsset,
    RouteOption,
    ScenarioOption,
)
from app.services.assessment import clean_name, involves_water

# Used only when no live road route exists: roads run longer than a straight line, and
# emergency traffic in a town averages about this speed.
_ROAD_DETOUR_FACTOR = 1.4
_FALLBACK_SPEED_KMH = 25.0


def _travel_to_nearest(
    asset_type: str, exposed_assets: list[ExposedAsset], routes: list[RouteOption]
) -> tuple[ExposedAsset | None, int | None, str]:
    """Nearest facility of a type, minutes to drive there, and where that time comes from."""
    matches = [a for a in exposed_assets if a.asset_type == asset_type]
    if not matches:
        kind = asset_type.replace("_", " ")
        return None, None, f"No {kind} is mapped nearby, so the travel time is unknown."
    timed = {
        r.node_ids[-1]: r.estimated_minutes
        for r in routes
        if r.node_ids and r.is_passable and not r.is_simulated
    }
    nearest = min(matches, key=lambda a: timed.get(a.asset_id, math.inf))
    if nearest.asset_id in timed:
        minutes = max(1, math.ceil(timed[nearest.asset_id]))
        return nearest, minutes, "Travel time is from the live road route."
    nearest = min(matches, key=lambda a: a.distance_km)
    road_km = nearest.distance_km * _ROAD_DETOUR_FACTOR
    minutes = max(1, math.ceil(road_km / _FALLBACK_SPEED_KMH * 60))
    return nearest, minutes, "No live route: travel time is estimated from the distance."


def _facility(asset: ExposedAsset | None, otherwise: str) -> str:
    return f"{clean_name(asset.name)} ({asset.distance_km} km away)" if asset else otherwise


def build_and_validate_scenarios(
    *,
    incident: Incident,
    exposed_assets: list[ExposedAsset],
    cascades: list[CascadePath],
    routes: list[RouteOption],
) -> list[ScenarioOption]:
    """Op 04 & Op 05: Generate, deterministically validate, and rank preparedness options."""
    passable_routes = [r for r in routes if r.is_passable]
    # Real roads near the incident beat the built-in sample network.
    passable_routes = [r for r in passable_routes if not r.is_simulated] or passable_routes
    best_route = (
        min(passable_routes, key=lambda r: r.estimated_minutes) if passable_routes else None
    )
    hospital_at_risk = any(
        "hospital" in c.impacted_asset_id or "hospital" in " ".join(c.path_labels).lower()
        for c in cascades
    )
    power_at_risk = any(
        a.asset_type == "power_substation" and a.within_hazard_buffer for a in exposed_assets
    )

    shelter, shelter_minutes, shelter_basis = _travel_to_nearest(
        "relief_shelter", exposed_assets, routes
    )
    hospital, hospital_minutes, hospital_basis = _travel_to_nearest(
        "hospital", exposed_assets, routes
    )
    wet = involves_water(incident.hazard_type)
    preparation_note = "Time to gather the team and equipment is not included."

    candidates = [
        {
            "option_id": "opt-reroute-ambulance",
            "title": f"Activate {'Flood-Bypass ' if wet else ''}Emergency & Ambulance Corridor",
            "action_type": ApprovalActionType.ROAD_CLOSURE_NOTICE,
            "target_department": Department.TRANSPORT_AND_ROADS,
            "estimated_response_minutes": max(1, math.ceil(best_route.estimated_minutes))
            if best_route
            else None,
            "summary": (
                f"Divert traffic around {'inundated segments' if wet else 'the danger area'} "
                "and route ambulances via "
                f"{best_route.origin_label} -> {best_route.destination_label} "
                f"({best_route.total_distance_km} km)."
                if best_route
                else "No road bypass found; initiate boat/aerial access check."
            ),
            "assumptions": [
                "Travel time is from the live road route and assumes open roads."
                if best_route and not best_route.is_simulated
                else "No live route: based on a sample road network in dry weather.",
                preparation_note,
                "Field traffic police confirmation required prior to barricade placement.",
            ],
            "resource_requirements": [
                "2 traffic diversion units",
                "1 ambulance corridor liaison",
            ],
            "requires_passable_route": True,
            "min_affected": 0,
        },
        {
            "option_id": "opt-shelter-standby",
            "title": f"Stage Municipal Relief Shelter{' & Ward Drainage Pumping' if wet else ''}",
            "action_type": ApprovalActionType.SHELTER_ACTIVATION,
            "target_department": Department.MUNICIPAL_ADMINISTRATION,
            "estimated_response_minutes": shelter_minutes,
            "summary": (
                f"Prepare {_facility(shelter, 'the nearest ward shelter')} for "
                f"{incident.affected_people or 'an unknown number of'} residents"
                + (" and inspect storm-drain outfalls" if wet else "")
                + f" near {incident.reported_location}."
            ),
            "assumptions": [
                shelter_basis,
                preparation_note,
                "Municipal shelter building power & potable water stock available.",
                "Citizen count from voice report is preliminary until ward verification.",
            ],
            "resource_requirements": [
                "1 ward relief coordinator",
                *(["2 mobile dewatering pump units"] if wet else []),
            ],
            "requires_passable_route": False,
            "min_affected": 0,
        },
        {
            "option_id": "opt-hospital-power-continuity",
            "title": "Verify Hospital Backup Power & Critical Access Continuity",
            "action_type": ApprovalActionType.DISPATCH_RESPONSE_TEAM,
            "target_department": Department.HEALTH_INTELLIGENCE,
            "estimated_response_minutes": hospital_minutes,
            "summary": (
                f"Check backup power at {_facility(hospital, 'the nearest hospital')} and warn "
                "its emergency desk about potential road or feeder disruption."
            ),
            "assumptions": [
                hospital_basis,
                preparation_note,
                "Triggered because cascade traversal or spatial buffer flagged hospital/grid risk.",
                "Requires Health & Energy officer confirmation.",
            ],
            "resource_requirements": [
                "1 biomedical/power standby engineer",
                "Hospital duty officer check-in",
            ],
            "requires_passable_route": False,
            "min_affected": 0,
            "only_when_critical_cascade": True,
        },
    ]

    options: list[ScenarioOption] = []
    for raw in candidates:
        checks: list[ConstraintCheckResult] = []

        # Rule 1: Route passability check
        if raw["requires_passable_route"]:
            checks.append(
                ConstraintCheckResult(
                    constraint_name="dijkstra_route_passability",
                    passed=best_route is not None,
                    detail=(
                        f"Passable route verified ({best_route.estimated_minutes} min)."
                        if best_route
                        else "No passable road route available after excluding inundated segments."
                    ),
                )
            )

        # Rule 2: Timing / SLA feasibility check (<= 40 min target for priority response)
        est_min = raw["estimated_response_minutes"]
        if est_min is not None:
            checks.append(
                ConstraintCheckResult(
                    constraint_name="response_window_sla",
                    passed=est_min <= 40,
                    detail=f"Travel time {est_min} min (limit 40 min).",
                )
            )

        # Rule 3: Resource & authority boundary check (always requires human approval)
        checks.append(
            ConstraintCheckResult(
                constraint_name="human_approval_gate",
                passed=True,
                detail="Consequential action locked pending authorised official approval.",
            )
        )

        # Rule 4: Relevance check for hospital/power continuity
        if raw.get("only_when_critical_cascade"):
            relevant = hospital_at_risk or power_at_risk or len(cascades) > 0
            checks.append(
                ConstraintCheckResult(
                    constraint_name="cascade_relevance",
                    passed=relevant,
                    detail=(
                        "Cascade graph identified hospital or grid power exposure."
                        if relevant
                        else "No hospital or power dependency exposure detected in current buffer."
                    ),
                )
            )

        feasible = all(c.passed for c in checks)
        options.append(
            ScenarioOption(
                option_id=str(raw["option_id"]),
                rank=1,  # Assigned after sorting
                title=str(raw["title"]),
                action_type=raw["action_type"],
                target_department=raw["target_department"],
                feasible=feasible,
                estimated_response_minutes=est_min,
                summary=str(raw["summary"]),
                assumptions=list(raw["assumptions"]),
                resource_requirements=list(raw["resource_requirements"]),
                constraint_checks=checks,
                requires_human_approval=True,
            )
        )

    # Sort deterministically: feasible options first, then fastest estimated response time
    options.sort(
        key=lambda o: (
            not o.feasible,
            o.estimated_response_minutes is None,
            o.estimated_response_minutes or 0,
        )
    )
    return [opt.model_copy(update={"rank": idx + 1}) for idx, opt in enumerate(options)]


def build_spoken_briefing(
    *,
    incident: Incident,
    exposed_assets: list[ExposedAsset],
    cascades: list[CascadePath],
    options: list[ScenarioOption],
) -> str:
    """Create a concise, transparent spoken briefing for TTS (Bulbul / Web Speech)."""
    exposed_count = sum(1 for a in exposed_assets if a.within_hazard_buffer)
    top_opt = options[0].title if options else "Manual official assessment"
    place = ", ".join(p.strip() for p in incident.reported_location.split(",")[:2])
    hazard = incident.hazard_type.value.replace("_", " ")
    if incident.language == LanguageCode.TELUGU:
        return (
            f"{place} వద్ద {hazard} నివేదిక నమోదైంది. "
            f"ప్రభావ పరిధిలో {exposed_count} మౌలిక వసతులు మరియు {len(cascades)} పరంపర ప్రభావాలు గుర్తించబడ్డాయి. "
            f"ప్రాథమిక సిఫార్సు: {top_opt}. తుది ఆమోదం అధికారి నిర్ణయంపై ఆధారపడి ఉంటుంది."
        )
    return (
        f"Incident logged at {place} ({hazard}, "
        f"severity {incident.severity.value}). Spatial check flagged {exposed_count} assets in "
        f"buffer and {len(cascades)} potential cascade paths. Top validated option: {top_opt}. "
        "Awaiting authorised human approval."
    )
