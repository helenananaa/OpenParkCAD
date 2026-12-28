"""Cached obstacle growth must preserve exact motion evidence and exclusions."""
from dataclasses import asdict, replace

import pytest
from shapely.affinity import rotate, translate
from shapely.geometry import GeometryCollection, box
from shapely.geometry.base import BaseGeometry

from openparkcad.road_transitions import OccupancySet, evaluate_motion
from openparkcad.road_traversal_models import parse_traversal_policy
from openparkcad.vehicle_kinematics import VehiclePose, straight_motion
from tests.road_traversal_support import design_vehicle, through_layout


def occupancy(obstacles):
    return OccupancySet(box(-50, -50, 50, 50), box(-50, -50, 50, 50),
                        GeometryCollection(), dict(obstacles), {}, {})


def semantic(evidence):
    result = asdict(evidence)
    result.pop("duration_seconds")
    return result


@pytest.mark.parametrize("angle", [0, 37, 137])
@pytest.mark.parametrize("origin", [0, 1000000])
@pytest.mark.parametrize("excluded", [None, "target", "remote"])
def test_reused_growth_matches_uncached_collision_evidence(angle, origin, excluded):
    def transform(geometry):
        return translate(rotate(geometry, angle, origin=(0, 0)), origin, origin)
    scene = occupancy({"target": transform(box(4, -1, 6, 1)),
                       "remote": transform(box(20, 20, 21, 21)),
                       "empty": GeometryCollection()})
    vehicle = design_vehicle()
    policy = parse_traversal_policy(through_layout().site)
    arguments = dict(allowed=transform(box(-50, -50, 50, 50)), policy=policy, family="test_growth")
    start = VehiclePose(origin, origin, angle)
    for _ in range(2):
        plain = evaluate_motion(vehicle, start, (straight_motion(8),),
                                obstacles=scene.obstacles_excluding_stall(excluded), **arguments)
        reused = evaluate_motion(vehicle, start, (straight_motion(8),),
                                 obstacles=scene.motion_obstacles(excluded), **arguments)
        assert semantic(reused) == semantic(plain)


def test_continuous_envelope_needs_no_second_obstacle_growth(monkeypatch):
    obstacle = box(20, 20, 21, 21)
    scene = occupancy({"remote": obstacle})
    original_buffer = BaseGeometry.buffer
    calls = []

    def counted_buffer(geometry, distance, *args, **kwargs):
        if geometry is obstacle:
            calls.append(distance)
        return original_buffer(geometry, distance, *args, **kwargs)

    monkeypatch.setattr(BaseGeometry, "buffer", counted_buffer)
    vehicle = design_vehicle()
    policy = parse_traversal_policy(through_layout().site)
    for current in (policy, policy, replace(policy, max_heading_step_degrees=4), policy):
        evaluate_motion(vehicle, VehiclePose(0, 0), (straight_motion(8),),
                        allowed=scene.road_pavement, obstacles=scene.motion_obstacles(None),
                        policy=current, family="test_growth")
    assert calls == []
    assert len(scene._motion_buffers.geometry_checks.entries) == 1
    other_scene = occupancy({"remote": obstacle})
    evaluate_motion(vehicle, VehiclePose(0, 0), (straight_motion(8),),
                    allowed=other_scene.road_pavement, obstacles=other_scene.motion_obstacles(None),
                    policy=policy, family="test_growth")
    assert calls == []
    assert len(other_scene._motion_buffers.geometry_checks.entries) == 1


def test_replaced_stall_geometry_and_exclusion_never_reuse_stale_obstacles():
    scene = occupancy({"target": box(20, 20, 21, 21)})
    vehicle = design_vehicle()
    policy = parse_traversal_policy(through_layout().site)

    def check(obstacles):
        return evaluate_motion(vehicle, VehiclePose(0, 0), (straight_motion(8),),
                               allowed=scene.road_pavement, obstacles=obstacles,
                               policy=policy, family="test_growth")

    frozen_obstacles = scene.motion_obstacles(None)
    assert check(frozen_obstacles).valid
    scene.stall_faces["target"] = box(4, -1, 6, 1)
    assert not check(scene.motion_obstacles(None)).valid
    assert check(scene.motion_obstacles("target")).valid
    assert check(frozen_obstacles).valid
