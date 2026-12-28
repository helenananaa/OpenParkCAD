"""Reused tolerance geometry must keep every trajectory's collision evidence fresh."""
from dataclasses import replace

import pytest
import shapely
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon, box
from shapely.geometry.base import BaseGeometry

import openparkcad.swept_path as swept
from openparkcad.vehicle_kinematics import VehiclePose, straight_motion
from tests.road_traversal_support import design_vehicle


@pytest.mark.parametrize("tolerance", [0.0, -0.0, 1e-7, 0.05])
@pytest.mark.parametrize("kind", ["clear", "collision", "outside", "hole", "multi"])
def test_reused_buffers_preserve_complete_results_for_changing_paths(tolerance, kind):
    boundary = box(-40, -40, 80, 80)
    obstacles = [box(30, 30, 31, 31)]
    if kind == "collision":
        obstacles += [box(1, -1, 2, 1)]
    elif kind == "outside":
        boundary = box(20, 20, 30, 30)
    elif kind == "hole":
        boundary = Polygon(boundary.exterior.coords, [box(1, -1, 2, 1).exterior.coords])
    elif kind == "multi":
        boundary = MultiPolygon([boundary, box(100, 100, 110, 110)])
        obstacles += [GeometryCollection([box(1, -1, 2, 1)])]
    memo = swept._GeometryValidationMemo()
    for pose in (VehiclePose(0, 0, 0), VehiclePose(0, 10, 0), VehiclePose(0, 0, 0)):
        args = (design_vehicle(), pose, [straight_motion(3)])
        kwargs = dict(boundary=boundary, obstacles=obstacles, geometry_tolerance=tolerance)
        original = swept.validate_swept_path(*args, **kwargs)
        cached = swept.validate_swept_path(*args, **kwargs, _geometry_cache=memo)
        assert cached.to_record() == original.to_record()
        assert cached.envelope.wkb == original.envelope.wkb
        assert cached.collision_geometry.wkb == original.collision_geometry.wkb


def test_hot_buffers_do_not_hide_replaced_or_mutated_obstacles():
    memo = swept._GeometryValidationMemo()
    boundary = box(-40, -40, 80, 80)
    points = [(30, 30), (31, 30), (31, 31), (30, 31)]
    args = (design_vehicle(), VehiclePose(0, 0, 0), [straight_motion(3)])
    for obstacle, expected in ((points, True), (box(1, -1, 2, 1), False)):
        result = swept.validate_swept_path(*args, boundary=boundary, obstacles=[obstacle], _geometry_cache=memo)
        assert result.valid is expected
    points[:] = [(1, -1), (2, -1), (2, 1), (1, 1)]
    result = swept.validate_swept_path(*args, boundary=boundary, obstacles=[points], _geometry_cache=memo)
    assert not result.valid and result.colliding_obstacle_indices == (0,)


def test_changed_tolerance_vehicle_and_path_recheck_collision():
    vehicle = design_vehicle()
    memo = swept._GeometryValidationMemo()
    obstacle = box(1, 1.3, 2, 2)
    for tolerance, active_vehicle in ((0.0, vehicle), (0.05, vehicle), (0.0, replace(vehicle, width=3.0))):
        args = (active_vehicle, VehiclePose(0, 0, 0), [straight_motion(3)])
        kwargs = dict(obstacles=[obstacle], geometry_tolerance=tolerance)
        cached = swept.validate_swept_path(*args, **kwargs, _geometry_cache=memo)
        assert cached.to_record() == swept.validate_swept_path(*args, **kwargs).to_record()


def test_invalid_geometry_after_warming_keeps_error_and_index():
    memo = swept._GeometryValidationMemo()
    args = (design_vehicle(), VehiclePose(0, 0, 0), [straight_motion(3)])
    clear = box(30, 30, 31, 31)
    assert swept.validate_swept_path(*args, obstacles=[clear], _geometry_cache=memo).valid
    invalid = Polygon([(100, 100), (102, 102), (102, 100), (100, 102)])
    for obstacles in ([invalid], [clear, invalid]):
        kwargs = dict(obstacles=obstacles)
        result = swept.validate_swept_path(*args, **kwargs, _geometry_cache=memo)
        assert result.to_record() == swept.validate_swept_path(*args, **kwargs).to_record()
        assert result.reason == "invalid_obstacle_geometry"


def test_default_buffers_are_exact_bounded_and_keep_originals_alive():
    memo = swept._GeometryValidationMemo()
    geometry = box(0, 0, 1, 1)
    for tolerance in (0.0, -0.0, 0.1, 0.1):
        buffered = memo.buffer(geometry, tolerance)
        assert buffered.wkb == geometry.buffer(tolerance).wkb
    assert len(memo.buffers) == 3
    assert memo.buffer(geometry, 0.1) is memo.buffer(geometry, 0.1)
    for index in range(1025):
        memo.buffer(box(index, 0, index + 0.5, 1), 0.1)
    assert len(memo.buffers) == 1024
    assert all(key[0] == id(entry[0]) for key, entry in memo.buffers.items())
    assert not swept._GeometryValidationMemo().buffers


@pytest.mark.parametrize("provider_owner", [BaseGeometry, Polygon])
def test_replaced_buffer_provider_keeps_live_calls_even_after_warming(monkeypatch, provider_owner):
    geometry = box(0, 0, 1, 1)
    memo = swept._GeometryValidationMemo()
    memo.buffer(geometry, 0.1)
    original = geometry.buffer
    calls = []

    def buffer(self, distance):
        calls.append((self, distance))
        return original(distance * 2)

    monkeypatch.setattr(provider_owner, "buffer", buffer)
    for _ in range(2):
        assert memo.buffer(geometry, 0.1).wkb == original(0.2).wkb
    assert len(calls) == 2


def test_geometry_subclass_uses_its_provider_without_reuse():
    class CustomPolygon(Polygon):
        __slots__ = ()

        def buffer(self, distance, **kwargs):
            return super().buffer(distance * 2, **kwargs)

    # GEOS constructors produce native classes; class reassignment supplies a
    # direct API subclass without relying on subclass construction behavior.
    geometry = box(0, 0, 1, 1)
    geometry.__class__ = CustomPolygon
    memo = swept._GeometryValidationMemo()
    assert memo.buffer(geometry, 0.1).wkb == BaseGeometry.buffer(geometry, 0.2).wkb
    assert not memo.buffers


def test_replaced_shapely_buffer_provider_is_observed_after_warming(monkeypatch):
    geometry = box(0, 0, 1, 1)
    memo = swept._GeometryValidationMemo()
    memo.buffer(geometry, 0.1)
    original = shapely.buffer
    calls = []

    def buffer(geometry, distance, **kwargs):
        calls.append(distance)
        return original(geometry, distance * 2, **kwargs)

    monkeypatch.setattr(shapely, "buffer", buffer)
    for _ in range(2):
        assert memo.buffer(geometry, 0.1).wkb == geometry.buffer(0.1).wkb
    assert calls == [0.1] * 4
