"""Independent continuous-arc receipts, including the millimetre audit gap."""

import math
from dataclasses import replace

import pytest
from shapely.geometry import GeometryCollection, Polygon, box
from shapely.ops import unary_union

from openparkcad.road_transitions import evaluate_motion
from openparkcad.road_traversal_models import parse_traversal_policy
from openparkcad.swept_path import (
    SWEPT_ENVELOPE_MODEL,
    _swept_envelope_scope,
    conservative_swept_envelope,
    validate_swept_path,
    vehicle_footprint,
)
from openparkcad.vehicle_kinematics import VehiclePose, arc_motion
from tests.road_traversal_support import design_vehicle, through_layout


def _vehicle(**kwargs):
    return design_vehicle(min_turning_radius=6.0, turning_radius_reference="rear_axle_center",
                          max_reverse_distance=None, **kwargs)


def _analytic_arc_pose(start, radius, angle, *, reverse=False):
    """Closed-form circle, independent of simulator substep integration."""
    heading = math.radians(start.heading_degrees)
    theta = math.radians(angle)
    signed_radius = radius * (-1 if reverse else 1) * (1 if angle >= 0 else -1)
    local_x = signed_radius * math.sin(theta)
    local_y = signed_radius * (1 - math.cos(theta))
    return VehiclePose(start.x + local_x * math.cos(heading) - local_y * math.sin(heading),
                       start.y + local_x * math.sin(heading) + local_y * math.cos(heading),
                       start.heading_degrees + angle)


@pytest.mark.parametrize("angle", [-90, 90])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("margin", [0.0, 0.3])
@pytest.mark.parametrize("heading,origin", [(0, 0), (359, 0), (37, 1_000_000)])
def test_default_envelope_contains_between_sample_expanded_bodies(angle, reverse, margin, heading, origin):
    vehicle = _vehicle(swept_path_margin=margin)
    start = VehiclePose(origin, -origin, heading)
    segment = arc_motion(vehicle, angle, radius=6.0, reverse=reverse)
    result = validate_swept_path(vehicle, start, [segment])
    assert result.valid
    for step in range(90):
        pose = _analytic_arc_pose(start, 6.0, angle * (step + 0.5) / 90, reverse=reverse)
        footprint = vehicle_footprint(vehicle, pose)
        assert footprint.difference(result.envelope.buffer(1e-9)).area < 1e-9
    assert result.details["swept_envelope_model"] == SWEPT_ENVELOPE_MODEL


@pytest.mark.parametrize("angle", [180, 270, 360, -450])
def test_coarse_intervals_cannot_hide_full_or_large_rotations(angle):
    vehicle = _vehicle()
    start = VehiclePose(0, 0, 0)
    result = validate_swept_path(vehicle, start, [arc_motion(vehicle, angle, radius=6.0)],
                                sample_step=1_000, max_heading_step_degrees=720)
    assert result.valid
    assert len(result.kinematics.poses) == 2
    for index in range(61):
        pose = _analytic_arc_pose(start, 6.0, angle * index / 60)
        assert vehicle_footprint(vehicle, pose).difference(result.envelope.buffer(1e-10)).area < 1e-10


def test_audit_tangent_wall_hits_margin_body_under_default_and_road_sampling():
    vehicle = _vehicle()
    start = VehiclePose(0, 0)
    segment = arc_motion(vehicle, 90, radius=6)
    # Frozen audit receipt: nominal body has no collision, but the expanded
    # margin rectangle at 1 degree overlaps this outward tangent wall.
    wall = Polygon([(4.6567048348658195, -0.923545836020502),
                    (3.7949774335820403, -1.4309173822040706),
                    (3.8457145882003974, -1.5170901223324484),
                    (4.707441989484177, -1.0097185761488798)])
    midpoint = _analytic_arc_pose(start, 6, 1)
    assert vehicle_footprint(vehicle, midpoint).intersects(wall)
    assert not vehicle_footprint(vehicle, midpoint, include_margin=False).intersects(wall)
    default = validate_swept_path(vehicle, start, [segment], obstacles=[wall])
    fine = validate_swept_path(vehicle, start, [segment], obstacles=[wall],
                               sample_step=0.01, max_heading_step_degrees=0.1)
    road = evaluate_motion(vehicle, start, [segment], allowed=box(-100, -100, 100, 100),
                           obstacles=[wall], policy=parse_traversal_policy(through_layout().site),
                           family="audit_tangent_wall")
    assert default.valid is fine.valid is road.valid is False
    assert default.reason == fine.reason == road.reason == "swept_path_intersects_obstacle"
    assert default.colliding_obstacle_indices == (0,)
    assert road.details["swept_envelope_model"] == SWEPT_ENVELOPE_MODEL


def test_continuous_envelope_rejects_old_sampled_hull_as_boundary():
    vehicle = _vehicle()
    start = VehiclePose(0, 0)
    segment = arc_motion(vehicle, 90, radius=6)
    result = validate_swept_path(vehicle, start, [segment])
    footprints = [vehicle_footprint(vehicle, pose) for pose in result.kinematics.poses]
    sampled_boundary = unary_union([GeometryCollection((a, b)).convex_hull
                                    for a, b in zip(footprints, footprints[1:])])
    midpoint = vehicle_footprint(vehicle, _analytic_arc_pose(start, 6, 1))
    assert midpoint.difference(sampled_boundary.buffer(1e-7)).area > 5e-6
    checked = validate_swept_path(vehicle, start, [segment], boundary=sampled_boundary)
    assert checked.valid is False
    assert checked.reason == "swept_path_outside_boundary"
    assert checked.collision_geometry.area > 0


def test_exact_cache_key_distinguishes_turns_between_identical_sampled_poses():
    vehicle = _vehicle()
    poses = (VehiclePose(0, 0), VehiclePose(0, 0))
    with _swept_envelope_scope() as memo:
        stationary = conservative_swept_envelope(vehicle, poses, _turn_intervals=((6.0, 0.0),))
        revolution = conservative_swept_envelope(vehicle, poses, _turn_intervals=((6.0, 360.0),))
        assert len(memo.entries) == 2
        assert revolution.area > stationary.area
        assert vehicle_footprint(vehicle, _analytic_arc_pose(poses[0], 6, 180)).difference(revolution).area == 0


def test_invalid_interval_count_is_rejected_even_after_pose_only_cache_hit():
    vehicle = _vehicle()
    poses = (VehiclePose(0, 0), VehiclePose(1, 0))
    with _swept_envelope_scope():
        conservative_swept_envelope(vehicle, poses)
        with pytest.raises(ValueError, match="intervals"):
            conservative_swept_envelope(vehicle, poses, _turn_intervals=())


def test_pose_only_envelope_also_encloses_short_continuous_arcs():
    vehicle = _vehicle()
    start = VehiclePose(0, 0, 359)
    poses = [start, _analytic_arc_pose(start, 6, 2)]
    envelope = conservative_swept_envelope(vehicle, poses)
    assert vehicle_footprint(vehicle, _analytic_arc_pose(start, 6, 1)).difference(envelope).area == 0
    changed = replace(vehicle, swept_path_margin=0)
    assert conservative_swept_envelope(changed, poses).area < envelope.area
