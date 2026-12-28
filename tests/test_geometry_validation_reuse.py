"""Exact geometry-check reuse must preserve fail-closed collision evidence."""
import pytest
from shapely.geometry import Polygon, box

import openparkcad.swept_path as swept
from openparkcad.road_transitions import _MotionObstacles, _ObstacleBuffers, evaluate_motion
from openparkcad.road_traversal_models import parse_traversal_policy
from openparkcad.vehicle_kinematics import VehiclePose, straight_motion
from tests.road_traversal_support import design_vehicle, through_layout


@pytest.mark.parametrize('kind', ['clear', 'collision', 'outside', 'empty', 'invalid', 'hole'])
def test_cached_sweep_keeps_exact_evidence(kind):
    boundary = box(-40, -40, 80, 80)
    obstacles = [box(30, 30, 31, 31)]
    if kind == 'collision':
        obstacles += [box(1, -1, 2, 1)]
    elif kind == 'outside':
        boundary = box(20, 20, 30, 30)
    elif kind == 'empty':
        obstacles += [Polygon()]
    elif kind == 'invalid':
        obstacles += [Polygon([(0, 0), (2, 2), (2, 0), (0, 2)])]
    elif kind == 'hole':
        boundary = Polygon(boundary.exterior.coords, [box(1, -1, 2, 1).exterior.coords])
    args = (design_vehicle(), VehiclePose(0, 0, 0), [straight_motion(3)])
    original = swept.validate_swept_path(*args, boundary=boundary, obstacles=obstacles)
    memo = swept._GeometryValidationMemo()
    for _ in range(2):
        cached = swept.validate_swept_path(*args, boundary=boundary, obstacles=obstacles, _geometry_cache=memo)
        assert cached.to_record() == original.to_record()
        assert cached.envelope.wkb == original.envelope.wkb
        if original.collision_geometry is not None:
            assert cached.collision_geometry.wkb == original.collision_geometry.wkb


def test_reused_geometry_checked_once_replacement_and_mutable_inputs_rechecked(monkeypatch):
    original = swept._as_polygon
    checked = []
    def check(raw, label):
        checked.append(raw)
        return original(raw, label)
    monkeypatch.setattr(swept, '_as_polygon', check)
    memo = swept._GeometryValidationMemo()
    geometry = box(0, 0, 3, 3)
    for _ in range(3):
        assert memo.resolve(geometry, 'same') is geometry
    assert len(checked) == 1
    replacement = box(0, 0, 3, 3)
    assert memo.resolve(replacement, 'replacement') is replacement
    assert len(checked) == 2
    points = [(0, 0), (2, 0), (2, 2), (0, 2)]
    assert memo.resolve(points, 'points').area == 4
    points[2] = (4, 2)
    assert memo.resolve(points, 'points').area == 6
    assert len(checked) == 4 and len(memo.entries) == 2


def test_invalid_geometry_keeps_current_index_label_and_never_enters_cache():
    memo = swept._GeometryValidationMemo()
    invalid = Polygon([(0, 0), (2, 2), (2, 0), (0, 2)])
    for label in ('obstacles[0]', 'obstacles[2]'):
        with pytest.raises(ValueError, match=label.replace('[', r'\[').replace(']', r'\]')):
            memo.resolve(invalid, label)
    assert not memo.entries


def test_occupancy_local_cache_keeps_sagitta_and_collision_order():
    vehicle = design_vehicle()
    policy = parse_traversal_policy(through_layout().site)
    boundary = box(-40, -40, 80, 80)
    geometries = (box(30, 30, 31, 31), box(1, -1, 2, 1))
    buffers = _ObstacleBuffers()
    cached = _MotionObstacles(geometries, buffers)
    for obstacles in (cached, cached, list(geometries)):
        evidence = evaluate_motion(vehicle, VehiclePose(0, 0, 0), (straight_motion(3),),
            allowed=boundary, obstacles=obstacles, policy=policy, family='comparison')
        assert evidence.valid is False
        assert evidence.reason == 'swept_path_intersects_obstacle'
        assert evidence.details['colliding_obstacle_indices'] == [1]
    assert len(buffers.geometry_checks.entries) == 2
    second = _ObstacleBuffers()
    assert not second.geometry_checks.entries
    clear = evaluate_motion(vehicle, VehiclePose(0, 0, 0), (straight_motion(3),),
        allowed=boundary, obstacles=_MotionObstacles((geometries[0],), second), policy=policy, family='comparison')
    assert clear.valid and len(second.geometry_checks.entries) == 1
