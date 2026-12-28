"""Bounded parallel-ladder candidates for the opt-in road-network search."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from shapely import get_coordinates
from shapely.affinity import affine_transform
from shapely.geometry import LineString, Point as ShapelyPoint
from shapely.geometry.base import BaseGeometry

from openparkcad.models import SiteSpec, is_articulated_vehicle
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.road_skeleton import (
    ROAD_SKELETON_VERSION,
    RoadSkeleton,
    SkeletonValidationError,
    make_movement,
    make_node,
    make_segment,
    make_skeleton,
)
from openparkcad.road_skeleton_geometry import derive_segment_polygon
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.site_constraints import site_usable_area

GENERATOR_VERSION = "parallel-ladder-1"
SIDE_WING_LOOP_VERSION = "paired-side-wing-loops-1"
ASYMMETRIC_WING_LOOP_VERSION = "paired-side-wing-loops-2"
FAILURE_NO_GEOMETRIC_CORRIDOR = "no_geometric_corridor"
MIN_PARKING_AISLES = 2


@dataclass(frozen=True)
class LadderSearchConfig:
    max_skeletons: int = 16
    dominant_axis_count: int = 2
    max_parallel_aisles: int = 6
    cross_aisle_policy: str = "entry_end"
    allow_one_way_loop: bool = False


@dataclass(frozen=True)
class LadderCandidate:
    skeleton: RoadSkeleton
    prefilter_score: float
    prefilter_components: Mapping[str, float]
    axis_degrees: float
    aisle_count: int
    policy: str
    candidate_id: str | None = None


@dataclass
class LadderGenerationResult:
    candidates: list[LadderCandidate] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    truncated: bool = False
    failure_class: str | None = None
    notes: list[str] = field(default_factory=list)


def _primary_entrance(site):
    return next((gate for gate in site.entrances
                 if gate.mode != "exit_only" and "enter" in gate.allowed_movements), site.entrances[0])


def _append_dedicated_exits(site, usable, entrance, nodes, segments, movements, aisle_width,
                            *, include_shared_connections=True):
    """Connect real gates, keeping turning width inside narrow rigid exits."""
    from openparkcad.road_skeleton_validation import DRIVEABLE_AREA_TOLERANCE

    gates = sorted((gate for gate in site.entrances if gate.id != entrance.id
                    and (gate.mode == "exit_only" or (include_shared_connections and gate.mode == "shared"))
                    and "exit" in gate.allowed_movements), key=lambda gate: (gate.width < aisle_width, gate.id))
    if not gates:
        return ()
    connected = []
    minx, miny, maxx, maxy = usable.bounds
    distance = 2 * math.hypot(maxx-minx, maxy-miny) + aisle_width
    for gate in gates:
        if len(connected) >= 2:
            break
        index = len(connected)
        shared = gate.mode == "shared" and "enter" in gate.allowed_movements
        flared = gate.width < aisle_width
        if flared:
            # Preserve established wide-gate geometry; narrow gates are a fallback.
            if connected and any(item.width >= aisle_width for item in gates if item.id in connected):
                break
            vehicle = site.vehicle
            if gate.mode != "exit_only" or vehicle is None or is_articulated_vehicle(vehicle):
                continue
            required_width = vehicle.width + 2 * max(vehicle.swept_path_margin, 0.0)
            if not math.isfinite(required_width) or required_width <= 0 or gate.width < required_width:
                continue
        radians = math.radians(gate.heading_degrees)
        inward = (math.cos(radians), math.sin(radians))
        ray = LineString([gate.center, (gate.center[0]+distance*inward[0], gate.center[1]+distance*inward[1])])
        proposals = []
        for segment in segments:
            if segment.role not in {"parking_aisle", "cross_aisle", "main", "spine"}:
                continue
            contact = LineString(segment.centerline).intersection(ray)
            for x,y in get_coordinates(contact):
                depth = (x-gate.center[0])*inward[0] + (y-gate.center[1])*inward[1]
                if depth > aisle_width:
                    proposals.append((depth, segment.id, (float(x),float(y))))
        for depth, target_id, point in sorted(proposals):
            if flared:
                # The broad approach's round end cap stays inside the site.
                # The following straight segment uses the actual gate width.
                inset = aisle_width/2 + 0.05
                neck = (gate.center[0]+inset*inward[0], gate.center[1]+inset*inward[1])
                road = make_segment(f"S-EXIT-{index}", "exit", f"N-EXIT-JOIN-{index}", f"N-EXIT-NECK-{index}",
                                    (point, neck), aisle_width, "one_way", parking_sides=("none",),
                                    source={"generator":"dedicated-exit-flared-1", "gate_id":gate.id})
                throat = make_segment(f"S-EXIT-THROAT-{index}", "exit", f"N-EXIT-NECK-{index}", f"N-EXIT-{index}",
                                      (neck, gate.center), gate.width, "one_way", parking_sides=("none",),
                                      source={"generator":"dedicated-exit-flared-1", "gate_id":gate.id})
                roads = [road, throat]
            else:
                road = make_segment(f"S-EXIT-{index}", "main" if shared else "exit", f"N-EXIT-JOIN-{index}", f"N-EXIT-{index}",
                                    (point, gate.center), aisle_width, "two_way" if shared else "one_way", parking_sides=("none",),
                                    source={"generator": "shared-gate-ray-1" if shared else "dedicated-exit-ray-2", "gate_id": gate.id})
                roads = [road]
            pavements = [(item,derive_segment_polygon(item)) for item in roads]
            outside_gate = ShapelyPoint(gate.center).buffer((gate.width if flared else aisle_width)/2+0.05)
            if any(pavement.difference(usable.buffer(DRIVEABLE_AREA_TOLERANCE)).difference(outside_gate).area > 1e-4
                   for _,pavement in pavements):
                continue
            joins = []
            for existing in segments:
                for item,pavement in pavements:
                    overlap = pavement.intersection(derive_segment_polygon(existing))
                    if overlap.is_empty or overlap.area <= 1e-4:
                        continue
                    contact_point = overlap.representative_point()
                    joins.append((existing.id, item.id, (contact_point.x,contact_point.y)))
            if target_id not in {sid for sid,rid,_ in joins if rid == road.id}:
                continue
            nodes.extend((make_node(f"N-EXIT-JOIN-{index}", "junction", point),
                          make_node(f"N-EXIT-{index}", "entrance_port", gate.center,
                                    heading_degrees=gate.heading_degrees, source_id=gate.id)))
            if flared:
                nodes.append(make_node(f"N-EXIT-NECK-{index}", "junction", neck))
                movements.append(make_movement(f"M-EXIT-NECK-{index}",road.id,throat.id,f"N-EXIT-NECK-{index}","straight"))
            for number,(sid,rid,contact_point) in enumerate(joins):
                junction = f"N-EXIT-CONTACT-{index}-{number}"
                nodes.append(make_node(junction, "junction", contact_point))
                movements.append(make_movement(f"M-EXIT-JOIN-{index}-{number}", sid, rid, junction, "diverge"))
                if shared:
                    movements.append(make_movement(f"M-GATE-IN-{index}-{number}", rid, sid, junction, "merge"))
            segments.extend(roads)
            exit_road = roads[-1]
            movements.append(make_movement(f"M-EXIT-{index}", exit_road.id, exit_road.id, f"N-EXIT-{index}", "exit"))
            if shared:
                movements.append(make_movement(f"M-GATE-ENTRY-{index}", road.id, road.id, f"N-EXIT-{index}", "enter"))
            connected.append(gate.id)
            break
    return tuple(connected)



def read_ladder_config(site: SiteSpec, override: Mapping[str, Any] | None = None) -> LadderSearchConfig:
    raw = dict((site.optimization or {}).get("road_network") or {})
    if override:
        raw.update(dict(override))
    parsed = parse_road_network_mapping(raw)
    return LadderSearchConfig(
        max_skeletons=parsed.max_skeletons,
        dominant_axis_count=parsed.dominant_axis_count,
        max_parallel_aisles=parsed.max_parallel_aisles,
        cross_aisle_policy=parsed.cross_aisle_policy,
        allow_one_way_loop=False,
    )


def generate_parallel_ladder_skeletons(
    site: SiteSpec,
    *,
    config: LadderSearchConfig | Mapping[str, Any] | None = None,
) -> LadderGenerationResult:
    """Keep geometric seed diversity; optional connections belong to refinements."""
    settings = config if isinstance(config, LadderSearchConfig) else read_ladder_config(site, config)
    primary = _primary_entrance(site)
    optional = [gate for gate in site.entrances if gate.id != primary.id
                and gate.mode == "shared" and "exit" in gate.allowed_movements
                and gate.width >= site.aisle_width]
    if not optional:
        return _generate_parallel_ladder_skeletons(site, config=settings)
    incumbent = _generate_parallel_ladder_skeletons(site, config=settings, include_shared_connections=False)
    primary_can_exit = primary.mode != "entry_only" and "exit" in primary.allowed_movements
    dedicated_exit_available = any(c.skeleton.source.get("connected_exit_ids") for c in incumbent.candidates)
    if primary_can_exit or dedicated_exit_available:
        incumbent.notes.append("geometric seeds preserved; optional shared connections use bounded refinement slots")
        return incumbent
    connected = _generate_parallel_ladder_skeletons(site, config=settings, include_shared_connections=True)
    counts = {key:incumbent.counts.get(key, 0)+connected.counts.get(key, 0)
              for key in incumbent.counts.keys() | connected.counts.keys()}
    counts["retained"] = len(connected.candidates)
    counts["terminal_fallback_retained"] = connected.counts.get("terminal_fallback_retained", 0)
    counts["entry_station_retained"] = connected.counts.get("entry_station_retained", 0)
    return LadderGenerationResult(candidates=connected.candidates, counts=counts,
        truncated=incumbent.truncated or connected.truncated,
        failure_class=connected.failure_class,
        notes=[*incumbent.notes, *connected.notes,
               "no incumbent exit port; retain connected geometric seed diversity under original seed cap"])


def _generate_parallel_ladder_skeletons(
    site: SiteSpec,
    *,
    config: LadderSearchConfig | Mapping[str, Any] | None = None,
    include_shared_connections: bool = True,
) -> LadderGenerationResult:
    settings = config if isinstance(config, LadderSearchConfig) else read_ladder_config(site, config)
    result = LadderGenerationResult(
        counts={
            "generated": 0,
            "deduplicated": 0,
            "prefilter_passed": 0,
            "retained": 0,
            "rejected_width": 0,
            "rejected_geometry": 0,
            "omitted_by_cap": 0,
            "terminal_attempts": 0,
            "terminal_fallback_retained": 0,
            "entry_station_attempts": 0,
            "entry_station_retained": 0,
        }
    )
    usable = site_usable_area(site, "aisle")
    if usable.is_empty:
        result.failure_class = FAILURE_NO_GEOMETRIC_CORRIDOR
        return result
    aisle_width = float(site.aisle_width)
    stall_depth = float(site.stall.length)
    pitch = aisle_width + 2.0 * stall_depth
    min_length = max(2.0 * float(site.stall.width), 8.0)
    axes = _candidate_axes(site, usable, settings.dominant_axis_count)
    policies = ["both_ends", "entry_end"] if settings.cross_aisle_policy == "both_ends" else ["entry_end"]
    raw: list[LadderCandidate] = []
    seen: set[str] = set()
    for _origin, heading in axes:
        for policy in policies:
            for count in range(MIN_PARKING_AISLES, settings.max_parallel_aisles + 1):
                built, attempts, entry_attempts = _build_with_terminal_fallback(
                    site, usable, heading, count, policy, aisle_width, stall_depth, pitch, min_length,
                    include_shared_connections=include_shared_connections
                )
                result.counts["generated"] += attempts
                result.counts["terminal_attempts"] += attempts - 1 - entry_attempts
                result.counts["entry_station_attempts"] += entry_attempts
                result.counts["rejected_geometry"] += attempts - 1
                if built is None:
                    result.counts["rejected_geometry"] += 1
                    continue
                skeleton, components = built
                if any(abs(segment.width - aisle_width) > 1e-9 for segment in skeleton.segments):
                    result.counts["rejected_width"] += 1
                    continue
                issues = validate_skeleton(skeleton, site=site)
                if issues:
                    result.counts["rejected_geometry"] += 1
                    continue
                result.counts["prefilter_passed"] += 1
                if skeleton.skeleton_id in seen:
                    result.counts["deduplicated"] += 1
                    result.notes.append(f"dedup {skeleton.skeleton_id}")
                    continue
                seen.add(skeleton.skeleton_id)
                raw.append(
                    LadderCandidate(
                        skeleton=skeleton,
                        prefilter_score=_prefilter_score(components),
                        prefilter_components=components,
                        axis_degrees=heading,
                        aisle_count=count,
                        policy=policy,
                    )
                )
    # A fallback's optimistic score must not evict a feasible full-depth seed
    # before expensive validation gets a chance to assess either layout.
    # Competing shortened corridors can trade aisle count for usable depth.
    # Estimate their actual stall catalogs before the seed cap discards either.
    # Full-depth seeds retain priority; estimates never establish feasibility.
    from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules

    shortened = [c for c in raw if "terminal_u" in c.skeleton.source]
    raw_estimates = ({c.skeleton.skeleton_id:
                     len(build_and_select_ladder_modules(site, c.skeleton, backend="greedy").selected_stalls)
                     for c in shortened} if len(shortened) > 1 else {})
    raw.sort(key=lambda item: ("entry_u" in item.skeleton.source,
                              "terminal_u" in item.skeleton.source,
                              -raw_estimates.get(item.skeleton.skeleton_id, 0),
                              -round(item.prefilter_score, 8), item.skeleton.skeleton_id))
    if raw_estimates:
        result.notes.append("shortened_corridor_raw_module_priority_not_verified_capacity-1")
    retained = raw[: settings.max_skeletons]
    # Even full-depth seeds may miss feasible circulation in unequal side wings.
    # Raw catalogs order proposals only; complete validation decides acceptance.
    if settings.max_parallel_aisles >= 2:
        from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules

        incumbent_raw = max((len(build_and_select_ladder_modules(site, c.skeleton, backend="greedy").selected_stalls)
                             for c in retained), default=0)
        if not incumbent_raw or settings.max_skeletons > 1:
            for _origin, heading in axes:
                result.counts["generated"] += 1
                built = _build_side_wing_loops(site, usable, heading, aisle_width, stall_depth, min_length,
                                              max_parking_aisles=settings.max_parallel_aisles,
                                              include_shared_connections=include_shared_connections)
                if built is None or validate_skeleton(built[0], site=site):
                    result.counts["rejected_geometry"] += 1
                    continue
                skeleton, components = built
                result.counts["prefilter_passed"] += 1
                proposal_raw = len(build_and_select_ladder_modules(site, skeleton, backend="greedy").selected_stalls)
                shortlist_shortened = not retained or all("terminal_u" in c.skeleton.source for c in retained)
                endpoints = skeleton.source.get("wing_terminal_us", ())
                unequal_wings = (skeleton.source.get("topology_variant") == ASYMMETRIC_WING_LOOP_VERSION
                                 and len(endpoints) == 2 and abs(endpoints[0] - endpoints[1]) > 1e-7)
                # Preserve the first incumbent and obey the configured seed cap.
                # Raw stall counts are proposals, not a feasibility oracle.
                if not proposal_raw or not (unequal_wings or (shortlist_shortened and proposal_raw > incumbent_raw)):
                    continue
                candidate = LadderCandidate(skeleton=skeleton, prefilter_score=_prefilter_score(components),
                                            prefilter_components=components, axis_degrees=heading,
                                            aisle_count=int(components["aisle_count"]), policy="entry_end")
                raw.append(candidate)
                retained = ([retained[0], candidate, *retained[1:]] if incumbent_raw else
                            [candidate, *retained])[:settings.max_skeletons]
                result.notes.append("bounded unequal-wing diversity proposal; original first incumbent preserved")
                break
    result.candidates = retained
    result.truncated = len(raw) > settings.max_skeletons
    result.counts["retained"] = len(retained)
    result.counts["terminal_fallback_retained"] = sum("terminal_u" in c.skeleton.source for c in retained)
    result.counts["entry_station_retained"] = sum("entry_u" in c.skeleton.source for c in retained)
    result.counts["omitted_by_cap"] = max(len(raw) - len(retained), 0)
    if not retained:
        result.failure_class = FAILURE_NO_GEOMETRIC_CORRIDOR
    return result


def _build_side_wing_loops(site, usable, heading, aisle_width, stall_depth, min_length,
                          *, road_gap=0.0, terminal_u=None, wing_terminal_us=None,
                          max_parking_aisles=None, include_shared_connections=True):
    cap = read_ladder_config(site).max_parallel_aisles if max_parking_aisles is None else max_parking_aisles
    if cap < 2:
        return None
    if wing_terminal_us is None:
        uniform = _build_uniform_side_wing_loops(site, usable, heading, aisle_width, stall_depth,
                                                min_length, road_gap=road_gap, terminal_u=terminal_u,
                                                include_shared_connections=include_shared_connections)
        if uniform is not None and not validate_skeleton(uniform[0], site=site):
            return uniform
    return _build_asymmetric_side_wing_loops(site, usable, heading, aisle_width, stall_depth,
                                             min_length, road_gap=road_gap, terminal_u=terminal_u,
                                             wing_terminal_us=wing_terminal_us, max_parking_aisles=cap,
                                             include_shared_connections=include_shared_connections)


def _build_uniform_side_wing_loops(site, usable, heading, aisle_width, stall_depth, min_length,
                                  *, road_gap=0.0, terminal_u=None, include_shared_connections=True):
    """Bounded outside parking pair with same-width inner return lanes.

    This only proposes pavement. Skeleton/site checks and complete occupied
    vehicle journeys still determine whether it is a usable layout.
    """
    from openparkcad.vehicle_kinematics import rear_axle_turning_radius

    if site.vehicle is None:
        return None
    resolution = rear_axle_turning_radius(site.vehicle)
    radius = resolution.rear_axle_radius
    if not resolution.valid or radius is None:
        return None
    u_min, v_min, u_max, v_max = _local_bounds(usable, _primary_entrance(site).center, heading)
    edge_offset = stall_depth + aisle_width / 2.0 + radius / 2.0
    pitch = v_max - v_min - 2.0 * edge_offset + road_gap
    return_offset = 2.0 * radius + aisle_width / 4.0
    if pitch <= 2.0 * return_offset + aisle_width:
        return None
    end = u_max - aisle_width if terminal_u is None else min(terminal_u, u_max - aisle_width)
    built = _build_one(site, usable, heading, 2, "entry_end", aisle_width, stall_depth,
                       pitch, min_length, terminal_u=end, include_shared_connections=include_shared_connections)
    if built is None:
        return None
    base, components = built
    nodes = [node for node in base.nodes if not node.id.endswith("TIP")]
    segments = [segment for segment in base.segments if not segment.id.startswith("S-TURN")]
    movements = [movement for movement in base.movements if not movement.id.startswith("M-TURN")]
    frame = _primary_entrance(site).center
    entry_u = _to_local(next(node.point for node in nodes if node.id == "N-GATE"), frame, heading)[0]
    for i in range(2):
        park_far = next(node for node in nodes if node.id == f"N-A{i}-FAR")
        far_u, park_v = _to_local(park_far.point, frame, heading)
        return_v = park_v + return_offset if i == 0 else park_v - return_offset
        far_id, near_id = f"N-RETURN-{i}-FAR", f"N-RETURN-{i}-NEAR"
        far, near = _to_world(far_u, return_v, frame, heading), _to_world(entry_u, return_v, frame, heading)
        nodes.extend((make_node(far_id, "junction", far, heading_degrees=heading),
                      make_node(near_id, "junction", near, heading_degrees=heading)))
        loop_id, return_id = f"S-LOOP-{i}", f"S-RETURN-{i}"
        segments.extend((make_segment(loop_id, "turnaround", park_far.id, far_id, (park_far.point, far),
                                      aisle_width, "two_way", parking_sides=("none",)),
                         make_segment(return_id, "cross_aisle", far_id, near_id, (far, near),
                                      aisle_width, "two_way", parking_sides=("none",))))
        for label, left, right, junction in (("FAR", f"S-PARK-{i}", loop_id, park_far.id),
                                             ("RETURN", loop_id, return_id, far_id),
                                             ("ENTRY", return_id, "S-CROSS-ENTRY", near_id)):
            movements.extend((make_movement(f"M-LOOP-{i}-{label}-A", left, right, junction, "left"),
                              make_movement(f"M-LOOP-{i}-{label}-B", right, left, junction, "right")))
    skeleton = make_skeleton(family=base.family, nodes=nodes, segments=segments, movements=movements,
                             entrance_ids=base.entrance_ids, source={**dict(base.source),
                             "topology_variant": SIDE_WING_LOOP_VERSION,
                             "return_lane_offset_m": return_offset}, site=site, strict=False)
    components = {**components, "road_area": sum(derive_segment_polygon(s).area for s in skeleton.segments),
                  "dead_end_length": 0.0, "side_wing_loops": 2.0}
    return skeleton, components


def _build_asymmetric_side_wing_loops(site, usable, heading, aisle_width, stall_depth, min_length,
                                     *, road_gap, terminal_u, wing_terminal_us, max_parking_aisles, include_shared_connections=True):
    """At most four boundary stations per wing and four return-lane choices.

    An expanded return lane can host stalls only within the parking-road cap.
    Individual pavement checks prune proposals; the unchanged skeleton validator
    checks their composition, including all declared throat contacts.
    """
    from itertools import product
    from openparkcad.road_skeleton_validation import DRIVEABLE_AREA_TOLERANCE

    frame = _primary_entrance(site).center
    terminals = sorted({round(_to_local(p, frame, heading)[0] - aisle_width, 8)
                        for p in get_coordinates(usable)}, reverse=True)
    terminals = [u for u in terminals if u > min_length and (terminal_u is None or u <= terminal_u + 1e-7)][:4]
    base = None
    for end in terminals:
        built = _build_uniform_side_wing_loops(site, usable, heading, aisle_width, stall_depth,
                                               min_length, road_gap=road_gap, terminal_u=end,
                                               include_shared_connections=include_shared_connections)
        if built is not None:
            base, components = built
            break
    if base is None:
        return None
    minimal_offset = base.source["return_lane_offset_m"]
    default_gap = 2.0 * max(site.vehicle.swept_path_margin, 0.0) + .05
    parking_offset = max(minimal_offset, aisle_width + 2.0 * stall_depth + default_gap)
    usable_pavement = usable.buffer(DRIVEABLE_AREA_TOLERANCE)
    options = []
    for i in range(2):
        near = next(n for n in base.nodes if n.id == f"N-A{i}-NEAR")
        entry_u, park_v = _to_local(near.point, frame, heading)
        choices = []
        for parking in (False, True):
            if parking and max_parking_aisles <= 2:
                continue
            offset = parking_offset if parking else minimal_offset
            return_v = park_v + offset if i == 0 else park_v - offset
            for end in terminals:
                if wing_terminal_us is not None and end > wing_terminal_us[i] + 1e-7:
                    continue
                if end - entry_u < min_length:
                    continue
                points = {f"N-A{i}-FAR": _to_world(end, park_v, frame, heading),
                          f"N-RETURN-{i}-FAR": _to_world(end, return_v, frame, heading),
                          f"N-RETURN-{i}-NEAR": _to_world(entry_u, return_v, frame, heading)}
                by_id = {n.id: points.get(n.id, n.point) for n in base.nodes}
                roads = [replace(s, centerline=(by_id[s.start_node_id], by_id[s.end_node_id]))
                         for s in base.segments if s.id in (f"S-PARK-{i}", f"S-LOOP-{i}", f"S-RETURN-{i}")]
                if any(derive_segment_polygon(s).difference(usable_pavement).area > 1e-4 for s in roads):
                    continue
                choices.append((end, offset, parking, points))
                break
        if not choices:
            return None
        options.append(choices)
    combinations = sorted(product(*options), key=lambda pair: (
        -sum((end - entry_u) * (2 if parking else 1) for end, offset, parking, points in pair),
        tuple(-end for end, offset, parking, points in pair)))
    for pair in combinations:
        count = 2 + sum(choice[2] for choice in pair)
        if count > max_parking_aisles:
            continue
        new_points = {key: point for choice in pair for key, point in choice[3].items()}
        nodes = [replace(n, point=new_points.get(n.id, n.point)) for n in base.nodes]
        by_id = {n.id: n.point for n in nodes}
        parking_returns = {f"S-RETURN-{i}" for i, choice in enumerate(pair) if choice[2]}
        segments = [replace(s, centerline=(by_id[s.start_node_id], by_id[s.end_node_id]),
                            role="parking_aisle" if s.id in parking_returns else s.role,
                            parking_sides=("left", "right") if s.id in parking_returns else s.parking_sides)
                    for s in base.segments]
        movements = list(base.movements)
        gate_u, gate_v = _to_local(by_id["N-GATE"], frame, heading)
        for i in range(2):
            return_v = _to_local(by_id[f"N-RETURN-{i}-NEAR"], frame, heading)[1]
            if abs(return_v - gate_v) < aisle_width:
                junction = f"N-GATE-RETURN-{i}"
                nodes.append(make_node(junction, "junction", _to_world(gate_u, (return_v + gate_v) / 2,
                                                                       frame, heading)))
                movements.extend((make_movement(f"M-GATE-RETURN-{i}-IN", "S-THROAT", f"S-RETURN-{i}", junction, "merge"),
                                  make_movement(f"M-GATE-RETURN-{i}-OUT", f"S-RETURN-{i}", "S-THROAT", junction, "diverge")))
        skeleton = make_skeleton(family=base.family, nodes=nodes, segments=segments, movements=movements,
                                 entrance_ids=base.entrance_ids, source={**dict(base.source),
                                 "topology_variant": ASYMMETRIC_WING_LOOP_VERSION,
                                 "wing_terminal_us": [choice[0] for choice in pair],
                                 "return_lane_offsets_m": [choice[1] for choice in pair],
                                 "parking_return_ids": sorted(parking_returns), "aisle_count": count},
                                 site=site, strict=False)
        if validate_skeleton(skeleton, site=site):
            continue
        return skeleton, {**components, "aisle_count": float(count),
                          "parking_length": sum(LineString(s.centerline).length for s in segments if s.role == "parking_aisle"),
                          "road_area": sum(derive_segment_polygon(s).area for s in segments)}
    return None


def _candidate_axes(site: SiteSpec, usable: BaseGeometry, limit: int) -> list[tuple[tuple[float, float], float]]:
    entrance = _primary_entrance(site)
    entrance_heading = float(entrance.heading_degrees) % 360.0
    axes: list[tuple[tuple[float, float], float]] = [(entrance.center, entrance_heading)]
    minx, miny, maxx, maxy = usable.bounds
    axes.append((entrance.center, 0.0 if (maxx - minx) >= (maxy - miny) else 90.0))
    rectangle = usable.minimum_rotated_rectangle
    coords = list(rectangle.exterior.coords)
    if len(coords) >= 2:
        heading = (math.degrees(math.atan2(coords[1][1] - coords[0][1], coords[1][0] - coords[0][0])) + 360.0) % 180.0
        axes.append((entrance.center, heading))
    unique: list[tuple[tuple[float, float], float]] = []
    for index, (origin, heading) in enumerate(axes):
        heading = heading % 360.0
        if index and math.cos(math.radians(heading - entrance_heading)) < -1e-9:
            heading = (heading + 180.0) % 360.0
        if any(min(abs(heading - other[1]) % 180.0, 180.0 - abs(heading - other[1]) % 180.0) < 8.0 for other in unique):
            continue
        unique.append((origin, heading))
        if len(unique) >= limit:
            break
    return unique[:limit] or [(entrance.center, entrance_heading)]


def _build_with_terminal_fallback(site, usable, heading, count, policy, aisle_width,
                                  stall_depth, pitch, min_length, *, include_shared_connections=True):
    """Preserve existing seeds, then try bounded inward entry stations."""
    built = _build_one(site, usable, heading, count, policy, aisle_width, stall_depth, pitch, min_length,
                       include_shared_connections=include_shared_connections)
    attempts = 1
    if built is not None and not validate_skeleton(built[0], site=site):
        return built, attempts, 0
    full_end = _local_bounds(usable, _primary_entrance(site).center, heading)[2] - aisle_width / 2
    terminals = sorted({round(_to_local(p, _primary_entrance(site).center, heading)[0] - aisle_width / 2, 8)
                        for p in get_coordinates(usable)}, reverse=True)
    terminals = [u for u in terminals if u < full_end - 1e-6 and u > min_length][:4]
    for terminal in terminals:
        attempts += 1
        built = _build_one(site, usable, heading, count, policy, aisle_width, stall_depth, pitch,
                           min_length, terminal_u=terminal, include_shared_connections=include_shared_connections)
        if built is not None and not validate_skeleton(built[0], site=site):
            return built, attempts, 0
    # A narrow entrance neck may widen only farther inside the site. Moving
    # the rear terminal cannot make its entry cross aisle fit. Propose up to
    # four boundary-derived entry stations, with the same bounded rear ends.
    entries = sorted({round(_to_local(p, _primary_entrance(site).center, heading)[0]
                            + aisle_width / 2, 8) for p in get_coordinates(usable)})
    entries = [u for u in entries if min_length < u < full_end - min_length][:4]
    entry_attempts = 0
    for entry in entries:
        for terminal in [None, *terminals]:
            attempts += 1
            entry_attempts += 1
            built = _build_one(site, usable, heading, count, policy, aisle_width,
                               stall_depth, pitch, min_length, terminal_u=terminal,
                               entry_u=entry, include_shared_connections=include_shared_connections)
            if built is not None and not validate_skeleton(built[0], site=site):
                return built, attempts, entry_attempts
    return None, attempts, entry_attempts


def _minimum_entry_station(site, u_min, aisle_width):
    """Leave room for both gate tangents, including the outbound front overhang."""
    from openparkcad.road_traversal_models import parse_traversal_policy
    from openparkcad.swept_path import resolve_vehicle_overhangs
    from openparkcad.vehicle_kinematics import rear_axle_turning_radius

    station = max(u_min, 0.0) + aisle_width / 2
    vehicle = site.vehicle
    if parse_traversal_policy(site).requested and vehicle is not None:
        radius = rear_axle_turning_radius(vehicle)
        overhangs = resolve_vehicle_overhangs(vehicle)
        if radius.valid and radius.rear_axle_radius is not None and overhangs.valid:
            reach = max(vehicle.wheelbase + overhangs.front_overhang, overhangs.rear_overhang)
            station = max(station, radius.rear_axle_radius + reach + vehicle.swept_path_margin + 0.05)
    return station


def _build_one(
    site: SiteSpec,
    usable: BaseGeometry,
    heading: float,
    count: int,
    policy: str,
    aisle_width: float,
    stall_depth: float,
    pitch: float,
    min_length: float,
    *,
    terminal_u: float | None = None,
    entry_u: float | None = None,
    lane_centers: tuple[float, ...] | None = None,
    include_shared_connections: bool = True,
) -> tuple[RoadSkeleton, dict[str, float]] | None:
    entrance = _primary_entrance(site)
    frame = entrance.center
    pack = (count - 1) * pitch + aisle_width
    u_min, v_min, u_max, v_max = _local_bounds(usable, frame, heading)
    if pack > (v_max - v_min) + 1e-6:
        return None
    v0 = (v_min + v_max - pack) / 2.0
    aisle_vs = [v0 + aisle_width / 2.0 + i * pitch for i in range(count)]
    ev = _to_local(entrance.center, frame, heading)[1]
    if lane_centers is not None:
        if (len(lane_centers) != count or any(not math.isfinite(v) for v in lane_centers)
                or any(b - a < pitch - 1e-7 for a, b in zip(lane_centers, lane_centers[1:]))):
            return None
        aisle_vs = list(lane_centers)
    elif not (aisle_vs[0] - aisle_width - 1e-7 <= ev <= aisle_vs[-1] + aisle_width + 1e-7):
        shift = ev - (aisle_vs[0] + aisle_vs[-1]) / 2.0
        aisle_vs = [v + shift for v in aisle_vs]
        if aisle_vs[0] - aisle_width / 2.0 < v_min - 0.2 or aisle_vs[-1] + aisle_width / 2.0 > v_max + 0.2:
            return None
    u_entry = _minimum_entry_station(site, u_min, aisle_width)
    from openparkcad.road_traversal_models import parse_traversal_policy

    traversal_requested = parse_traversal_policy(site).requested
    if entry_u is not None:
        u_entry = max(u_entry, entry_u)
    u_far = u_max - aisle_width / 2.0
    if terminal_u is not None:
        u_far = min(u_far, terminal_u)
    park_end = u_far if policy == "both_ends" else u_far
    if park_end - u_entry < min_length:
        return None

    nodes = [
        make_node("N-ENT", "entrance_port", entrance.center, heading_degrees=entrance.heading_degrees, source_id=entrance.id)
    ]
    segments = []
    movements = []

    def world(u: float, v: float) -> tuple[float, float]:
        return _to_world(u, v, frame, heading)

    def add_node(nid: str, kind: str, u: float, v: float):
        nodes.append(make_node(nid, kind, world(u, v), heading_degrees=heading))

    def add_seg(sid: str, role: str, a_id: str, b_id: str, ua, va, ub, vb, sides) -> bool:
        a, b = world(ua, va), world(ub, vb)
        band = LineString([a, b]).buffer(aisle_width / 2.0, cap_style="flat", join_style="mitre")
        leftover = band.difference(usable.buffer(0.08))
        if leftover.area > max(0.8, 0.08 * max(band.area, 1.0)):
            return False
        segments.append(
            make_segment(
                sid,
                role,
                a_id,
                b_id,
                (a, b),
                aisle_width,
                "two_way",
                parking_sides=sides,
                source={"generator": GENERATOR_VERSION, "axis": heading, "policy": policy},
            )
        )
        return True

    pack_v0, pack_v1 = (min(aisle_vs[0], aisle_vs[-1]), max(aisle_vs[0], aisle_vs[-1]))
    ext_v0, ext_v1 = _available_v_span(usable, frame, heading, u_entry, aisle_width, pack_v0, pack_v1)
    half = aisle_width / 2.0
    cross_v0 = min(pack_v0, ext_v0 + half)
    cross_v1 = max(pack_v1, ext_v1 - half)
    if cross_v1 - cross_v0 < pack_v1 - pack_v0:
        cross_v0, cross_v1 = pack_v0, pack_v1
    add_node("N-C0", "junction", u_entry, cross_v0)
    add_node("N-C1", "junction", u_entry, cross_v1)
    if not add_seg("S-CROSS-ENTRY", "cross_aisle", "N-C0", "N-C1", u_entry, cross_v0, u_entry, cross_v1, ("none",)):
        nodes[:] = [node for node in nodes if node.id not in {"N-C0", "N-C1"}]
        cross_v0, cross_v1 = pack_v0, pack_v1
        add_node("N-C0", "junction", u_entry, cross_v0)
        add_node("N-C1", "junction", u_entry, cross_v1)
        if not add_seg("S-CROSS-ENTRY", "cross_aisle", "N-C0", "N-C1", u_entry, cross_v0, u_entry, cross_v1, ("none",)):
            return None
    if not traversal_requested and ShapelyPoint(entrance.center).distance(derive_segment_polygon(segments[-1])) > 0.51:
        return None
    gate_v = _to_local(entrance.center, frame, heading)[1]
    add_node("N-GATE", "junction", u_entry, gate_v)
    if not add_seg("S-THROAT", "cross_aisle", "N-ENT", "N-GATE", 0.0, gate_v, u_entry, gate_v, ("none",)):
        if traversal_requested:
            return None
        # Keep the entrance node even if the stub is too short to add; merge identities below.
        pass
    else:
        movements.append(make_movement("M-THROAT", "S-THROAT", "S-CROSS-ENTRY", "N-GATE", "straight"))
    entrance_segment = "S-THROAT" if traversal_requested else "S-CROSS-ENTRY"
    movements.append(make_movement("M-ENTER", entrance_segment, entrance_segment, "N-ENT", "enter"))

    for i, v in enumerate(aisle_vs):
        near_id = "N-GATE" if abs(v - gate_v) <= 1e-7 else f"N-A{i}-NEAR"
        if near_id != "N-GATE":
            add_node(near_id, "junction", u_entry, v)
        far_kind = "junction" if policy == "both_ends" else "turnaround"
        add_node(f"N-A{i}-FAR", far_kind, park_end, v)
        sid = f"S-PARK-{i}"
        if not add_seg(sid, "parking_aisle", near_id, f"N-A{i}-FAR", u_entry, v, park_end, v, ("left", "right")):
            return None
        movements.append(make_movement(f"M-T{i}-IN", "S-CROSS-ENTRY", sid, near_id, "left"))
        movements.append(make_movement(f"M-T{i}-OUT", sid, "S-CROSS-ENTRY", near_id, "right"))
        if near_id == "N-GATE" and any(s.id == "S-THROAT" for s in segments):
            movements.append(make_movement(f"M-GATE-{i}-IN", "S-THROAT", sid, near_id, "straight"))
            movements.append(make_movement(f"M-GATE-{i}-OUT", sid, "S-THROAT", near_id, "straight"))
        elif abs(v - gate_v) < aisle_width and any(s.id == "S-THROAT" for s in segments):
            # Offset entrance/parking bands can overlap without coincident
            # centerlines. Declare their shared pavement junction explicitly;
            # this is a merge, not a straight motion or a merged node identity.
            junction = f"N-GATE-LINK-{i}"
            add_node(junction, "junction", u_entry, (v + gate_v) / 2.0)
            movements.append(make_movement(f"M-GATE-{i}-IN", "S-THROAT", sid, junction, "merge"))
            movements.append(make_movement(f"M-GATE-{i}-OUT", sid, "S-THROAT", junction, "diverge"))

    if policy == "both_ends":
        add_node("N-F0", "junction", u_far, aisle_vs[0])
        add_node("N-F1", "junction", u_far, aisle_vs[-1])
        if not add_seg("S-CROSS-FAR", "cross_aisle", "N-F0", "N-F1", u_far, aisle_vs[0], u_far, aisle_vs[-1], ("none",)):
            return None
        for i, v in enumerate(aisle_vs):
            movements.append(make_movement(f"M-F{i}-IN", "S-CROSS-FAR", f"S-PARK-{i}", f"N-A{i}-FAR", "left"))
            movements.append(make_movement(f"M-F{i}-OUT", f"S-PARK-{i}", "S-CROSS-FAR", f"N-A{i}-FAR", "right"))
    else:
        for i, v in enumerate(aisle_vs):
            add_node(f"N-A{i}-TIP", "turnaround", park_end + aisle_width / 2.0, v)
            if add_seg(
                f"S-TURN-{i}",
                "turnaround",
                f"N-A{i}-FAR",
                f"N-A{i}-TIP",
                park_end,
                v,
                park_end + aisle_width / 2.0,
                v,
                ("none",),
            ):
                movements.append(make_movement(f"M-TURN-{i}", f"S-PARK-{i}", f"S-TURN-{i}", f"N-A{i}-FAR", "straight"))

    exit_ids = _append_dedicated_exits(site, usable, entrance, nodes, segments, movements, aisle_width,
                                      include_shared_connections=include_shared_connections)
    shared_ids = tuple(segment.source["gate_id"] for segment in segments
                       if segment.source.get("generator") == "shared-gate-ray-1")
    try:
        skeleton = make_skeleton(
            family="parallel_ladder",
            nodes=nodes,
            segments=segments,
            movements=movements,
            entrance_ids=(entrance.id, *exit_ids),
            source={
                "generator": GENERATOR_VERSION,
                "axis_degrees": heading,
                "policy": policy,
                "aisle_count": count,
                "pitch": pitch,
                **({"lane_centers_m": list(lane_centers)} if lane_centers is not None else {}),
                **({"exit_connection_version": ("dedicated-exit-flared-1" if any(s.source.get("generator") == "dedicated-exit-flared-1" for s in segments) else "shared-gate-ray-1" if shared_ids else "dedicated-exit-ray-2"), "connected_exit_ids": list(exit_ids)}
                   if exit_ids else {}),
                **({"connected_shared_gate_ids": list(shared_ids)} if shared_ids else {}),
                **({"terminal_u": u_far} if terminal_u is not None else {}),
                **({"entry_u": u_entry, "entry_station_version": "boundary-inboard-entry-1"}
                   if entry_u is not None else {}),
            },
            site=site,
            strict=False,
        )
    except (ValueError, SkeletonValidationError):
        return None
    parking_len = sum(_seg_len(seg) for seg in skeleton.segments if seg.role == "parking_aisle")
    road_area = sum(float(derive_segment_polygon(seg).area) for seg in skeleton.segments)
    components = {
        "parking_length": parking_len,
        "aisle_count": float(count),
        "road_area": road_area,
        "t_junctions": float(sum(1 for mov in skeleton.movements if mov.movement_kind in {"left", "right"})),
        "dead_end_length": 0.0 if policy == "both_ends" else float(count) * aisle_width,
        "entrance_connected": 1.0,
        "obstacle_clearance": 1.0,
        "unsupported_turns_est": 0.0,
    }
    return skeleton, components


def _available_v_span(
    usable: BaseGeometry,
    frame: tuple[float, float],
    heading: float,
    u: float,
    aisle_width: float,
    pack_v0: float,
    pack_v1: float,
) -> tuple[float, float]:
    _, v_lo, _, v_hi = _local_bounds(usable, frame, heading)
    step = max(aisle_width / 2.0, 1.0)
    usable_vs = []
    v = v_lo
    while v <= v_hi + 1e-6:
        point = _to_world(u, v, frame, heading)
        if usable.buffer(0.05).covers(ShapelyPoint(point)):
            usable_vs.append(v)
        v += step
    if not usable_vs:
        return pack_v0, pack_v1
    lo = min(min(usable_vs), pack_v0) + 0.35
    hi = max(max(usable_vs), pack_v1) - 0.35
    if hi - lo < abs(pack_v1 - pack_v0):
        return pack_v0, pack_v1
    return lo, hi


def _prefilter_score(components: Mapping[str, float]) -> float:
    return (
        0.4 * components.get("parking_length", 0.0)
        + 8.0 * components.get("aisle_count", 0.0)
        - 0.01 * components.get("road_area", 0.0)
        - 0.2 * components.get("dead_end_length", 0.0)
        + 0.5 * components.get("t_junctions", 0.0)
        + 5.0 * components.get("entrance_connected", 0.0)
        - 4.0 * components.get("unsupported_turns_est", 0.0)
    )


def _seg_len(segment) -> float:
    start, end = segment.centerline[0], segment.centerline[-1]
    return math.hypot(end[0] - start[0], end[1] - start[1])


def _to_local(point: tuple[float, float], origin: tuple[float, float], heading_degrees: float) -> tuple[float, float]:
    radians = math.radians(heading_degrees)
    dx, dy = point[0] - origin[0], point[1] - origin[1]
    return (dx * math.cos(radians) + dy * math.sin(radians), -dx * math.sin(radians) + dy * math.cos(radians))


def _local_bounds(geometry: BaseGeometry, origin: tuple[float, float], heading_degrees: float):
    """Project the actual usable geometry, not its world-axis bounding rectangle."""
    radians = math.radians(heading_degrees)
    cosine, sine = math.cos(radians), math.sin(radians)
    x, y = origin
    return affine_transform(
        geometry, [cosine, sine, -sine, cosine, -x * cosine - y * sine, x * sine - y * cosine]
    ).bounds


def _to_world(u: float, v: float, origin: tuple[float, float], heading_degrees: float) -> tuple[float, float]:
    radians = math.radians(heading_degrees)
    return (
        origin[0] + u * math.cos(radians) - v * math.sin(radians),
        origin[1] + u * math.sin(radians) + v * math.cos(radians),
    )


def skeleton_debug_json(candidate: LadderCandidate) -> dict[str, Any]:
    skeleton = candidate.skeleton
    return {
        "version": GENERATOR_VERSION,
        "skeleton_id": skeleton.skeleton_id,
        "family": skeleton.family,
        "road_skeleton_version": ROAD_SKELETON_VERSION,
        "prefilter_score": candidate.prefilter_score,
        "prefilter_components": dict(candidate.prefilter_components),
        "axis_degrees": candidate.axis_degrees,
        "aisle_count": candidate.aisle_count,
        "policy": candidate.policy,
        "nodes": [{"id": n.id, "kind": n.kind, "point": list(n.point)} for n in skeleton.nodes],
        "segments": [
            {
                "id": s.id,
                "role": s.role,
                "width": s.width,
                "centerline": [list(p) for p in s.centerline],
            }
            for s in skeleton.segments
        ],
        "movements": [
            {"id": m.id, "from": m.from_segment_id, "to": m.to_segment_id, "kind": m.movement_kind}
            for m in skeleton.movements
        ],
    }


def skeleton_debug_svg(candidate: LadderCandidate, site: SiteSpec) -> str:
    colors = {"parking_aisle": "#3d7ea6", "cross_aisle": "#c47b2c", "turnaround": "#6b7c3d"}
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-8 -8 140 100">',
        '<g transform="scale(1,-1) translate(0,-85)">',
        f'<polygon fill="#f4f1ea" stroke="#333" points="{" ".join(f"{x},{y}" for x, y in site.boundary)}"/>',
    ]
    for segment in candidate.skeleton.segments:
        poly = derive_segment_polygon(segment)
        if poly.is_empty:
            continue
        fill = colors.get(segment.role, "#888")
        pts = " ".join(f"{x},{y}" for x, y in poly.exterior.coords)
        parts.append(f'<polygon fill="{fill}" fill-opacity="0.45" stroke="{fill}" points="{pts}"/>')
    parts.append("</g></svg>")
    return "\n".join(parts)
