"""Topological access is weaker than a supported directed vehicle route."""
import json
from pathlib import Path

import openparkcad.road_traversal as traversal
from openparkcad.ladder_repair import repair_ladder_layout
from openparkcad.models import ParkingStall, site_from_dict
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.road_transitions import make_state
from openparkcad.road_traversal_models import RoadTransition
from openparkcad.topology_generators.ladder_layout import layout_from_skeleton
from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons
from openparkcad.vehicle_kinematics import VehiclePose
from tests.road_traversal_support import through_layout


def test_road_route_cannot_shortcut_through_another_stall():
    entry = make_state("entrance_inner", VehiclePose(0, 0), entrance_id="gate")
    road = make_state("road", VehiclePose(5, 0), aisle_id="main")
    target = make_state("parking_start", VehiclePose(10, 0), stall_id="target")
    target_exit = make_state("parking_exit", VehiclePose(10, 0), stall_id="target")
    exit_state = make_state("exit_inner", VehiclePose(15, 0), entrance_id="gate")
    other_start = make_state("parking_start", VehiclePose(1, 1), stall_id="occupied")
    other_parked = make_state("parked", VehiclePose(2, 1), stall_id="occupied")
    other_exit = make_state("parking_exit", VehiclePose(3, 1), stall_id="occupied")
    states = {state.state_id: state for state in (
        entry, road, target, target_exit, exit_state, other_start, other_parked, other_exit
    )}
    graph = traversal._Graph(states=states, outgoing={state_id: [] for state_id in states})

    def connect(name, start, end, cost, relation="road"):
        transition = RoadTransition(name, "test", start, end, (), relation)
        traversal._add_edge(graph.outgoing, transition, end.state_id, cost)

    connect("road-entry", entry, road, 10)
    connect("road-target", road, target, 1)
    connect("shortcut-entry", entry, other_start, 1)
    connect("other-parking-in", other_start, other_parked, 1, "parking_inbound")
    connect("other-parking-out", other_parked, other_exit, 1, "parking_outbound")
    connect("shortcut-target", other_exit, target, 1)
    connect("target-exit", target_exit, exit_state, 1)

    inbound = traversal._shortest_path(graph, [entry.state_id], target.state_id, None)
    assert inbound is not None
    assert [transition.transition_id for transition in inbound] == ["road-entry", "road-target"]
    pose = traversal._pose_graph_reachability(graph)
    assert pose["entry_to_exit_reachable"] is True
    assert pose["stall_count_with_both_road_legs"] == 1
    assert pose["entry_reachable_exit_count"] == 0  # Parking joins the two road legs.

    graph.outgoing[road.state_id].clear()
    pose = traversal._pose_graph_reachability(graph)
    assert pose["entry_to_exit_reachable"] is False
    assert pose["stall_count_with_both_road_legs"] == 0


def test_reachable_pose_graph_still_requires_each_complete_journey():
    layout = through_layout(time_budget_seconds=60)
    record = traversal.validate_road_traversal(layout)
    pose = record["pose_graph"]
    assert record["status"] == "passed"
    assert pose["entry_to_exit_reachable"]
    assert pose["entry_reachable_exit_count"] == 1
    assert pose["entry_reachable_parking_start_count"] == layout.stall_count
    assert record["stall_coverage"] == layout.stall_count


def test_only_unreachable_stall_skips_shortest_path(monkeypatch):
    second = ParkingStall(
        id="P-002",
        polygon=[(23, 8), (25.6, 8), (25.6, 13.4), (23, 13.4)],
        angle_degrees=90,
        served_by_aisle_id="A-MAIN",
        stall_type_id="standard-perpendicular",
    )
    layout = through_layout(extra_stall=second, time_budget_seconds=30)
    baseline = traversal.validate_road_traversal(layout)
    assert baseline["status"] == "passed" and baseline["stall_coverage"] == 2

    build_graph = traversal._build_pose_graph

    def disconnect_second_approach(*args, **kwargs):
        graph = build_graph(*args, **kwargs)
        assert graph is not None
        starts = {state.state_id for state in graph.states.values()
                  if state.kind == "parking_start" and state.stall_id == "P-002"}
        assert len(starts) == 1
        for source, edges in graph.outgoing.items():
            graph.outgoing[source] = [edge for edge in edges if edge[0] not in starts]
        return graph

    calls = 0
    shortest_path = traversal._shortest_path

    def count_paths(*args, **kwargs):
        nonlocal calls
        calls += 1
        return shortest_path(*args, **kwargs)

    monkeypatch.setattr(traversal, "_build_pose_graph", disconnect_second_approach)
    monkeypatch.setattr(traversal, "_shortest_path", count_paths)
    record = traversal.validate_road_traversal(layout)
    assert record["status"] == "failed" and record["stall_coverage"] == 1
    assert record["pose_graph"]["stall_ids_with_both_road_legs"] == ["P-001"]
    assert record["pose_graph"]["entry_reachable_parking_start_ids"] == ["P-001"]
    assert record["pose_graph"]["exit_reachable_parking_exit_ids"] == ["P-001", "P-002"]
    assert [item["status"] for item in record["journeys"]] == ["passed", "failed"]
    assert record["journeys"][1]["details"] == {"prefilter": "pose_graph_stall_road_leg_unreachable"}
    assert calls == 2  # Only the reachable stall gets inbound and outbound searches.


def test_shared_gate_topology_can_lack_vehicle_pose_exit(monkeypatch):
    fixture = Path(__file__).parent / "fixtures/generation_quality/fresh_taper113.json"
    site = site_from_dict(json.loads(fixture.read_text(encoding="utf-8")))
    candidate = generate_parallel_ladder_skeletons(site).candidates[1]
    assert candidate.aisle_count == 2
    catalog = build_and_select_ladder_modules(site, candidate.skeleton, backend="cpsat")
    layout = layout_from_skeleton(site, candidate.skeleton, catalog.selected_stalls)
    config = parse_road_network_mapping(site.optimization["road_network"]).repair
    calls = 0
    original = traversal._shortest_path

    def count_paths(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(traversal, "_shortest_path", count_paths)
    repaired, repair = repair_ladder_layout(layout, config, backend="cpsat")
    road = repaired.road_traversal_validation
    assert repaired.graph_validation["valid"] is True
    assert repair["status"] == "failed" and repair["reason"] == "full_layout_validation_failed"
    assert repair["final_validation"]["pose_graph_entry_to_exit_reachable"] is False
    assert repaired.stall_count == 20
    assert road["status"] == "failed" and road["stall_coverage"] == 0
    assert road["pose_graph"]["entrance_state_count"] == road["pose_graph"]["exit_state_count"] == 1
    assert road["pose_graph"]["entry_reachable_parking_start_count"] > 0
    assert road["pose_graph"]["entry_reachable_exit_count"] == 0
    assert road["pose_graph"]["entry_to_exit_reachable"] is False
    assert all(journey["reason"] == "no_supported_route_found" for journey in road["journeys"])
    assert all(journey["details"] == {"prefilter": "pose_graph_exit_unreachable"} for journey in road["journeys"])
    assert calls == 0  # The shared disconnected graph is rejected once.
