"""Connection reuse preserves physics and is limited to one occupancy."""
from dataclasses import replace
from pathlib import Path

import pytest

import openparkcad.road_traversal as traversal
from openparkcad.parking_motion_adapter import parking_motion_for_stall
from openparkcad.road_transitions import build_occupancy, make_state
from openparkcad.road_traversal_models import parse_traversal_policy
from openparkcad.vehicle_kinematics import VehiclePose
from tests.road_traversal_support import through_layout


def context():
    assert Path(traversal.__file__).resolve().parent.parent == Path(__file__).resolve().parent.parent
    layout = through_layout(time_budget_seconds=60)
    occupancy = build_occupancy(layout)
    vehicle = layout.site.vehicle
    policy = parse_traversal_policy(layout.site)
    start = make_state("road", VehiclePose(10, 5, 0), aisle_id="A-MAIN")
    end = make_state("road", VehiclePose(15, 5, 0), aisle_id="A-MAIN")
    return layout, occupancy, vehicle, policy, start, end


@pytest.mark.parametrize("blocked", [False, True])
def test_real_connection_and_failure_reused_without_changing_edges(monkeypatch, blocked):
    _, occupancy, vehicle, policy, start, end = context()
    if blocked:
        occupancy = build_occupancy(through_layout(extra_obstacle=[(11, 2), (14, 2), (14, 8), (11, 8)]))
    memo = traversal._ConnectionMemo(occupancy, vehicle, policy)
    original = traversal.connect_states
    calls = []
    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(traversal, "connect_states", counted)
    graphs = []
    for cache in (memo, memo, None):
        outgoing = {}
        traversal._try_add_connection(vehicle, start, end, occupancy, policy, outgoing, memo=cache)
        graphs.append(outgoing)
    assert len(calls) == 2 and graphs[0] == graphs[1] == graphs[2]
    assert bool(graphs[0]) is (not blocked)


@pytest.mark.parametrize("change", ["pose", "kind", "direction", "family", "tangent"])
def test_full_states_and_connection_options_are_part_of_key(monkeypatch, change):
    _, occupancy, vehicle, policy, start, end = context()
    memo = traversal._ConnectionMemo(occupancy, vehicle, policy)
    calls = []
    def no_connection(*args, **kwargs):
        calls.append(1)
        return None
    monkeypatch.setattr(traversal, "connect_states", no_connection)
    traversal._try_add_connection(vehicle, start, end, occupancy, policy, {}, memo=memo)
    changed = end
    options = {}
    if change == "pose":
        changed = replace(end, pose=VehiclePose(15.000001, 5, 0))
    elif change == "kind":
        changed = replace(end, kind="parking_start")
    elif change == "direction":
        changed = replace(end, travel_direction="reverse")
    elif change == "family":
        options["family_hint"] = "entrance_throat_to_main"
    else:
        options["tangent_only"] = True
    traversal._try_add_connection(vehicle, start, changed, occupancy, policy, {}, memo=memo, **options)
    assert len(calls) == 2


@pytest.mark.parametrize("change", ["occupancy", "vehicle", "policy"])
def test_changed_validation_context_cannot_use_old_connection(monkeypatch, change):
    _, occupancy, vehicle, policy, start, end = context()
    memo = traversal._ConnectionMemo(occupancy, vehicle, policy)
    original = traversal.connect_states
    calls = []
    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(traversal, "connect_states", counted)
    traversal._try_add_connection(vehicle, start, end, occupancy, policy, {}, memo=memo)
    if change == "occupancy":
        occupancy = build_occupancy(through_layout(extra_obstacle=[(11, 2), (14, 2), (14, 8), (11, 8)]))
    elif change == "vehicle":
        vehicle = replace(vehicle, width=10)
    else:
        policy = replace(policy, position_tolerance_m=policy.position_tolerance_m / 2)
    reused, fresh = {}, {}
    traversal._try_add_connection(vehicle, start, end, occupancy, policy, reused, memo=memo)
    traversal._try_add_connection(vehicle, start, end, occupancy, policy, fresh)
    assert len(calls) == 3 and reused == fresh
    if change in {"occupancy", "vehicle"}:
        assert not reused


def test_graph_attempts_reuse_connections_and_keep_exact_states_and_edges(monkeypatch):
    layout, occupancy, vehicle, policy, _, _ = context()
    motions = {stall.id: parking_motion_for_stall(layout, stall, occupancy, policy, vehicle)
               for stall in layout.stalls}
    calls = []
    for name in ("connect_states", "try_arc_turn"):
        original = getattr(traversal, name)
        def counted(*args, _original=original, **kwargs):
            calls.append(1)
            return _original(*args, **kwargs)
        monkeypatch.setattr(traversal, name, counted)
    memo = traversal._ConnectionMemo(occupancy, vehicle, policy)
    first = traversal._build_pose_graph(layout, occupancy, policy, vehicle, motions, None, connection_memo=memo)
    first_calls = len(calls)
    second = traversal._build_pose_graph(layout, occupancy, policy, vehicle, motions, None, connection_memo=memo)
    assert first_calls > 0 and len(calls) == first_calls and first == second
    fresh = traversal._build_pose_graph(layout, occupancy, policy, vehicle, motions, None)
    assert len(calls) == first_calls * 2 and fresh == first
