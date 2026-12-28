"""Compose and recheck interior stall journeys from finite road and parking templates."""

from __future__ import annotations

import heapq
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any

from openparkcad.models import LayoutResult, ParkingStall
from openparkcad.parking_motion_adapter import ParkingMotion, check_parking_approach, parking_motion_for_stall
from openparkcad.phase1_support import entry_capable_entrances, exit_capable_entrances
from openparkcad.road_traversal_models import (
    ALGORITHM_VERSION,
    RoadTraversalResult,
    TransitionEvidence,
    StallJourneyEvidence,
    TraversalPolicy,
    TraversalState,
    layout_traversal_identity,
    parse_traversal_policy,
    poses_joinable,
    publication_requires_road_evidence,
    vehicle_support_reason,
    wrap_heading_delta,
)
from openparkcad.road_transitions import (
    aisle_centerline,
    OccupancySet,
    RoadTransition,
    build_occupancy,
    connect_states,
    entrance_inner_pose,
    evaluate_motion,
    make_state,
    sample_aisle_states,
    try_arc_turn,
)
from openparkcad.search_budget import RefinementDeadlineExceeded, check_refinement_deadline
from openparkcad.traffic_graph import build_traffic_graph, validate_traffic_graph
from openparkcad.swept_path import _road_envelope_scope
from openparkcad.vehicle_kinematics import KinematicResult, MotionSegment, VehiclePose, rear_axle_turning_radius, simulate_bicycle_path

_NEIGHBOR_DISTANCE_M = 22.0
_LOCAL_PARKING_DISTANCE_M = 12.0
_MAX_EXPANSIONS = 8000
_RoadRecheck = Callable[[VehiclePose, tuple[MotionSegment, ...]], tuple[KinematicResult, TransitionEvidence]]


@dataclass
class _Graph:
    states: dict[str, TraversalState]
    outgoing: dict[str, list[tuple[str, RoadTransition, float]]]


@dataclass
class _ConnectionMemo:
    # One concrete occupancy only, shared by local and full graph attempts.
    # Never reuse across layout validation or repair invocations.
    occupancy: OccupancySet
    vehicle: Any
    policy: TraversalPolicy
    results: dict[tuple[TraversalState, TraversalState, str | None, bool], Any] = field(default_factory=dict)


@_road_envelope_scope()
def validate_road_traversal(
    layout: LayoutResult,
    *,
    deadline: float | None = None,
    outer_deadline: float | None = None,
    source_layout_id: str | None = None,
    result_layout_id: str | None = None,
) -> dict[str, Any]:
    """Run or skip the interior road check for one concrete layout."""

    policy = parse_traversal_policy(layout.site)
    identity = layout_traversal_identity(layout, policy)
    started = time.perf_counter()
    active_deadline, budget_source, budget = _resolve_deadline(policy, deadline, outer_deadline, started)
    if not policy.requested:
        return RoadTraversalResult(
            algorithm_version=ALGORITHM_VERSION,
            layout_identity=identity,
            policy=policy,
            requested=False,
            executed=False,
            status="not_requested",
            valid=None,
            reason=None,
            stall_coverage=0,
            stall_count=len(layout.stalls),
            time_budget_seconds=budget,
            elapsed_seconds=time.perf_counter() - started,
            budget_source=budget_source,
            source_layout_id=source_layout_id,
            result_layout_id=result_layout_id or _layout_result_id(layout),
        ).to_record()

    support = vehicle_support_reason(layout.site.vehicle)
    if support is not None:
        status = "unsupported"
        return _finished(
            policy,
            identity,
            started,
            budget,
            budget_source,
            status=status,
            valid=None,
            reason=support,
            stall_count=len(layout.stalls),
            journeys=(),
            failures=({"reason": support, "classification": status},),
            source_layout_id=source_layout_id,
            result_layout_id=result_layout_id or _layout_result_id(layout),
        )

    vehicle = layout.site.vehicle
    assert vehicle is not None
    if not layout.stalls or not layout.aisles:
        return _finished(
            policy,
            identity,
            started,
            budget,
            budget_source,
            status="failed",
            valid=False,
            reason="no_layout_to_validate",
            stall_count=len(layout.stalls),
            journeys=(),
            failures=({"reason": "no_layout_to_validate", "classification": "failed"},),
            source_layout_id=source_layout_id,
            result_layout_id=result_layout_id or _layout_result_id(layout),
        )
    occupancy = build_occupancy(layout)
    if _budget_hit(active_deadline):
        return _incomplete(policy, identity, started, budget, budget_source, len(layout.stalls), "time_budget_exhausted", source_layout_id, result_layout_id or _layout_result_id(layout))

    parking_motions = {}
    alternatives = {}
    graph_mode = layout.generation_mode == "road_graph"
    for stall in layout.stalls:
        if _budget_hit(active_deadline):
            return _incomplete(policy, identity, started, budget, budget_source, len(layout.stalls), "time_budget_exhausted", source_layout_id, result_layout_id or _layout_result_id(layout))
        parking_motions[stall.id] = parking_motion_for_stall(
            layout, stall, occupancy, policy, vehicle, **({"alternatives": alternatives} if graph_mode else {})
        )
    local_first = layout.generation_mode == "parallel_ladder" and len(layout.stalls) >= 20
    distances = (_LOCAL_PARKING_DISTANCE_M, _NEIGHBOR_DISTANCE_M) if local_first else (_NEIGHBOR_DISTANCE_M,)
    local_status = None
    connections = _ConnectionMemo(occupancy, vehicle, policy)
    for parking_distance in distances:
        graph = _build_pose_graph(layout, occupancy, policy, vehicle, {} if graph_mode else parking_motions,
                                  active_deadline,
                                  parking_neighbor_distance_m=parking_distance, connection_memo=connections)
        if graph is None:
            return _incomplete(policy, identity, started, budget, budget_source, len(layout.stalls),
                               "time_budget_exhausted", source_layout_id, result_layout_id or _layout_result_id(layout))
        if graph_mode:
            try:
                retried, attempts = _attach_graph_parking(
                    graph, layout, occupancy, policy, parking_motions, alternatives, active_deadline)
            except RefinementDeadlineExceeded:
                return _incomplete(policy, identity, started, budget, budget_source, len(layout.stalls),
                                   "time_budget_exhausted", source_layout_id, result_layout_id or _layout_result_id(layout))
        pose_graph = _pose_graph_reachability(graph)
        journeys, failures, incomplete = _journeys_for_graph(
            layout, occupancy, policy, vehicle, graph, parking_motions, pose_graph, active_deadline
        )
        coverage = sum(1 for item in journeys if item.status == "passed" and item.valid is True)
        if parking_distance == _NEIGHBOR_DISTANCE_M or coverage == len(layout.stalls) or not local_first:
            break
        local_status = "incomplete" if incomplete else "failed"
        if _budget_hit(active_deadline):
            incomplete = True
            break

    elapsed = time.perf_counter() - started
    coverage = sum(1 for item in journeys if item.status == "passed" and item.valid is True)
    if incomplete:
        status = "incomplete"
        valid: bool | None = None
        reason = "time_budget_exhausted"
    elif any(item.status == "unsupported" for item in journeys):
        status = "unsupported"
        valid = None
        reason = next(item.reason for item in journeys if item.status == "unsupported")
    elif coverage == len(layout.stalls):
        status = "passed"
        valid = True
        reason = None
    else:
        status = "failed"
        valid = False
        reason = failures[0]["reason"] if failures else "no_supported_route_found"

    record = RoadTraversalResult(
        algorithm_version=ALGORITHM_VERSION,
        layout_identity=identity,
        policy=policy,
        requested=True,
        executed=True,
        status=status,
        valid=valid,
        reason=reason,
        stall_coverage=coverage,
        stall_count=len(layout.stalls),
        time_budget_seconds=budget,
        elapsed_seconds=elapsed,
        budget_source=budget_source,
        journeys=tuple(journeys),
        failures=tuple(failures),
        source_layout_id=source_layout_id,
        result_layout_id=result_layout_id or _layout_result_id(layout),
    ).to_record()
    record["pose_graph"] = pose_graph
    if graph_mode:
        from openparkcad.maneuver_validation import _centerline_crossing_rule

        record["parking_approaches"] = {
            "centerline_crossing": _centerline_crossing_rule(layout.site),
            "contact_attempts": attempts, "strategy": "reachable_road_states",
            "second_direction_tried": sorted(retried),
            "second_direction_passed": sorted(j.stall_id for j in journeys if j.valid and j.stall_id in retried),
        }
    if local_first:
        record["connection_search"] = {
            "version": "local_parking_edges_with_full_fallback-1",
            "local_distance_m": _LOCAL_PARKING_DISTANCE_M,
            "full_distance_m": _NEIGHBOR_DISTANCE_M,
            "used": "local_verified" if parking_distance == _LOCAL_PARKING_DISTANCE_M and status == "passed"
            else "full_fallback" if parking_distance == _NEIGHBOR_DISTANCE_M else "local_incomplete",
            "local_attempt_status": local_status,
        }
    return record


def _journeys_for_graph(
    layout: LayoutResult,
    occupancy: OccupancySet,
    policy: TraversalPolicy,
    vehicle,
    graph: _Graph,
    parking_motions: dict[str, ParkingMotion],
    pose_graph: dict[str, Any],
    deadline: float | None,
) -> tuple[list[StallJourneyEvidence], list[dict[str, Any]], bool]:
    journeys: list[StallJourneyEvidence] = []
    failures: list[dict[str, Any]] = []
    incomplete = False
    road_recheck = _road_rechecker(vehicle, occupancy, policy)
    # The static connectivity graph belongs to this exact occupancy; it
    # is identical for every journey in this round.
    traffic = validate_traffic_graph(build_traffic_graph(layout), layout)
    blocked = set(traffic.get("unreachable_stalls") or ()) | set(traffic.get("stalls_without_exit_path") or ())
    for stall in layout.stalls:
        if _budget_hit(deadline):
            incomplete = True
            journeys.append(
                StallJourneyEvidence(
                    stall_id=stall.id, status="incomplete", valid=None, reason="time_budget_exhausted",
                    entrance_id=None, exit_id=None, inbound_transition_ids=(),
                    parking_family=parking_motions[stall.id].family, outbound_transition_ids=(),
                    continuity_valid=None, reverse_distance=0.0, path_length=0.0, parked_pose=None,
                )
            )
            continue
        journey = _journey_for_stall(
            layout, stall, occupancy, policy, vehicle, graph, parking_motions[stall.id], deadline,
            road_recheck, pose_graph["entry_to_exit_reachable"],
            stall.id in pose_graph["stall_ids_with_both_road_legs"],
            stall.id not in blocked,
        )
        journeys.append(journey)
        if journey.status == "incomplete":
            incomplete = True
        elif journey.valid is not True:
            failures.append({"stall_id": stall.id, "status": journey.status,
                             "reason": journey.reason, "collision_object": journey.collision_object})
    return journeys, failures, incomplete


def apply_road_traversal(
    layout: LayoutResult,
    *,
    deadline: float | None = None,
    outer_deadline: float | None = None,
    source_layout_id: str | None = None,
    result_layout_id: str | None = None,
) -> LayoutResult:
    record = validate_road_traversal(
        layout,
        deadline=deadline,
        outer_deadline=outer_deadline,
        source_layout_id=source_layout_id,
        result_layout_id=result_layout_id,
    )
    return replace(layout, road_traversal_validation=record)


def road_traversal_satisfied(layout: LayoutResult) -> bool:
    return road_traversal_publication_error(layout) is None


def journey_trajectories(layout: LayoutResult) -> list[tuple[str, list[tuple[float, float]]]]:
    record = layout.road_traversal_validation if isinstance(layout.road_traversal_validation, dict) else {}
    journeys = record.get("journeys") if isinstance(record.get("journeys"), list) else []
    traces: list[tuple[str, list[tuple[float, float]]]] = []
    for journey in journeys:
        if not isinstance(journey, dict):
            continue
        details = journey.get("details") if isinstance(journey.get("details"), dict) else {}
        raw = details.get("trajectory") if isinstance(details.get("trajectory"), list) else []
        points = [
            (float(item["x"]), float(item["y"]))
            for item in raw
            if isinstance(item, dict) and "x" in item and "y" in item
        ]
        if points:
            traces.append((str(journey.get("stall_id") or "journey"), points))
    return traces


def road_traversal_publication_error(layout: LayoutResult) -> str | None:
    site = getattr(layout, "site", None)
    if site is None:
        return None
    graph_mode = getattr(layout, "generation_mode", None) == "road_graph"
    if not graph_mode and not publication_requires_road_evidence(site):
        return None
    record = getattr(layout, "road_traversal_validation", None)
    record = record if isinstance(record, dict) else None
    if not record:
        return "requested road_traversal evidence is missing"
    if record.get("layout_identity") != layout_traversal_identity(layout, parse_traversal_policy(site)):
        return "road_traversal evidence does not match layout identity"
    if record.get("status") == "passed" and record.get("valid") is True:
        if record.get("requested") is not True:
            return "road traversal evidence does not confirm the requested check"
        if record.get("executed") is not True:
            return "road traversal evidence does not confirm an executed check"
        if graph_mode:
            from openparkcad.planning.graph.compile import publication_error

            return publication_error(layout, record)
        return None
    status = record.get("status") or "missing"
    reason = record.get("reason")
    detail = f" ({reason})" if reason else ""
    return f"road traversal {status}{detail}"


def _build_pose_graph(
    layout: LayoutResult,
    occupancy: OccupancySet,
    policy: TraversalPolicy,
    vehicle,
    parking_motions: dict[str, ParkingMotion],
    deadline: float | None,
    *,
    parking_neighbor_distance_m: float = _NEIGHBOR_DISTANCE_M,
    connection_memo: _ConnectionMemo | None = None,
) -> _Graph | None:
    if connection_memo is None:
        connection_memo = _ConnectionMemo(occupancy, vehicle, policy)
    try_connection = partial(_try_add_connection, memo=connection_memo)
    states: dict[str, TraversalState] = {}
    outgoing: dict[str, list[tuple[str, RoadTransition, float]]] = {}

    def add_state(state: TraversalState) -> TraversalState:
        states[state.state_id] = state
        outgoing.setdefault(state.state_id, [])
        return state

    graph_mode = layout.generation_mode == "road_graph"
    # Gate and parking transitions may reach a directly adjoining road
    # (a turn into a junction), never an unrelated nearby street.
    approaches = {a.id: {a.id, *a.connected_aisle_ids} for a in layout.aisles}
    gate_access = {a.connected_to_entrance_id: approaches[a.id] for a in layout.aisles
                   if a.connected_to_entrance_id}
    for entrance in entry_capable_entrances(layout.site):
        if graph_mode and (entrance.id not in gate_access or entrance.mode == "exit_only"
                           or "enter" not in entrance.allowed_movements):
            continue
        pose, reason = entrance_inner_pose(entrance, vehicle, occupancy, for_exit=False)
        if pose is None:
            continue
        add_state(make_state("entrance_inner", pose, entrance_id=entrance.id))
    for entrance in exit_capable_entrances(layout.site):
        if graph_mode and (entrance.id not in gate_access or entrance.mode == "entry_only"
                           or "exit" not in entrance.allowed_movements):
            continue
        pose, reason = entrance_inner_pose(entrance, vehicle, occupancy, for_exit=True)
        if pose is None:
            continue
        add_state(make_state("exit_inner", pose, entrance_id=entrance.id))

    aisle_states: dict[str, list[TraversalState]] = {}
    centerlines = {aisle.id: aisle_centerline(aisle) for aisle in layout.aisles}
    radius = rear_axle_turning_radius(vehicle).rear_axle_radius
    road_allowed = occupancy.road_allowed()
    road_obstacles = occupancy.motion_obstacles(None)
    for aisle in layout.aisles:
        if _budget_hit(deadline):
            return None
        sampled = sample_aisle_states(aisle, vehicle)
        line = centerlines[aisle.id]
        if radius is not None and line is not None:
            # A uniform station grid can miss the short straight between two
            # nearby turns. Include exact minimum-radius tangent stations.
            for other in layout.aisles:
                other_line = centerlines[other.id]
                delta = abs(wrap_heading_delta(other.angle_degrees - aisle.angle_degrees))
                if other_line is None or abs(delta - 90.0) > 1e-6:
                    continue
                junction = line.intersection(other_line)
                if junction.geom_type != "Point":
                    continue
                station = line.project(junction)
                for distance in (station - radius, station + radius):
                    if not 0.0 <= distance <= line.length:
                        continue
                    point = line.interpolate(distance)
                    headings = [aisle.angle_degrees]
                    if aisle.directionality != "one_way":
                        headings.append(aisle.angle_degrees + 180.0)
                    for heading in headings:
                        sampled.append(make_state("road", VehiclePose(point.x, point.y, heading), aisle_id=aisle.id))
        sampled = [
            add_state(item) for item in {item.state_id: item for item in sampled}.values()
            if evaluate_motion(
                vehicle, item.pose, (), allowed=road_allowed, obstacles=road_obstacles,
                policy=policy, family="road_station",
            ).valid
        ]
        aisle_states[aisle.id] = sampled

    parking_nodes: dict[str, ParkingMotion] = {}
    for motion in parking_motions.values():
        if not motion.valid or motion.start_state is None or motion.exit_state is None or motion.parked_state is None:
            continue
        add_state(motion.start_state)
        add_state(motion.parked_state)
        add_state(motion.exit_state)
        parking_nodes[motion.stall_id] = motion
        inbound = _parking_transition(motion, inbound=True)
        outbound = _parking_transition(motion, inbound=False)
        _add_edge(outgoing, inbound, inbound.to_state.state_id, _path_cost(inbound.segments))
        _add_edge(outgoing, outbound, outbound.to_state.state_id, _path_cost(outbound.segments))

    if _budget_hit(deadline):
        return None

    state_list = list(states.values())
    for aisle_id, sampled in aisle_states.items():
        by_heading: dict[int, list[TraversalState]] = {}
        for item in sampled:
            key = int(round(item.pose.heading_degrees / 5.0) * 5)
            by_heading.setdefault(key, []).append(item)
        for group in by_heading.values():
            if graph_mode:
                angle = math.radians(group[0].pose.heading_degrees)
                ux, uy = math.cos(angle), math.sin(angle)
                ordered = sorted(group, key=lambda item: (item.pose.x * ux + item.pose.y * uy, item.state_id))
            else:
                ordered = sorted(group, key=lambda item: (item.pose.x, item.pose.y, item.state_id))
            for left, right in zip(ordered, ordered[1:]):
                if _budget_hit(deadline):
                    return None
                try_connection(vehicle, left, right, occupancy, policy, outgoing, family_hint="straight_forward")
                try_connection(vehicle, right, left, occupancy, policy, outgoing, family_hint="straight_forward")

    aisles_by_id = {aisle.id: aisle for aisle in layout.aisles}
    for aisle in layout.aisles:
        related_ids = set(aisle.connected_aisle_ids)
        if aisle.parent_aisle_id:
            related_ids.add(aisle.parent_aisle_id)
        for other_id in sorted(related_ids) if graph_mode else related_ids:
            if other_id not in aisles_by_id:
                continue
            for start in aisle_states.get(aisle.id, []):
                for end in aisle_states.get(other_id, []):
                    if math.hypot(start.pose.x - end.pose.x, start.pose.y - end.pose.y) > _NEIGHBOR_DISTANCE_M:
                        continue
                    if _budget_hit(deadline):
                        return None
                    family = _junction_family(aisle.role, aisles_by_id[other_id].role, start.pose, end.pose)
                    try_connection(
                        vehicle, start, end, occupancy, policy, outgoing, family_hint=family,
                        tangent_only=layout.generation_mode in {"parallel_ladder", "road_graph"},
                    )

    for state in list(states.values()):
        if state.kind != "entrance_inner":
            continue
        for candidate in state_list:
            if candidate.kind not in {"road", "parking_start"}:
                continue
            if graph_mode and candidate.aisle_id not in gate_access[state.entrance_id]:
                continue
            if math.hypot(state.pose.x - candidate.pose.x, state.pose.y - candidate.pose.y) > 20.0:
                continue
            if _budget_hit(deadline):
                return None
            try_connection(
                vehicle, state, candidate, occupancy, policy, outgoing, family_hint="entrance_throat_to_main"
            )
    for state in list(states.values()):
        if state.kind != "exit_inner":
            continue
        for candidate in state_list:
            if candidate.kind not in {"road", "parking_exit"}:
                continue
            if graph_mode and candidate.aisle_id not in gate_access[state.entrance_id]:
                continue
            if math.hypot(state.pose.x - candidate.pose.x, state.pose.y - candidate.pose.y) > 20.0:
                continue
            if _budget_hit(deadline):
                return None
            try_connection(
                vehicle, candidate, state, occupancy, policy, outgoing, family_hint="main_to_exit_throat"
            )

    for motion in parking_nodes.values():
        assert motion.start_state is not None and motion.exit_state is not None
        for candidate in state_list:
            if _budget_hit(deadline):
                return None
            if candidate.kind != "road":
                continue
            if graph_mode and candidate.aisle_id not in approaches.get(motion.start_state.aisle_id, ()):
                continue
            if motion.start_state.aisle_id and candidate.aisle_id not in {motion.start_state.aisle_id, None}:
                if math.hypot(candidate.pose.x - motion.start_state.pose.x, candidate.pose.y - motion.start_state.pose.y) > parking_neighbor_distance_m:
                    continue
            if math.hypot(candidate.pose.x - motion.start_state.pose.x, candidate.pose.y - motion.start_state.pose.y) <= parking_neighbor_distance_m:
                try_connection(vehicle, candidate, motion.start_state, occupancy, policy, outgoing)
            if math.hypot(candidate.pose.x - motion.exit_state.pose.x, candidate.pose.y - motion.exit_state.pose.y) <= parking_neighbor_distance_m:
                try_connection(vehicle, motion.exit_state, candidate, occupancy, policy, outgoing)

    return _Graph(states=states, outgoing=outgoing)


def _try_add_connection(
    vehicle,
    start: TraversalState,
    end: TraversalState,
    occupancy: OccupancySet,
    policy: TraversalPolicy,
    outgoing: dict[str, list[tuple[str, RoadTransition, float]]],
    family_hint: str | None = None,
    tangent_only: bool = False,
    *,
    memo: _ConnectionMemo | None = None,
) -> None:
    if start.state_id == end.state_id:
        return
    cache = (memo.results if memo is not None and memo.occupancy is occupancy
             and memo.vehicle == vehicle and memo.policy == policy else None)
    key = (start, end, family_hint, tangent_only)
    if cache is not None and key in cache:
        found = cache[key]
    else:
        if tangent_only and abs(abs(wrap_heading_delta(end.pose.heading_degrees - start.pose.heading_degrees)) - 90.0) < 1e-6:
            # Ladder road turns have exact tangent stations. Long approach/departure
            # variants duplicate the adjacent straight graph edges at quadratic cost.
            found = try_arc_turn(vehicle, start, end, occupancy=occupancy, policy=policy, family=family_hint or "exit_turn")
        else:
            found = connect_states(vehicle, start, end, occupancy=occupancy, policy=policy, family_hint=family_hint)
        if cache is not None:
            cache[key] = found
    if found is None:
        return
    transition, evidence = found
    if not evidence.valid:
        return
    _add_edge(outgoing, transition, end.state_id, _path_cost(transition.segments))


def _add_edge(
    outgoing: dict[str, list[tuple[str, RoadTransition, float]]],
    transition: RoadTransition,
    to_id: str,
    cost: float,
) -> None:
    outgoing.setdefault(transition.from_state.state_id, []).append((to_id, transition, cost))


def _journey_for_stall(
    layout: LayoutResult,
    stall: ParkingStall,
    occupancy: OccupancySet,
    policy: TraversalPolicy,
    vehicle,
    graph: _Graph,
    parking: ParkingMotion,
    deadline: float | None,
    road_recheck: _RoadRecheck | None = None,
    entry_to_exit_reachable: bool = True,
    stall_road_legs_reachable: bool = True,
    traffic_allows: bool = True,
) -> StallJourneyEvidence:
    if parking.details.get("unsupported"):
        return StallJourneyEvidence(
            stall_id=stall.id,
            status="unsupported",
            valid=None,
            reason=parking.reason,
            entrance_id=None,
            exit_id=None,
            inbound_transition_ids=(),
            parking_family=parking.family,
            outbound_transition_ids=(),
            continuity_valid=None,
            reverse_distance=0.0,
            path_length=0.0,
            parked_pose=None,
        )
    if not parking.valid or parking.start_state is None or parking.exit_state is None:
        return StallJourneyEvidence(
            stall_id=stall.id,
            status="failed",
            valid=False,
            reason=parking.reason or "no_supported_route_found",
            entrance_id=None,
            exit_id=None,
            inbound_transition_ids=(),
            parking_family=parking.family,
            outbound_transition_ids=(),
            continuity_valid=False,
            reverse_distance=0.0,
            path_length=0.0,
            parked_pose=None,
            collision_object=parking.details.get("collision_object") if isinstance(parking.details.get("collision_object"), str) else None,
        )

    if not traffic_allows:
        return StallJourneyEvidence(
            stall_id=stall.id,
            status="failed",
            valid=False,
            reason="no_supported_route_found",
            entrance_id=None,
            exit_id=None,
            inbound_transition_ids=(),
            parking_family=parking.family,
            outbound_transition_ids=(),
            continuity_valid=False,
            reverse_distance=0.0,
            path_length=0.0,
            parked_pose=None,
            details={"prefilter": "traffic_graph_unreachable"},
        )

    if not entry_to_exit_reachable:
        return StallJourneyEvidence(
            stall_id=stall.id,
            status="failed",
            valid=False,
            reason="no_supported_route_found",
            entrance_id=None,
            exit_id=None,
            inbound_transition_ids=(),
            parking_family=parking.family,
            outbound_transition_ids=(),
            continuity_valid=False,
            reverse_distance=parking.reverse_distance,
            path_length=0.0,
            parked_pose=parking.parked_state.pose if parking.parked_state else None,
            details={"prefilter": "pose_graph_exit_unreachable"},
        )

    if not stall_road_legs_reachable:
        return StallJourneyEvidence(
            stall_id=stall.id,
            status="failed",
            valid=False,
            reason="no_supported_route_found",
            entrance_id=None,
            exit_id=None,
            inbound_transition_ids=(),
            parking_family=parking.family,
            outbound_transition_ids=(),
            continuity_valid=False,
            reverse_distance=parking.reverse_distance,
            path_length=0.0,
            parked_pose=parking.parked_state.pose if parking.parked_state else None,
            details={"prefilter": "pose_graph_stall_road_leg_unreachable"},
        )

    starts = [state for state in graph.states.values() if state.kind == "entrance_inner"]
    exits = [state for state in graph.states.values() if state.kind == "exit_inner"]
    inbound = _shortest_path(graph, [item.state_id for item in starts], parking.start_state.state_id, deadline)
    if inbound is None:
        status = "incomplete" if _budget_hit(deadline) else "failed"
        return StallJourneyEvidence(
            stall_id=stall.id,
            status=status,
            valid=None if status == "incomplete" else False,
            reason="time_budget_exhausted" if status == "incomplete" else "no_supported_route_found",
            entrance_id=None,
            exit_id=None,
            inbound_transition_ids=(),
            parking_family=parking.family,
            outbound_transition_ids=(),
            continuity_valid=False,
            reverse_distance=parking.reverse_distance,
            path_length=0.0,
            parked_pose=parking.parked_state.pose if parking.parked_state else None,
            details={"phase": "inbound"},
        )
    outbound = _shortest_path(graph, [parking.exit_state.state_id], {item.state_id for item in exits}, deadline)
    if outbound is None:
        status = "incomplete" if _budget_hit(deadline) else "failed"
        return StallJourneyEvidence(
            stall_id=stall.id,
            status=status,
            valid=None if status == "incomplete" else False,
            reason="time_budget_exhausted" if status == "incomplete" else "no_supported_route_found",
            entrance_id=inbound[0].from_state.entrance_id if inbound else None,
            exit_id=None,
            inbound_transition_ids=tuple(item.transition_id for item in inbound),
            parking_family=parking.family,
            outbound_transition_ids=(),
            continuity_valid=False,
            reverse_distance=parking.reverse_distance,
            path_length=_path_cost([segment for item in inbound for segment in item.segments]),
            parked_pose=parking.parked_state.pose if parking.parked_state else None,
            details={"phase": "outbound"},
        )

    recheck = _recheck_journey(vehicle, occupancy, policy, stall, inbound, parking, outbound, road_recheck)
    entrance_id = next((item.from_state.entrance_id for item in inbound if item.from_state.entrance_id), None)
    exit_id = next((item.to_state.entrance_id for item in reversed(outbound) if item.to_state.entrance_id), None)
    path_length = _path_cost(
        [segment for item in inbound for segment in item.segments]
        + list(parking.inbound_segments)
        + list(parking.outbound_segments)
        + [segment for item in outbound for segment in item.segments]
    )
    if recheck["valid"] is True:
        if layout.generation_mode == "road_graph":
            recheck["parking_approach"] = parking.details.get("template_variant")
        return StallJourneyEvidence(
            stall_id=stall.id,
            status="passed",
            valid=True,
            reason=None,
            entrance_id=entrance_id,
            exit_id=exit_id,
            inbound_transition_ids=tuple(item.transition_id for item in inbound),
            parking_family=parking.family,
            outbound_transition_ids=tuple(item.transition_id for item in outbound),
            continuity_valid=True,
            reverse_distance=parking.reverse_distance,
            path_length=path_length,
            parked_pose=parking.parked_state.pose if parking.parked_state else None,
            details=recheck,
        )
    return StallJourneyEvidence(
        stall_id=stall.id,
        status="failed",
        valid=False,
        reason=recheck.get("reason") or "journey_recheck_failed",
        entrance_id=entrance_id,
        exit_id=exit_id,
        inbound_transition_ids=tuple(item.transition_id for item in inbound),
        parking_family=parking.family,
        outbound_transition_ids=tuple(item.transition_id for item in outbound),
        continuity_valid=False,
        reverse_distance=parking.reverse_distance,
        path_length=path_length,
        parked_pose=parking.parked_state.pose if parking.parked_state else None,
        collision_object=recheck.get("collision_object"),
        details=recheck,
    )


def _attach_graph_parking(graph, layout, occupancy, policy, motions, alternatives, deadline):
    from openparkcad.planning.graph.access import AccessIndex

    reached, can_exit = _reachable_road_states(graph)
    access = AccessIndex(layout, graph.states, reached, can_exit, occupancy, policy,
                         _NEIGHBOR_DISTANCE_M, deadline)
    retried = set()
    for stall in layout.stalls:
        check_refinement_deadline(deadline)
        motion = motions[stall.id]
        if not motion.valid:
            continue
        pair = access.pair(motion)
        if not all(pair) and stall.id in alternatives:
            retried.add(stall.id)
            # Never combine the inlet of one direction with the outlet of
            # the other. An alternate must pass the occupied maneuvers too.
            other = check_parking_approach(layout, stall, occupancy, policy,
                                           layout.site.vehicle, alternatives[stall.id])
            if other.valid:
                other_pair = access.pair(other)
                if all(other_pair):
                    motion = motions[stall.id] = other
                    pair = other_pair
        for state in (motion.start_state, motion.parked_state, motion.exit_state):
            graph.states[state.state_id] = state
            graph.outgoing.setdefault(state.state_id, [])
        for edge in (*pair, _parking_transition(motion, inbound=True), _parking_transition(motion, inbound=False)):
            if edge is not None:
                _add_edge(graph.outgoing, edge, edge.to_state.state_id, _path_cost(edge.segments))
    return retried, access.attempts


def _reachable_road_states(graph: _Graph) -> tuple[set[str], set[str]]:
    entries = sorted(state.state_id for state in graph.states.values() if state.kind == "entrance_inner")
    exits = {state.state_id for state in graph.states.values() if state.kind == "exit_inner"}
    reached = set(entries)
    pending = list(entries)
    incoming: dict[str, list[str]] = {}
    for source, edges in graph.outgoing.items():
        for to_id, transition, _cost in edges:
            if _road_route_edge_allowed(transition):
                incoming.setdefault(to_id, []).append(source)
    while pending:
        current = pending.pop()
        for to_id, transition, _cost in graph.outgoing.get(current, []):
            if not _road_route_edge_allowed(transition):
                continue
            if to_id not in reached:
                reached.add(to_id)
                pending.append(to_id)
    reaches_exit = set(exits)
    pending = list(exits)
    while pending:
        current = pending.pop()
        for source in incoming.get(current, []):
            if source not in reaches_exit:
                reaches_exit.add(source)
                pending.append(source)
    return reached, reaches_exit


def _pose_graph_reachability(graph: _Graph) -> dict[str, Any]:
    """Summarize directed, supported reachability without accepting any journey.

    Road legs cannot pass through any stall's parking motion. A complete
    journey requires the same stall's parking start to be entry-reachable and
    its parking exit to be exit-reachable. This remains a necessary condition.
    """
    entries = {state.state_id for state in graph.states.values() if state.kind == "entrance_inner"}
    exits = {state.state_id for state in graph.states.values() if state.kind == "exit_inner"}
    reached, reaches_exit = _reachable_road_states(graph)
    starts = {state.stall_id for state in graph.states.values()
              if state.kind == "parking_start" and state.state_id in reached}
    finishes = {state.stall_id for state in graph.states.values()
                if state.kind == "parking_exit" and state.state_id in reaches_exit}
    both = (starts & finishes) - {None}
    return {
        "scope": "sampled_directed_vehicle_pose_graph",
        "state_count": len(graph.states),
        "transition_count": sum(map(len, graph.outgoing.values())),
        "entrance_state_count": len(entries),
        "exit_state_count": len(exits),
        "entry_reachable_state_count": len(reached),
        "entry_reachable_parking_start_count": len(starts - {None}),
        "entry_reachable_parking_start_ids": sorted(starts - {None}),
        "exit_reachable_parking_exit_count": len(finishes - {None}),
        "exit_reachable_parking_exit_ids": sorted(finishes - {None}),
        "stall_count_with_both_road_legs": len(both),
        "stall_ids_with_both_road_legs": sorted(both),
        "entry_reachable_exit_count": len(reached & exits),
        "entry_to_exit_reachable": bool(both),
    }


def _road_route_edge_allowed(transition: RoadTransition) -> bool:
    # Parking is checked exactly once for the target stall between the road
    # legs. A road route through a different (occupied) stall is not usable.
    if transition.road_relation in {"parking_inbound", "parking_outbound"}:
        return False
    if transition.segments and any(segment.distance < -1e-9 for segment in transition.segments):
        return transition.from_state.occupancy_region == "parking"
    return True


def _shortest_path(
    graph: _Graph,
    starts: list[str] | set[str],
    goals: str | set[str],
    deadline: float | None,
) -> list[RoadTransition] | None:
    goal_ids = {goals} if isinstance(goals, str) else set(goals)
    start_ids = [item for item in starts if item in graph.states]
    if not start_ids or not goal_ids.intersection(graph.states):
        return None
    heap: list[tuple[float, int, str]] = []
    counter = 0
    best: dict[str, tuple[float, str | None, RoadTransition | None]] = {}
    for start in sorted(start_ids):
        heapq.heappush(heap, (0.0, counter, start))
        best[start] = (0.0, None, None)
        counter += 1
    expansions = 0
    while heap:
        if _budget_hit(deadline) or expansions >= _MAX_EXPANSIONS:
            return None
        cost, _, current = heapq.heappop(heap)
        if best[current][0] < cost:
            continue
        if current in goal_ids:
            return _reconstruct(best, current)
        expansions += 1
        edges = sorted(graph.outgoing.get(current, []), key=lambda item: (item[2], item[0], item[1].transition_id))
        for to_id, transition, edge_cost in edges:
            if not _road_route_edge_allowed(transition):
                continue
            new_cost = cost + edge_cost
            previous = best.get(to_id)
            if previous is None or new_cost + 1e-12 < previous[0]:
                best[to_id] = (new_cost, current, transition)
                counter += 1
                heapq.heappush(heap, (new_cost, counter, to_id))
    return None


def _reconstruct(best: dict[str, tuple[float, str | None, RoadTransition | None]], goal: str) -> list[RoadTransition]:
    path: list[RoadTransition] = []
    current = goal
    seen: set[str] = set()
    while current not in seen:
        seen.add(current)
        _cost, previous, transition = best[current]
        if transition is None or previous is None:
            break
        path.append(transition)
        current = previous
    path.reverse()
    return path


def _road_rechecker(vehicle, occupancy: OccupancySet, policy: TraversalPolicy) -> _RoadRecheck:
    """Reuse exact road checks only within one fixed-layout validation invocation.

    No graph transition ID or rounded pose participates in the key. The closure
    binds the vehicle, policy and fixed road occupancy; parking never uses it.
    Continuity and trajectory assembly remain per journey, including cache hits.
    """
    allowed = occupancy.road_allowed()
    obstacles = occupancy.motion_obstacles(None)
    checks: dict[tuple[VehiclePose, tuple[MotionSegment, ...]], tuple[KinematicResult, TransitionEvidence]] = {}

    def recheck(start: VehiclePose, segments: tuple[MotionSegment, ...]):
        key = (start, segments)
        if key not in checks:
            checks[key] = _recheck_piece(vehicle, policy, start, segments, allowed, obstacles, "road")
        return checks[key]

    return recheck


def _recheck_piece(vehicle, policy, start, segments, allowed, obstacles, region):
    kinematics = simulate_bicycle_path(
        vehicle, start, list(segments), sample_step=policy.sample_step_m,
        max_heading_step_degrees=policy.max_heading_step_degrees,
    )
    evidence = evaluate_motion(
        vehicle, start, segments, allowed=allowed, obstacles=obstacles,
        policy=policy, family=f"recheck_{region}",
    )
    return kinematics, evidence


def _recheck_journey(
    vehicle,
    occupancy: OccupancySet,
    policy: TraversalPolicy,
    stall: ParkingStall,
    inbound: list[RoadTransition],
    parking: ParkingMotion,
    outbound: list[RoadTransition],
    road_recheck: _RoadRecheck | None = None,
) -> dict[str, Any]:
    pieces: list[tuple[VehiclePose, tuple[MotionSegment, ...], str]] = []
    for item in inbound:
        pieces.append((item.from_state.pose, item.segments, "road"))
    assert parking.start_state is not None and parking.parked_state is not None and parking.exit_state is not None
    pieces.append((parking.start_state.pose, parking.inbound_segments, "parking"))
    pieces.append((parking.parked_state.pose, parking.outbound_segments, "parking"))
    for item in outbound:
        pieces.append((item.from_state.pose, item.segments, "road"))

    cursor: VehiclePose | None = None
    total_reverse = 0.0
    trajectory: list[dict[str, float]] = []
    for start, segments, region in pieces:
        if cursor is not None and not poses_joinable_relaxed(cursor, start, policy):
            return {"valid": False, "reason": "journey_pose_discontinuity", "break_pose": {"x": start.x, "y": start.y}}
        if region == "road" and road_recheck is not None:
            kinematics, evidence = road_recheck(start, segments)
        else:
            allowed = (
                occupancy.parking_allowed(stall.id, stall.served_by_aisle_id, margin=max(vehicle.swept_path_margin, 0.3))
                if region == "parking" else occupancy.road_allowed()
            )
            kinematics, evidence = _recheck_piece(
                vehicle, policy, start, segments, allowed,
                occupancy.motion_obstacles(stall.id if region == "parking" else None), region,
            )
        if not evidence.valid:
            return {
                "valid": False,
                "reason": evidence.reason or "journey_recheck_failed",
                "collision_object": evidence.collision_object,
                "region": region,
            }
        for pose in kinematics.poses:
            trajectory.append({"x": pose.x, "y": pose.y, "heading_degrees": pose.heading_degrees, "region": region})
        total_reverse += sum(abs(segment.distance) for segment in segments if segment.distance < 0.0)
        cursor = evidence.to_pose
    parked = simulate_bicycle_path(
        vehicle,
        parking.start_state.pose,
        list(parking.inbound_segments),
        sample_step=policy.sample_step_m,
        max_heading_step_degrees=policy.max_heading_step_degrees,
    )
    if not parked.valid or parked.final_pose is None:
        return {"valid": False, "reason": parked.reason or "parked_pose_recheck_failed"}
    if parking.parked_state and not poses_joinable_relaxed(parked.final_pose, parking.parked_state.pose, policy):
        return {"valid": False, "reason": "parked_pose_mismatch"}
    return {
        "valid": True,
        "reason": None,
        "rechecked": True,
        "reverse_distance": total_reverse,
        "trajectory": trajectory,
        "aisle_ids": sorted({item.from_state.aisle_id for item in inbound + outbound if item.from_state.aisle_id}),
    }


def poses_joinable_relaxed(left: VehiclePose, right: VehiclePose, policy: TraversalPolicy) -> bool:
    return poses_joinable(
        left,
        right,
        position_tolerance_m=policy.position_tolerance_m,
        heading_tolerance_degrees=policy.heading_tolerance_degrees,
    )


def _parking_transition(motion: ParkingMotion, *, inbound: bool) -> RoadTransition:
    assert motion.start_state is not None and motion.parked_state is not None and motion.exit_state is not None
    if inbound:
        return RoadTransition(
            transition_id=f"parking-in:{motion.stall_id}",
            family=f"parking_{motion.family}",
            from_state=motion.start_state,
            to_state=motion.parked_state,
            segments=motion.inbound_segments,
            road_relation="parking_inbound",
        )
    return RoadTransition(
        transition_id=f"parking-out:{motion.stall_id}",
        family=f"parking_exit_{motion.family}",
        from_state=motion.parked_state,
        to_state=motion.exit_state,
        segments=motion.outbound_segments,
        road_relation="parking_outbound",
    )


def _junction_family(from_role: str, to_role: str, start: VehiclePose, end: VehiclePose) -> str:
    delta = abs(wrap_heading_delta(end.heading_degrees - start.heading_degrees))
    if {from_role, to_role} & {"turnaround"} and delta > 120:
        return "turnaround_u_turn"
    if {from_role, to_role} & {"connector"}:
        return "u_connector"
    if {from_role, to_role} & {"jog"}:
        return "dogleg_single_jog"
    if {from_role, to_role} & {"exit"}:
        return "exit_turn"
    if {from_role, to_role} & {"branch"}:
        cross = wrap_heading_delta(end.heading_degrees - start.heading_degrees)
        return "main_branch_left_turn" if cross > 0 else "main_branch_right_turn"
    if abs(delta - 90.0) <= 20.0:
        return "main_branch_left_turn" if wrap_heading_delta(end.heading_degrees - start.heading_degrees) > 0 else "main_branch_right_turn"
    return "dogleg_single_jog"


def _path_cost(segments) -> float:
    return float(sum(abs(segment.distance) for segment in segments))


def _resolve_deadline(
    policy: TraversalPolicy,
    deadline: float | None,
    outer_deadline: float | None,
    started: float,
) -> tuple[float | None, str, float]:
    candidates: list[tuple[float, str]] = []
    if policy.requested:
        candidates.append((started + policy.time_budget_seconds, "constraints.road_traversal.time_budget_seconds"))
    if deadline is not None:
        candidates.append((deadline, "caller_deadline"))
    if outer_deadline is not None:
        candidates.append((outer_deadline, "outer_search_budget"))
    if not candidates:
        return None, policy.budget_source, policy.time_budget_seconds
    chosen_deadline, source = min(candidates, key=lambda item: item[0])
    budget = (policy.time_budget_seconds if source == "constraints.road_traversal.time_budget_seconds"
              else max(chosen_deadline - started, 0.0))
    return chosen_deadline, source, budget


def _budget_hit(deadline: float | None) -> bool:
    return deadline is not None and time.perf_counter() >= deadline


def _layout_result_id(layout: LayoutResult) -> str:
    aisle_ids = ",".join(aisle.id for aisle in layout.aisles)
    stall_ids = ",".join(stall.id for stall in layout.stalls)
    return f"{layout.generation_mode}:{aisle_ids}:{stall_ids}"


def _finished(
    policy: TraversalPolicy,
    identity: str,
    started: float,
    budget: float,
    budget_source: str,
    *,
    status: str,
    valid: bool | None,
    reason: str | None,
    stall_count: int,
    journeys: tuple[StallJourneyEvidence, ...],
    failures: tuple[dict[str, Any], ...],
    source_layout_id: str | None,
    result_layout_id: str | None,
) -> dict[str, Any]:
    return RoadTraversalResult(
        algorithm_version=ALGORITHM_VERSION,
        layout_identity=identity,
        policy=policy,
        requested=True,
        executed=True,
        status=status,
        valid=valid,
        reason=reason,
        stall_coverage=sum(1 for item in journeys if item.valid is True),
        stall_count=stall_count,
        time_budget_seconds=budget,
        elapsed_seconds=time.perf_counter() - started,
        budget_source=budget_source,
        journeys=journeys,
        failures=failures,
        source_layout_id=source_layout_id,
        result_layout_id=result_layout_id,
    ).to_record()


def _incomplete(
    policy: TraversalPolicy,
    identity: str,
    started: float,
    budget: float,
    budget_source: str,
    stall_count: int,
    reason: str,
    source_layout_id: str | None,
    result_layout_id: str | None,
) -> dict[str, Any]:
    return _finished(
        policy,
        identity,
        started,
        budget,
        budget_source,
        status="incomplete",
        valid=None,
        reason=reason,
        stall_count=stall_count,
        journeys=(),
        failures=({"reason": reason, "classification": "incomplete"},),
        source_layout_id=source_layout_id,
        result_layout_id=result_layout_id,
    )
