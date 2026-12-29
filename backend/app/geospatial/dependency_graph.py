"""Typed infrastructure dependency graph and BFS cascade traversal (Op 02)."""

from collections import deque
from dataclasses import dataclass

from app.geospatial.spatial import SIMULATED_AP_INFRASTRUCTURE
from app.schemas.intelligence import CascadePath, ExposedAsset


@dataclass(frozen=True)
class DependencyEdge:
    source_id: str
    target_id: str
    relation: str
    impact_note: str


# Typed directed dependency graph modeling cascading disaster failures
DEPENDENCY_EDGES: tuple[DependencyEdge, ...] = (
    DependencyEdge(
        source_id="sim-asset-canal-01",
        target_id="sim-asset-bridge-07",
        relation="raises_approach_water_level",
        impact_note="Canal/barrage outflow can inundate low-lying bridge approaches.",
    ),
    DependencyEdge(
        source_id="sim-asset-canal-01",
        target_id="sim-asset-shelter-06",
        relation="threatens_access_corridor",
        impact_note="Overflow along Bandar canal can restrict shelter approach roads.",
    ),
    DependencyEdge(
        source_id="sim-asset-drain-04",
        target_id="sim-asset-bridge-02",
        relation="causes_arterial_waterlogging",
        impact_note="Storm drain surcharge backs up into Benz Circle underpass.",
    ),
    DependencyEdge(
        source_id="sim-asset-drain-04",
        target_id="sim-asset-power-05",
        relation="threatens_substation_perimeter",
        impact_note="Sustained urban runoff threatens Gunadala substation switchgear access.",
    ),
    DependencyEdge(
        source_id="sim-asset-bridge-02",
        target_id="sim-asset-hospital-03",
        relation="disrupts_ambulance_corridor",
        impact_note="Arterial underpass closure delays primary ambulance transit to GGH.",
    ),
    DependencyEdge(
        source_id="sim-asset-power-05",
        target_id="sim-asset-hospital-03",
        relation="degrades_grid_power_continuity",
        impact_note="Feeder trip shifts hospital critical wards onto backup diesel generators.",
    ),
    DependencyEdge(
        source_id="sim-asset-bridge-07",
        target_id="sim-asset-shelter-06",
        relation="isolates_southern_evacuation_link",
        impact_note="Bridge restriction delays south-bank evacuee movement to municipal shelter.",
    ),
    DependencyEdge(
        source_id="sim-vizag-port-08",
        target_id="sim-vizag-kgh-09",
        relation="threatens_coastal_hospital_approach",
        impact_note="Coastal surge along Beach Road can disrupt KGH eastern approach.",
    ),
    DependencyEdge(
        source_id="sim-kkd-port-11",
        target_id="sim-kkd-ggh-12",
        relation="urban_drain_backs_into_hospital_road",
        impact_note="Salt Creek drain surcharge restricts Kakinada GGH ambulance lanes.",
    ),
)

_ASSET_NAMES: dict[str, str] = {
    asset.asset_id: asset.name for asset in SIMULATED_AP_INFRASTRUCTURE
}


def traverse_dependency_cascades(
    exposed_assets: list[ExposedAsset],
    *,
    max_hops: int = 3,
) -> list[CascadePath]:
    """Op 02: Run BFS over the typed dependency graph from exposed infrastructure nodes."""
    adjacency: dict[str, list[DependencyEdge]] = {}
    for edge in DEPENDENCY_EDGES:
        adjacency.setdefault(edge.source_id, []).append(edge)

    trigger_ids = [asset.asset_id for asset in exposed_assets if asset.within_hazard_buffer]
    if not trigger_ids and exposed_assets:
        trigger_ids = [exposed_assets[0].asset_id]

    cascades: list[CascadePath] = []
    seen_pairs: set[tuple[str, str]] = set()

    for trigger_id in trigger_ids:
        # Queue elements: (current_node, path_nodes, path_relations, last_note)
        queue: deque[tuple[str, list[str], list[str], str]] = deque(
            [(trigger_id, [trigger_id], [], "")]
        )
        visited: set[str] = {trigger_id}

        while queue:
            current, path_nodes, path_rels, last_note = queue.popleft()
            if len(path_rels) >= max_hops:
                continue

            for edge in adjacency.get(current, []):
                next_node = edge.target_id
                next_path = [*path_nodes, next_node]
                next_rels = [*path_rels, edge.relation]

                pair_key = (trigger_id, next_node)
                if pair_key not in seen_pairs:
                    seen_pairs.add(pair_key)
                    cascades.append(
                        CascadePath(
                            cascade_id=f"cas-{len(cascades) + 1:02d}",
                            trigger_asset_id=trigger_id,
                            impacted_asset_id=next_node,
                            path_node_ids=next_path,
                            path_labels=[_ASSET_NAMES.get(nid, nid) for nid in next_path],
                            edge_relations=next_rels,
                            hop_count=len(next_rels),
                            severity_note=edge.impact_note,
                            uncertainty=(
                                "Potential dependency cascade from simulated graph topology; "
                                "requires field/telemetry confirmation before action."
                            ),
                        )
                    )

                if next_node not in visited:
                    visited.add(next_node)
                    queue.append((next_node, next_path, next_rels, edge.impact_note))

    # Dynamic live-OSM cascade synthesis when real Overpass assets are inside the hazard buffer
    live_in_buffer = [a for a in exposed_assets if a.within_hazard_buffer and not a.is_simulated]
    if live_in_buffer:
        live_water = [
            a for a in live_in_buffer if a.asset_type in {"canal_regulator", "storm_drain"}
        ]
        live_roads = [a for a in live_in_buffer if a.asset_type in {"bridge", "road_corridor"}]
        live_power = [a for a in live_in_buffer if a.asset_type == "power_substation"]
        live_hospitals = [a for a in live_in_buffer if a.asset_type == "hospital"]

        trigger = (live_water or live_roads or live_power or live_in_buffer)[0]
        if live_roads and live_hospitals:
            road = live_roads[0]
            hosp = live_hospitals[0]
            cascades.insert(
                0,
                CascadePath(
                    cascade_id="cas-live-01",
                    trigger_asset_id=trigger.asset_id,
                    impacted_asset_id=hosp.asset_id,
                    path_node_ids=[trigger.asset_id, road.asset_id, hosp.asset_id],
                    path_labels=[trigger.name, road.name, hosp.name],
                    edge_relations=["inundates_corridor", "restricts_hospital_access"],
                    hop_count=2,
                    severity_note=(
                        f"Live OSM corridor check: disruption at {road.name} "
                        f"({road.distance_km} km) may delay ambulance access to {hosp.name}."
                    ),
                    uncertainty=(
                        "Derived from live OpenStreetMap Overpass topology; "
                        "field confirmation required."
                    ),
                ),
            )
        elif live_power and live_hospitals:
            sub = live_power[0]
            hosp = live_hospitals[0]
            cascades.insert(
                0,
                CascadePath(
                    cascade_id="cas-live-02",
                    trigger_asset_id=sub.asset_id,
                    impacted_asset_id=hosp.asset_id,
                    path_node_ids=[sub.asset_id, hosp.asset_id],
                    path_labels=[sub.name, hosp.name],
                    edge_relations=["grid_feeder_dependency"],
                    hop_count=1,
                    severity_note=(
                        f"Live OSM grid check: {sub.name} exposure within buffer may impact "
                        f"grid continuity for {hosp.name}."
                    ),
                    uncertainty="Derived from live OpenStreetMap Overpass geometry.",
                ),
            )
        elif len(live_in_buffer) >= 2:
            first, second = live_in_buffer[0], live_in_buffer[1]
            cascades.insert(
                0,
                CascadePath(
                    cascade_id="cas-live-03",
                    trigger_asset_id=first.asset_id,
                    impacted_asset_id=second.asset_id,
                    path_node_ids=[first.asset_id, second.asset_id],
                    path_labels=[first.name, second.name],
                    edge_relations=["co_located_hazard_exposure"],
                    hop_count=1,
                    severity_note=(
                        f"Live OSM proximity: disruption at {first.name} ({first.distance_km} km) "
                        f"increases operational load on {second.name} ({second.distance_km} km)."
                    ),
                    uncertainty="Derived from live OpenStreetMap Overpass spatial query.",
                ),
            )

    return cascades
