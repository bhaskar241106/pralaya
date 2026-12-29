"""Deterministic constraint validation and scenario comparison (Op 04 & Op 05)."""

from app.schemas.enums import ApprovalActionType, Department, LanguageCode
from app.schemas.incident import Incident
from app.schemas.intelligence import (
    CascadePath,
    ConstraintCheckResult,
    ExposedAsset,
    RouteOption,
    ScenarioOption,
)


def build_and_validate_scenarios(
    *,
    incident: Incident,
    exposed_assets: list[ExposedAsset],
    cascades: list[CascadePath],
    routes: list[RouteOption],
) -> list[ScenarioOption]:
    """Op 04 & Op 05: Generate, deterministically validate, and rank preparedness options."""
    passable_routes = [r for r in routes if r.is_passable]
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

    candidates = [
        {
            "option_id": "opt-reroute-ambulance",
            "title": "Activate Flood-Bypass Emergency & Ambulance Corridor",
            "action_type": ApprovalActionType.ROAD_CLOSURE_NOTICE,
            "target_department": Department.TRANSPORT_AND_ROADS,
            "estimated_response_minutes": int(round(best_route.estimated_minutes)) + 5
            if best_route
            else 45,
            "summary": (
                f"Stage traffic diversion around inundated segments and route ambulances via "
                f"{' -> '.join(best_route.node_ids)} ({best_route.total_distance_km} km)."
                if best_route
                else "No road bypass found; initiate boat/aerial access check."
            ),
            "assumptions": [
                "Simulated road network weights reflect dry-weather baseline speeds.",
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
            "title": "Stage Municipal Relief Shelter & Ward Drainage Pumping",
            "action_type": ApprovalActionType.SHELTER_ACTIVATION,
            "target_department": Department.MUNICIPAL_ADMINISTRATION,
            "estimated_response_minutes": 20,
            "summary": (
                f"Prepare relief shelter capacity for ~{max(incident.affected_people, 50)} "
                f"residents and inspect storm-drain outfalls near {incident.reported_location}."
            ),
            "assumptions": [
                "Municipal shelter building power & potable water stock available.",
                "Citizen count from voice report is preliminary until ward verification.",
            ],
            "resource_requirements": [
                "1 ward relief coordinator",
                "2 mobile dewatering pump units",
            ],
            "requires_passable_route": False,
            "min_affected": 0,
        },
        {
            "option_id": "opt-hospital-power-continuity",
            "title": "Verify Hospital Backup Power & Critical Access Continuity",
            "action_type": ApprovalActionType.DISPATCH_RESPONSE_TEAM,
            "target_department": Department.HEALTH_INTELLIGENCE,
            "estimated_response_minutes": 18,
            "summary": (
                "Pre-check hospital diesel generator fuel reserves and notify emergency triage "
                "regarding potential road or feeder disruption."
            ),
            "assumptions": [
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
        est_min = int(raw["estimated_response_minutes"])
        checks.append(
            ConstraintCheckResult(
                constraint_name="response_window_sla",
                passed=est_min <= 40,
                detail=f"Estimated staging time {est_min} min (threshold <= 40 min).",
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
    options.sort(key=lambda o: (not o.feasible, o.estimated_response_minutes))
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
    if incident.language == LanguageCode.TELUGU:
        return (
            f"{incident.reported_location} వద్ద {incident.hazard_type.value} నివేదిక నమోదైంది. "
            f"ప్రభావ పరిధిలో {exposed_count} మౌలిక వసతులు మరియు {len(cascades)} పరంపర ప్రభావాలు గుర్తించబడ్డాయి. "
            f"ప్రాథమిక సిఫార్సు: {top_opt}. తుది ఆమోదం అధికారి నిర్ణయంపై ఆధారపడి ఉంటుంది."
        )
    return (
        f"Incident logged at {incident.reported_location} ({incident.hazard_type.value}, "
        f"severity {incident.severity.value}). Spatial check flagged {exposed_count} assets in "
        f"buffer and {len(cascades)} potential cascade paths. Top validated option: {top_opt}. "
        "Awaiting authorised human approval."
    )
