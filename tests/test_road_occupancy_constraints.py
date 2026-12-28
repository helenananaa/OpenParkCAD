"""Road motion must enforce the same declared exclusions as layout generation."""
from dataclasses import replace

import pytest
from shapely.geometry import Point

from openparkcad.models import SiteAreaSpec
from openparkcad.road_transitions import build_occupancy, make_state, try_straight
from openparkcad.road_traversal import road_traversal_satisfied, validate_road_traversal
from openparkcad.road_traversal_models import layout_traversal_identity, parse_traversal_policy
from openparkcad.vehicle_kinematics import VehiclePose
from tests.road_traversal_support import design_vehicle, through_layout


def _with_area(source, *, priority="hard", affects=("swept_path",), clearance=0.0, points=None):
    layout = through_layout()
    points = points or [(8, 3), (10, 3), (10, 7), (8, 7)]
    area = SiteAreaSpec(id="declared-exclusion", kind="obstacle", priority=priority,
                        affects=affects, clearance=clearance,
                        geometry={"type": "polygon", "points": points})
    if source == "reserved":
        site = replace(layout.site, reserved_areas=(area,))
    elif source == "obstacle":
        site = replace(layout.site, obstacles=[points], obstacle_specs=(area,))
    elif source == "feature":
        site = replace(layout.site, site_features=({"id": area.id, "geometry": area.geometry,
                        "priority": priority, "affects": list(affects), "clearance": clearance},))
    elif source == "route":
        site = replace(layout.site, pedestrian_and_emergency={"pedestrian_routes": [
            {"id": area.id, "geometry": area.geometry, "priority": priority,
             "affects": list(affects), "clearance": clearance}]})
    else:
        raise ValueError(source)
    return replace(layout, site=site)


def _straight(layout):
    return try_straight(
        design_vehicle(),
        make_state("road", VehiclePose(5, 5, 0), aisle_id="A-MAIN"),
        make_state("road", VehiclePose(12, 5, 0), aisle_id="A-MAIN"),
        occupancy=build_occupancy(layout), policy=parse_traversal_policy(layout.site), family="straight_forward",
    )


@pytest.mark.parametrize("source", ["reserved", "obstacle", "feature", "route"])
def test_hard_swept_path_exclusion_blocks_crossing(source):
    layout = _with_area(source)
    assert build_occupancy(layout).hard_obstacles.covers(Point(9, 5))
    result = _straight(layout)
    assert result is None or not result[1].valid


@pytest.mark.parametrize("source", ["reserved", "obstacle", "feature", "route"])
def test_advisory_exclusions_do_not_block_road_motion(source):
    layout = _with_area(source, priority="advisory")
    result = _straight(layout)
    assert result is not None and result[1].valid


@pytest.mark.parametrize("source", ["reserved", "feature", "route"])
def test_stall_only_scoped_exclusions_do_not_block_road_motion(source):
    result = _straight(_with_area(source, affects=("stall",)))
    assert result is not None and result[1].valid


def test_physical_obstacle_remains_hard_across_scopes():
    # Unlike reserved areas/features, physical obstacles are always no-go
    # under the existing site contract; their affects metadata cannot relax it.
    result = _straight(_with_area("obstacle", affects=("stall",)))
    assert result is None or not result[1].valid


@pytest.mark.parametrize("source", ["reserved", "obstacle", "feature", "route"])
def test_declared_clearance_blocks_motion_even_when_raw_polygon_is_clear(source):
    polygon = [(8, 7), (10, 7), (10, 8), (8, 8)]
    clear = _straight(_with_area(source, points=polygon))
    assert clear is not None and clear[1].valid
    blocked = _straight(_with_area(source, points=polygon, clearance=1.0))
    assert blocked is None or not blocked[1].valid


@pytest.mark.parametrize("source", ["reserved", "obstacle", "feature", "route"])
def test_changed_exclusions_invalidate_existing_journey_identity(source):
    before = _with_area(source, priority="advisory")
    after = _with_area(source)
    identity = layout_traversal_identity(before, parse_traversal_policy(before.site))
    assert identity != layout_traversal_identity(after, parse_traversal_policy(after.site))
    stale = replace(after, road_traversal_validation={
        "requested": True, "status": "passed", "valid": True, "layout_identity": identity,
    })
    assert not road_traversal_satisfied(stale)


def test_complete_journey_cannot_cross_a_swept_path_only_barrier():
    clear = through_layout(time_budget_seconds=60)
    passed = validate_road_traversal(clear)
    assert passed["status"] == "passed"
    blocked = _with_area("reserved", points=[(8, 0), (10, 0), (10, 20), (8, 20)])
    blocked = replace(blocked, site=replace(blocked.site, constraints=clear.site.constraints))
    rejected = validate_road_traversal(blocked)
    assert rejected["status"] == "failed"
    assert rejected["valid"] is False
    assert rejected["stall_coverage"] == 0
