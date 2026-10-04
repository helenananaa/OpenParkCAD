"""Exact road reuse must preserve complete journeys and invocation isolation."""
from dataclasses import replace
import json
from pathlib import Path

import pytest

import openparkcad.road_traversal as traversal
from openparkcad.models import ParkingStall, site_from_dict
from openparkcad.road_transitions import build_occupancy
from openparkcad.road_traversal_models import parse_traversal_policy
from openparkcad.vehicle_kinematics import VehiclePose, straight_motion
from openparkcad.topology_generators.ladder_layout import layout_from_skeleton
from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons
from tests.road_traversal_support import through_layout


def test_configured_budget_is_exact_while_outer_deadline_remains_authoritative():
    policy = parse_traversal_policy(through_layout(time_budget_seconds=120).site)
    started = 456789.123456789
    stop, source, budget = traversal._resolve_deadline(policy, None, None, started)
    assert stop == started + 120
    assert source == "constraints.road_traversal.time_budget_seconds"
    assert budget == 120
    outer = started + 0.125
    stop, source, budget = traversal._resolve_deadline(policy, None, outer, started)
    assert stop == outer
    assert source == "outer_search_budget"
    assert budget == 0.125


@pytest.mark.parametrize("blocked", [False, True])
def test_complete_records_match_without_reuse(monkeypatch, blocked):
    layout = through_layout(
        time_budget_seconds=120,
        extra_stall=ParkingStall(
            id="P-002", polygon=[(23, 8), (25.6, 8), (25.6, 13.4), (23, 13.4)],
            angle_degrees=90, served_by_aisle_id="A-MAIN",
        ),
        extra_obstacle=[(8, 2.2), (12, 2.2), (12, 7.8), (8, 7.8)] if blocked else None,
    )
    calls = []
    original = traversal._recheck_piece

    def counted(*args):
        calls.append(args[-1])
        return original(*args)

    monkeypatch.setattr(traversal, "_recheck_piece", counted)
    reused = traversal.validate_road_traversal(layout)
    reused_calls = calls.copy()
    calls.clear()
    monkeypatch.setattr(traversal, "_road_rechecker", lambda *args: None)
    uncached = traversal.validate_road_traversal(layout)
    for record in (reused, uncached):
        record.pop("elapsed_seconds")
    assert reused == uncached
    assert reused["status"] == ("failed" if blocked else "passed")
    if not blocked:
        assert reused["stall_coverage"] == 2
        assert reused_calls.count("road") <= calls.count("road")
        assert reused_calls.count("parking") == calls.count("parking") == 4


def test_exact_motion_keys_and_context_isolation(monkeypatch):
    layout = through_layout()
    occupancy = build_occupancy(layout)
    policy = parse_traversal_policy(layout.site)
    vehicle = layout.site.vehicle
    calls = []
    original = traversal._recheck_piece

    def counted(*args):
        calls.append(args)
        return original(*args)

    monkeypatch.setattr(traversal, "_recheck_piece", counted)
    check = traversal._road_rechecker(vehicle, occupancy, policy)
    start = VehiclePose(5, 5, 0)
    motion = (straight_motion(1),)
    first = check(start, motion)
    assert first[1].valid
    assert check(start, motion) is first
    assert len(calls) == 1
    for changed_start, changed_motion in (
        (replace(start, x=start.x + 1e-9), motion),
        (replace(start, heading_degrees=1e-9), motion),
        (start, (replace(motion[0], distance=1 + 1e-9),)),
        (start, (replace(motion[0], steering_angle_degrees=1e-9),)),
    ):
        check(changed_start, changed_motion)
    assert len(calls) == 5
    for current_vehicle, current_occupancy, current_policy in (
        (vehicle, occupancy, policy),
        (replace(vehicle, swept_path_margin=0.4), occupancy, policy),
        (vehicle, occupancy, replace(policy, sample_step_m=0.1)),
    ):
        traversal._road_rechecker(current_vehicle, current_occupancy, current_policy)(start, motion)
    assert len(calls) == 8
    blocked = build_occupancy(through_layout(extra_obstacle=[(4, 3), (8, 3), (8, 7), (4, 7)]))
    failed_check = traversal._road_rechecker(vehicle, blocked, policy)
    failure = failed_check(start, motion)
    assert not failure[1].valid
    assert failed_check(start, motion) is failure
    assert len(calls) == 9


def test_cached_road_checks_do_not_bypass_journey_continuity(monkeypatch):
    original = traversal._recheck_journey
    captured = []

    def capture(*args):
        captured.append(args)
        return original(*args)

    monkeypatch.setattr(traversal, "_recheck_journey", capture)
    record = traversal.validate_road_traversal(through_layout(time_budget_seconds=120))
    assert record["status"] == "passed"
    args = list(captured[0])
    outbound = list(args[6])
    first = outbound[0]
    outbound[0] = replace(first, from_state=replace(
        first.from_state, pose=replace(first.from_state.pose, x=first.from_state.pose.x + 1),
    ))
    args[6] = outbound
    result = original(*args)
    assert not result["valid"]
    assert result["reason"] == "journey_pose_discontinuity"


def test_shared_ladder_roads_reuse_checks_with_identical_full_trajectories(monkeypatch):
    fixture = Path(__file__).parent / "fixtures/v0_5/parallel_ladder_traversable_site.json"
    raw = json.loads(fixture.read_text(encoding="utf-8"))
    raw["constraints"]["road_traversal"]["time_budget_seconds"] = 120
    site = site_from_dict(raw)
    skeleton = generate_parallel_ladder_skeletons(site).candidates[0].skeleton
    catalog = build_and_select_ladder_modules(site, skeleton)
    layout = layout_from_skeleton(site, skeleton, catalog.selected_stalls)
    original = traversal.evaluate_motion
    calls = []

    def counted(*args, **kwargs):
        calls.append(kwargs["family"])
        return original(*args, **kwargs)

    monkeypatch.setattr(traversal, "evaluate_motion", counted)
    reused = traversal.validate_road_traversal(layout)
    reused_calls = calls.copy()
    calls.clear()
    monkeypatch.setattr(traversal, "_road_rechecker", lambda *args: None)
    uncached = traversal.validate_road_traversal(layout)
    for record in (reused, uncached):
        record.pop("elapsed_seconds")
    assert reused == uncached
    assert reused["status"] == "passed"
    assert reused["stall_coverage"] == layout.stall_count >= 10
    assert reused_calls.count("recheck_road") < calls.count("recheck_road") / 2
    assert reused_calls.count("recheck_parking") == calls.count("recheck_parking") == 2 * layout.stall_count
