"""Differential checks against the original transform/overlay construction."""
import random

import pytest
from shapely.affinity import rotate, translate
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from openparkcad.swept_path import conservative_swept_envelope, resolve_vehicle_overhangs, vehicle_footprint
from openparkcad.vehicle_kinematics import VehiclePose
from tests.road_traversal_support import design_vehicle


def _reference_footprint(vehicle, pose, *, include_margin=True, rear_overhang=None):
    resolution = resolve_vehicle_overhangs(vehicle, rear_overhang=rear_overhang)
    assert resolution.valid
    margin = vehicle.swept_path_margin if include_margin else 0
    rear = -resolution.rear_overhang - margin
    front = vehicle.wheelbase + resolution.front_overhang + margin
    half = vehicle.width / 2 + margin
    local = Polygon([(rear, -half), (front, -half), (front, half), (rear, half)])
    return translate(rotate(local, pose.heading_degrees, origin=(0, 0)), xoff=pose.x, yoff=pose.y)


@pytest.mark.parametrize("include_margin", [False, True])
@pytest.mark.parametrize("rear_overhang", [None, 1.0])
def test_footprints_match_original_transforms_across_poses(include_margin, rear_overhang):
    rng = random.Random(260926)
    vehicle = design_vehicle()
    angles = [0, 90, 180, 270, 360, -90, 1e-12, 90 + 1e-12]
    angles += [rng.uniform(-720, 720) for _ in range(100)]
    for angle in angles:
        pose = VehiclePose(rng.uniform(-1000, 1000), rng.uniform(-1000, 1000), angle)
        expected = _reference_footprint(vehicle, pose, include_margin=include_margin, rear_overhang=rear_overhang)
        actual = vehicle_footprint(vehicle, pose, include_margin=include_margin, rear_overhang=rear_overhang)
        assert actual.equals_exact(expected, 1e-10)


@pytest.mark.parametrize("seed", range(20))
def test_continuous_envelopes_contain_original_sampled_union_and_hull(seed):
    rng = random.Random(seed)
    vehicle = design_vehicle(swept_path_margin=rng.choice([0, 0.15, 0.3, 0.5]))
    poses = [VehiclePose(i * 0.2, 0.1 * i * i, 17 + 2 * i) for i in range(1 + seed % 9)]
    footprints = [_reference_footprint(vehicle, pose) for pose in poses]
    expected = footprints[0] if len(footprints) == 1 else unary_union([
        unary_union((a, b)).convex_hull for a, b in zip(footprints, footprints[1:])])
    actual = conservative_swept_envelope(vehicle, poses)
    assert expected.difference(actual.buffer(1e-10)).area < 1e-10
    # The stronger continuous envelope must retain every previously detected
    # sampled collision; it can additionally detect between-sample bulges.
    for _ in range(20):
        x, y = rng.uniform(-3, 8), rng.uniform(-3, 12)
        obstacle = box(x, y, x + 0.15, y + 0.15)
        if expected.intersects(obstacle):
            assert actual.intersects(obstacle)


def test_contact_with_footprint_boundary_is_preserved():
    vehicle = design_vehicle()
    pose = VehiclePose(0, 0, 0)
    expected = _reference_footprint(vehicle, pose)
    actual = vehicle_footprint(vehicle, pose)
    contact = box(4.1, -0.1, 4.5, 0.1)
    assert expected.intersects(contact) and actual.intersects(contact)
