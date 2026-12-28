"""Compile exact graph atoms to the project's geometry, turn and export contracts."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, replace
from itertools import permutations
import math
from typing import Any

from shapely.geometry import Polygon

from openparkcad.models import LayoutResult, ParkingAisle, ParkingStall, SiteSpec
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.road_skeleton import (
    RoadSkeleton, make_movement, make_node, make_segment, make_skeleton, stable_digest,
)
from openparkcad.road_skeleton_geometry import derive_segment_polygon
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.search_budget import check_refinement_deadline
from openparkcad.site_constraints import site_usable_area

from .allocation import parallel_count
from .domain import Domain
from .topology import FAMILY, Link, RoadGraph, adjacency

GRAPH_VERSION = "orthogonal-street-graph-1"


@dataclass(frozen=True)
class Network:
    graph: RoadGraph
    skeleton: RoadSkeleton
    runs: tuple[Link, ...]
    aisles: tuple[ParkingAisle, ...]
    record: dict[str, Any]

    def materialize(self, site: SiteSpec, stalls: list[ParkingStall], candidate_id: str) -> LayoutResult:
        metadata = {**site.metadata, "skeleton_id": self.skeleton.skeleton_id, "skeleton_family": FAMILY,
                    "spacing_candidate_id": candidate_id, "road_graph": deepcopy(self.record)}
        entry = next(p.id for p in self.graph.ports if p.entry)
        return LayoutResult(site=replace(site, metadata=metadata), stalls=stalls,
                            aisles=list(self.aisles), generation_mode=FAMILY, main_entrance_id=entry,
                            selected_stall_type_id=site.stall.id, selected_angle_degrees=90.0)


def _turn(p, incoming, outgoing):
    a = incoming.ends[0] if p == incoming.ends[1] else incoming.ends[1]
    b = outgoing.ends[0] if p == outgoing.ends[1] else outgoing.ends[1]
    cross = (p[0] - a[0]) * (b[1] - p[1]) - (p[1] - a[1]) * (b[0] - p[0])
    return "left" if cross > 0 else "right" if cross < 0 else "straight"


def _skeleton(domain: Domain, graph: RoadGraph, runs: tuple[Link, ...]):
    ports = {p.position: p for p in graph.ports}
    nodes = {}
    for i, p in enumerate(sorted(adjacency(graph.links))):
        gate = ports.get(p)
        nodes[p] = make_node(f"V{i}", "entrance_port" if gate else "junction",
                             domain.frame.to_world(p), source_id=gate.id if gate else None)
    edges = {}
    at = defaultdict(list)
    for link in graph.links:
        a, b = link.ends
        run = next(r for r in runs if r.covers(link))
        edge_id = "E-" + stable_digest(link.key)[:16]
        edges[link] = make_segment(edge_id, "parking_aisle", nodes[a].id, nodes[b].id,
                                   (nodes[a].point, nodes[b].point), domain.width, "two_way",
                                   parking_sides=("left", "right"), source={"run_id": run.road_id})
        at[a].append(link)
        at[b].append(link)
    turns = []
    for p, junction in nodes.items():
        if p in ports:
            gate = ports[p]
            edge = edges[at[p][0]]
            for kind, allowed in (("enter", gate.entry), ("exit", gate.exit)):
                if allowed:
                    turns.append(make_movement(f"M{len(turns)}", edge.id, edge.id, junction.id, kind))
        for left, right in permutations(at[p], 2):
            turns.append(make_movement(f"M{len(turns)}", edges[left].id, edges[right].id,
                                       junction.id, _turn(p, left, right)))
    return make_skeleton(family=FAMILY, nodes=list(nodes.values()), segments=list(edges.values()),
                         movements=turns, entrance_ids=tuple(p.id for p in graph.ports),
                         source={"generator": GRAPH_VERSION}, strict=False)


def compile_network(site: SiteSpec, domain: Domain, graph: RoadGraph, deadline: float) -> Network | None:
    """Keep junctions explicit. Only coalesce pavement for continuous sampling.

    The union of round buffers of collinear adjacent links is the buffer of
    their union. No artificial break or end clearance is introduced at a T.
    """
    check_refinement_deadline(deadline)
    runs = graph.runs
    skeleton = _skeleton(domain, graph, runs)
    if validate_skeleton(skeleton, site=site):
        return None
    check_refinement_deadline(deadline)
    by_run = defaultdict(list)
    edge_runs = {}
    for seg in skeleton.segments:
        key = seg.source["run_id"]
        by_run[key].append(seg.id)
        edge_runs[seg.id] = key
    neighbors = defaultdict(set)
    for turn in skeleton.movements:
        a, b = edge_runs[turn.from_segment_id], edge_runs[turn.to_segment_id]
        if a != b:
            neighbors[a].add(b)
    aisles = []
    available = site_usable_area(site, "aisle").buffer(2e-6)
    setback = Polygon(site.boundary).buffer(-site.margin, join_style="mitre")
    for run in runs:
        check_refinement_deadline(deadline)
        key = run.road_id
        port = next((g for g in graph.ports if run.contains(g.position)), None)
        gate = port.id if port else None
        points = tuple(domain.frame.to_world(p) for p in run.ends)
        road = make_segment(key, "main", "a", "b", points, domain.width, "two_way")
        pavement = derive_segment_polygon(road)
        if gate is not None:
            # Clip only the exterior cap at the gate setback, never carve
            # around obstructions. Do not keep just one disconnected piece.
            pavement = pavement.intersection(setback)
        if (pavement.geom_type != "Polygon" or pavement.is_empty or pavement.interiors
                or not available.covers(pavement)):
            return None
        polygon = [(float(x), float(y)) for x, y in list(pavement.exterior.coords)[:-1]]
        aisles.append(ParkingAisle(
            id=key, polygon=polygon, role=("exit" if not port.entry else "main") if port else "aisle",
            directionality="two_way",
            angle_degrees=(domain.frame.angle + 90 * run.axis) % 360,
            connected_to_entrance_id=gate, connected_aisle_ids=tuple(sorted(neighbors[key])),
        ))
    record = {
        "version": GRAPH_VERSION, "skeleton_id": skeleton.skeleton_id, "cycle_rank": graph.cycle_rank,
        "nodes": [{"id": n.id, "point": list(n.point), "gate_id": n.source_id} for n in skeleton.nodes],
        "edges": [{"id": e.id, "from": e.start_node_id, "to": e.end_node_id, "width": e.width,
                   "directionality": e.directionality, "run_id": edge_runs[e.id]} for e in skeleton.segments],
        "runs": {r.road_id: by_run[r.road_id] for r in runs},
        "movements": [{"from": m.from_segment_id, "to": m.to_segment_id,
                       "via": m.via_node_id, "kind": m.movement_kind} for m in skeleton.movements],
    }
    return Network(graph, skeleton, runs, tuple(aisles), record)


def restore_graph(domain: Domain, record: dict[str, Any]) -> RoadGraph | None:
    """Re-node saved centerlines. Never import a previous validation result."""
    if not isinstance(record, dict) or record.get("version") != GRAPH_VERSION:
        return None
    try:
        vertices = {n["id"]: domain.frame.to_local(n["point"]) for n in record["nodes"]}
        edges = [Link.between(vertices[e["from"]], vertices[e["to"]]) for e in record["edges"]]
        return RoadGraph.build(edges, domain.ports)
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def publication_error(layout: LayoutResult, road: dict[str, Any]) -> str | None:
    """Cross-check the published network, geometry and each actual gate-to-gate journey."""
    from openparkcad.maneuver_validation import _centerline_crossing_rule

    site = layout.site
    meta = site.metadata
    record = meta.get("road_graph")
    if not isinstance(record, dict) or not meta.get("skeleton_id") or meta.get("skeleton_family") != FAMILY:
        return "missing road graph identity"
    domain = Domain.from_site(site)
    graph = restore_graph(domain, record)
    rebuilt = compile_network(site, domain, graph, float("inf")) if graph else None
    if (not rebuilt or rebuilt.skeleton.skeleton_id != meta["skeleton_id"] or rebuilt.record != record
            or rebuilt.aisles != tuple(layout.aisles)):
        return "road graph is inconsistent with the final pavement"
    assigned = {s.served_by_aisle_id for s in layout.stalls}
    stalls = {s.id: s for s in layout.stalls}
    runs = {r.road_id: r for r in rebuilt.runs}
    config = parse_road_network_mapping(site.optimization.get("road_network"))
    if (not assigned.issubset(runs)
            or parallel_count(runs[k] for k in assigned) > config.max_parallel_aisles):
        return "invalid road graph parking assignment"
    entries = {p.id for p in domain.ports if p.entry}
    exits = {p.id for p in domain.ports if p.exit}
    trips = road.get("journeys")
    if (not layout.stalls or not isinstance(trips, list) or len(trips) != layout.stall_count
            or road.get("stall_count") != layout.stall_count or road.get("stall_coverage") != layout.stall_count):
        return "incomplete road graph journey coverage"
    passed = set()
    check_side = _centerline_crossing_rule(site) == "forbidden"
    ox, oy = domain.frame.origin
    cosine, sine = domain.frame.rotation
    for trip in trips:
        if (not isinstance(trip, dict) or trip.get("status") != "passed" or trip.get("valid") is not True
                or trip.get("continuity_valid") is not True or trip.get("entrance_id") not in entries
                or trip.get("exit_id") not in exits or not trip.get("parked_pose")
                or not trip.get("inbound_transition_ids") or not trip.get("outbound_transition_ids")):
            return "invalid road graph journey"
        details = trip.get("details")
        if (not isinstance(details, dict) or details.get("valid") is not True
                or details.get("rechecked") is not True):
            return "missing road graph journey recheck"
        path = details.get("trajectory")
        stall = stalls.get(trip.get("stall_id"))
        if (not stall or not isinstance(path, list) or not path or not isinstance(path[0], dict)
                or not isinstance(path[-1], dict) or path[0].get("region") != "road"
                or path[-1].get("region") != "road"):
            return "incomplete road graph trajectory"
        run = runs[stall.served_by_aisle_id]
        nx, ny = (-sine, cosine) if run.axis == 0 else (cosine, sine)
        sx, sy = stall.polygon[0]
        side = 1 if (sx - ox) * nx + (sy - oy) * ny > run.offset else -1
        parking = False
        departed = False
        for p in path:
            if not isinstance(p, dict) or p.get("region") not in ("road", "parking"):
                return "unknown road graph trajectory phase"
            try:
                if not (math.isfinite(p["x"]) and math.isfinite(p["y"]) and math.isfinite(p["heading_degrees"])):
                    return "non-finite trajectory pose"
            except (KeyError, TypeError, OverflowError):
                return "missing trajectory pose"
            if p["region"] == "road":
                departed = parking
                continue
            if departed:
                return "discontinuous road graph parking motion"
            parking = True
            if check_side:
                offset = (p["x"] - ox) * nx + (p["y"] - oy) * ny
                if not math.isfinite(offset) or side * (offset - run.offset) < -1e-6:
                    return "parking rear axle crosses forbidden aisle centerline"
        if not parking:
            return "missing road graph parking motion"
        passed.add(trip.get("stall_id"))
    if len(passed) != layout.stall_count or passed != set(stalls):
        return "road graph journeys do not match final stalls"
    return None
