"""A broad-phase obstacle filter must agree with exact swept-envelope checks."""
from __future__ import annotations

import random

import pytest
from shapely.geometry import Polygon, box

from openparkcad.models import VehicleSpec
from openparkcad.swept_path import validate_swept_path
from openparkcad.vehicle_kinematics import VehiclePose, straight_motion


@pytest.mark.parametrize("tolerance", [0.0, 1e-7, 0.05])
@pytest.mark.parametrize("origin", [0.0, 1_000_000.0])
def test_obstacle_bounds_preserve_exact_collision_indices(tolerance: float, origin: float) -> None:
    vehicle = VehicleSpec(length=2.0, width=1.0, wheelbase=1.0,
                          min_turning_radius=2.0, max_reverse_distance=5.0)
    rng = random.Random(927)
    obstacles = [box(origin + x, origin + y, origin + x + 0.2, origin + y + 0.2)
                 for x, y in ((rng.uniform(-8, 18), rng.uniform(-8, 8)) for _ in range(90))]
    # Include a near-contact shape where the numeric tolerance matters.
    obstacles.append(box(origin + 7.0 + tolerance / 2, origin + 2.5,
                         origin + 7.5, origin + 3.0))
    result = validate_swept_path(
        vehicle, VehiclePose(origin + 1.0, origin + 2.0), [straight_motion(5.0)],
        boundary=box(origin - 10.0, origin - 10.0, origin + 20.0, origin + 10.0), obstacles=obstacles,
        geometry_tolerance=tolerance,
    )
    expected = tuple(index for index, obstacle in enumerate(obstacles)
                     if result.envelope.intersects(obstacle.buffer(tolerance)))
    assert result.colliding_obstacle_indices == expected
    assert result.valid is (not expected)


def test_far_invalid_obstacle_still_fails_closed() -> None:
    vehicle = VehicleSpec(length=2.0, width=1.0, wheelbase=1.0,
                          min_turning_radius=2.0, max_reverse_distance=5.0)
    invalid = Polygon([(100.0, 100.0), (101.0, 101.0),
                       (100.0, 101.0), (101.0, 100.0)])
    result = validate_swept_path(vehicle, VehiclePose(1.0, 2.0),
                                 [straight_motion(5.0)], obstacles=[invalid])
    assert result.valid is False
    assert result.reason == "invalid_obstacle_geometry"
