"""Dijkstra shortest-path emergency routing avoiding disrupted segments (Op 03)."""

import heapq
from dataclasses import dataclass

from app.schemas.intelligence import ExposedAsset, RouteOption


@dataclass(frozen=True)
class RoadNode:
    node_id: str
    label: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class RoadEdge:
    edge_id: str
    source: str
    target: str
    distance_km: float
    base_minutes: float
    vulnerable_asset_id: str | None = None


# Simulated Vijayawada / NTR District arterial road network for alternative route computation
ROAD_NODES: dict[str, RoadNode] = {
    "n_barrage": RoadNode("n_barrage", "Prakasam Barrage Junction", 16.5050, 80.6050),
    "n_varadhi": RoadNode("n_varadhi", "Kanaka Durga Varadhi", 16.4955, 80.6145),
    "n_stadium": RoadNode("n_stadium", "IG Municipal Stadium Shelter", 16.5018, 80.6392),
    "n_benz": RoadNode("n_benz", "Benz Circle Underpass", 16.4971, 80.6537),
    "n_busstand": RoadNode("n_busstand", "PNBS / Eluru Canal Hub", 16.5095, 80.6225),
    "n_gunadala": RoadNode("n_gunadala", "Gunadala Bypass / NH-16", 16.5262, 80.6648),
    "n_budameru": RoadNode("n_budameru", "Budameru Cross Link", 16.5415, 80.6370),
    "n_ggh": RoadNode("n_ggh", "GGH Vijayawada Emergency Gate", 16.5167, 80.6725),
    "n_vzg_beach": RoadNode("n_vzg_beach", "Vizag Beach Road", 17.7105, 83.3168),
    "n_vzg_gajuwaka": RoadNode("n_vzg_gajuwaka", "Gajuwaka NH-16", 17.6905, 83.2102),
    "n_vzg_kgh": RoadNode("n_vzg_kgh", "King George Hospital Vizag", 17.7052, 83.3016),
    "n_vzg_mvp": RoadNode("n_vzg_mvp", "MVP Colony Inner Ring", 17.7380, 83.3320),
}

ROAD_EDGES: tuple[RoadEdge, ...] = (
    RoadEdge("e_barrage_varadhi", "n_barrage", "n_varadhi", 1.5, 4.0, "sim-asset-bridge-07"),
    RoadEdge("e_barrage_busstand", "n_barrage", "n_busstand", 2.0, 5.0, "sim-asset-canal-01"),
    RoadEdge("e_varadhi_stadium", "n_varadhi", "n_stadium", 2.8, 6.5, None),
    RoadEdge("e_stadium_benz", "n_stadium", "n_benz", 1.7, 4.5, "sim-asset-bridge-02"),
    RoadEdge("e_benz_ggh", "n_benz", "n_ggh", 3.0, 7.0, "sim-asset-bridge-02"),
    RoadEdge("e_busstand_stadium", "n_busstand", "n_stadium", 2.1, 5.0, None),
    RoadEdge("e_busstand_gunadala", "n_busstand", "n_gunadala", 4.9, 10.5, None),
    RoadEdge("e_busstand_budameru", "n_busstand", "n_budameru", 3.9, 9.0, "sim-asset-drain-04"),
    RoadEdge("e_budameru_gunadala", "n_budameru", "n_gunadala", 3.4, 8.0, "sim-asset-drain-04"),
    RoadEdge("e_stadium_gunadala", "n_stadium", "n_gunadala", 3.9, 9.5, None),
    RoadEdge("e_gunadala_ggh", "n_gunadala", "n_ggh", 1.4, 3.5, None),
    RoadEdge("e_vzg_beach_kgh", "n_vzg_beach", "n_vzg_kgh", 2.0, 5.5, "sim-vizag-port-08"),
    RoadEdge("e_vzg_beach_mvp", "n_vzg_beach", "n_vzg_mvp", 4.1, 9.0, None),
    RoadEdge("e_vzg_mvp_kgh", "n_vzg_mvp", "n_vzg_kgh", 4.8, 11.0, None),
    RoadEdge("e_vzg_gajuwaka_kgh", "n_vzg_gajuwaka", "n_vzg_kgh", 11.2, 20.0, "sim-vizag-nh16-10"),
)


def _dijkstra(
    origin: str,
    destination: str,
    blocked_assets: set[str],
) -> tuple[list[str], float, float, list[str]] | None:
    adj: dict[str, list[RoadEdge]] = {}
    for edge in ROAD_EDGES:
        adj.setdefault(edge.source, []).append(edge)
        # Bidirectional road network
        adj.setdefault(
            edge.target,
            [],
        ).append(
            RoadEdge(
                edge_id=edge.edge_id,
                source=edge.target,
                target=edge.source,
                distance_km=edge.distance_km,
                base_minutes=edge.base_minutes,
                vulnerable_asset_id=edge.vulnerable_asset_id,
            )
        )

    heap: list[tuple[float, float, str, list[str], list[str]]] = [
        (0.0, 0.0, origin, [origin], [])
    ]
    best_minutes: dict[str, float] = {origin: 0.0}

    while heap:
        minutes, dist, node, path, avoided = heapq.heappop(heap)
        if node == destination:
            return path, round(dist, 2), round(minutes, 1), avoided
        if minutes > best_minutes.get(node, float("inf")):
            continue

        for edge in adj.get(node, []):
            if edge.vulnerable_asset_id and edge.vulnerable_asset_id in blocked_assets:
                continue
            new_min = minutes + edge.base_minutes
            if new_min < best_minutes.get(edge.target, float("inf")):
                best_minutes[edge.target] = new_min
                heapq.heappush(
                    heap,
                    (new_min, dist + edge.distance_km, edge.target, [*path, edge.target], avoided),
                )
    return None


def compute_alternative_routes(
    exposed_assets: list[ExposedAsset],
) -> tuple[list[RouteOption], list[list[list[float]]]]:
    """Op 03: Compute passable Dijkstra routes avoiding disrupted road/bridge assets."""
    blocked_assets = {
        asset.asset_id
        for asset in exposed_assets
        if asset.within_hazard_buffer
        and asset.asset_type in {"road_corridor", "bridge", "storm_drain", "canal_regulator"}
    }

    disrupted_segments: list[list[list[float]]] = []
    avoided_edge_names: list[str] = []
    for edge in ROAD_EDGES:
        if edge.vulnerable_asset_id and edge.vulnerable_asset_id in blocked_assets:
            src = ROAD_NODES[edge.source]
            dst = ROAD_NODES[edge.target]
            disrupted_segments.append(
                [[src.latitude, src.longitude], [dst.latitude, dst.longitude]]
            )
            avoided_edge_names.append(edge.edge_id)

    is_vzg = any("vizag" in a.asset_id for a in exposed_assets)
    is_ntr_sim = any(a.asset_id.startswith("sim-asset-") for a in exposed_assets)

    if is_vzg:
        pairs = [
            ("route-vzg-kgh", "n_vzg_beach", "n_vzg_kgh", "Beach Road Sector", "KGH Vizag"),
        ]
    elif is_ntr_sim:
        pairs = [
            ("route-ambulance-ggh", "n_stadium", "n_ggh", "IG Shelter Hub", "GGH Emergency Gate"),
            ("route-west-bypass", "n_barrage", "n_ggh", "Prakasam Barrage", "GGH Emergency Gate"),
        ]
    else:
        # Outside offline reference corridors; live OSRM routes compute real local bypass paths
        return [], disrupted_segments

    routes: list[RouteOption] = []
    for route_id, src_id, dst_id, src_label, dst_label in pairs:
        result = _dijkstra(src_id, dst_id, blocked_assets)
        if result is not None:
            node_ids, total_km, est_min, _ = result
            coords = [[ROAD_NODES[nid].latitude, ROAD_NODES[nid].longitude] for nid in node_ids]
            routes.append(
                RouteOption(
                    route_id=route_id,
                    origin_label=src_label,
                    destination_label=dst_label,
                    node_ids=node_ids,
                    coordinates=coords,
                    total_distance_km=total_km,
                    estimated_minutes=est_min,
                    avoided_edges=sorted(set(avoided_edge_names)),
                    is_passable=True,
                    reason=(
                        "Dijkstra path avoids inundated corridors."
                        if avoided_edge_names
                        else "Direct arterial corridor clear under current observations."
                    ),
                    is_simulated=True,
                )
            )
        else:
            routes.append(
                RouteOption(
                    route_id=route_id,
                    origin_label=src_label,
                    destination_label=dst_label,
                    node_ids=[],
                    coordinates=[],
                    total_distance_km=0.0,
                    estimated_minutes=0.0,
                    avoided_edges=sorted(set(avoided_edge_names)),
                    is_passable=False,
                    reason=(
                        "No passable road path remained after excluding all flooded segments; "
                        "escalate for boat/aerial access check."
                    ),
                    is_simulated=True,
                )
            )

    return routes, disrupted_segments
