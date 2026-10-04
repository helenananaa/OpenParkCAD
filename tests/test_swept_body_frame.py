"""Body-frame reuse must preserve the 4bf66a3 construction and error contract."""

from dataclasses import asdict, replace
import math
from types import SimpleNamespace

import pytest
from shapely import buffer, convex_hull, geometrycollections, polygons
from shapely.geometry import GeometryCollection, Polygon
from shapely.ops import unary_union

import openparkcad.swept_path as swept
from openparkcad.models import VehicleSpec
from openparkcad.vehicle_kinematics import VehiclePose
from tests.road_traversal_support import design_vehicle


def baseline_vertices(vehicle, pose, *, include_margin=True, rear_overhang=None):
    """Frozen scalar rotation from 4bf66a3, before body-frame reuse."""
    resolution = swept.resolve_vehicle_overhangs(vehicle, rear_overhang=rear_overhang)
    if not resolution.valid or resolution.front_overhang is None or resolution.rear_overhang is None:
        raise ValueError(resolution.reason or "Vehicle overhangs cannot be resolved")
    if not all(math.isfinite(value) for value in (pose.x, pose.y, pose.heading_degrees)):
        raise ValueError("Vehicle pose must contain finite coordinates and heading")
    margin = vehicle.swept_path_margin if include_margin else 0.0
    if not math.isfinite(margin) or margin < 0.0:
        raise ValueError("Swept-path margin cannot be negative")
    assert vehicle.wheelbase is not None
    rear_x = -resolution.rear_overhang - margin
    front_x = vehicle.wheelbase + resolution.front_overhang + margin
    half_width = vehicle.width / 2.0 + margin
    angle = pose.heading_degrees * math.pi / 180.0
    cosine, sine = math.cos(angle), math.sin(angle)
    if abs(cosine) < 2.5e-16:
        cosine = 0.0
    if abs(sine) < 2.5e-16:
        sine = 0.0
    return [(x * cosine - y * sine + pose.x, x * sine + y * cosine + pose.y)
            for x, y in ((rear_x, -half_width), (front_x, -half_width),
                         (front_x, half_width), (rear_x, half_width))]


def baseline_envelope(vehicle, poses, *, rear_overhang=None, _straight_motion=False, _turn_intervals=None):
    """Freeze geometry order; the continuous-bound function itself is unchanged."""
    if _turn_intervals is not None and len(_turn_intervals) != max(0, len(poses) - 1):
        raise ValueError("Motion intervals must match consecutive pose pairs")
    if not poses:
        return GeometryCollection()
    vertices = [baseline_vertices(vehicle, pose, rear_overhang=rear_overhang) for pose in poses]
    if len(poses) == 1:
        return Polygon(vertices[0])
    footprints = polygons(vertices)
    if _straight_motion:
        return convex_hull(geometrycollections(footprints))
    slabs = convex_hull(geometrycollections([[a, b] for a, b in zip(footprints, footprints[1:])]))
    bounds = swept._between_sample_bounds(vehicle, poses, rear_overhang, _turn_intervals)
    if any(bounds):
        slabs = buffer(slabs, bounds, join_style="mitre")
    return unary_union(slabs)


@pytest.mark.parametrize("count", [0, 1, 2, 121])
@pytest.mark.parametrize("origin", [0, 1_000_000, -1_000_000])
@pytest.mark.parametrize("angle", [0, 37, 90, 179.5, 359, -450])
@pytest.mark.parametrize("straight", [False, True])
def test_dense_heading_and_offset_wkb_matches_frozen_scalar(count, origin, angle, straight):
    poses = [VehiclePose(origin + math.sin(i / 10) * 12,
                         -origin + (1 - math.cos(i / 10)) * 12,
                         angle if straight else angle + i * .7) for i in range(count)]
    vehicle = design_vehicle()
    expected = baseline_envelope(vehicle, poses, _straight_motion=straight)
    actual = swept.conservative_swept_envelope(vehicle, poses, _straight_motion=straight)
    assert actual.wkb == expected.wkb
    assert actual.area == expected.area


@pytest.mark.parametrize("angle", [-450, -90, 90, 180, 360])
@pytest.mark.parametrize("count", [2, 91])
@pytest.mark.parametrize("rear_overhang", [None, .7])
def test_explicit_turn_intervals_full_revolution_and_rear_override_are_bit_exact(angle, count, rear_overhang):
    vehicle = design_vehicle(front_overhang=None, rear_overhang=None)
    poses = [VehiclePose(1_000_000 + 6 * math.sin(math.radians(angle * i / (count - 1))),
                         -1_000_000 + 6 * (1 - math.cos(math.radians(angle * i / (count - 1)))),
                         37 + angle * i / (count - 1)) for i in range(count)]
    intervals = [(6.0, angle / (count - 1))] * (count - 1)
    kwargs = {"rear_overhang": rear_overhang, "_turn_intervals": intervals}
    assert swept.conservative_swept_envelope(vehicle, poses, **kwargs).wkb == baseline_envelope(vehicle, poses, **kwargs).wkb


def test_identical_endpoint_poses_still_distinguish_stationary_and_full_revolution():
    poses = [VehiclePose(0, 0), VehiclePose(0, 0)]
    vehicle = design_vehicle()
    with swept._swept_envelope_scope():
        still = swept.conservative_swept_envelope(vehicle, poses, _turn_intervals=[(6.0, 0.0)])
        revolution = swept.conservative_swept_envelope(vehicle, poses, _turn_intervals=[(6.0, 360.0)])
    assert revolution.wkb == baseline_envelope(vehicle, poses, _turn_intervals=[(6.0, 360.0)]).wkb
    assert still.wkb == baseline_envelope(vehicle, poses, _turn_intervals=[(6.0, 0.0)]).wkb
    assert revolution.area > still.area


@pytest.mark.parametrize("include_margin", [False, True])
@pytest.mark.parametrize("rear_overhang", [None, .7])
@pytest.mark.parametrize("heading", [-450, 0, 37, 90, 359])
def test_public_vehicle_footprint_margin_and_explicit_rear_wkb(include_margin, rear_overhang, heading):
    vehicle = design_vehicle(front_overhang=None, rear_overhang=None)
    pose = VehiclePose(1_000_000, -1_000_000, heading)
    kwargs = {"include_margin": include_margin, "rear_overhang": rear_overhang}
    expected = Polygon(baseline_vertices(vehicle, pose, **kwargs))
    assert swept.vehicle_footprint(vehicle, pose, **kwargs).wkb == expected.wkb


def test_public_vehicle_footprint_without_margin_keeps_invalid_margin_disabled():
    vehicle = design_vehicle(swept_path_margin=float("nan"))
    pose = VehiclePose(0, 0, 37)
    assert swept.vehicle_footprint(vehicle, pose, include_margin=False).wkb == \
        Polygon(baseline_vertices(vehicle, pose, include_margin=False)).wkb


@pytest.mark.parametrize("intervals", [[], [(6, 1), (6, 1)], [(float("nan"), 1)],
                                      [(float("inf"), 1)], [(6, float("nan"))],
                                      [(6, float("inf"))], [(None, 1)]])
def test_invalid_turn_interval_count_and_finite_checks_keep_exact_errors(intervals):
    poses = [VehiclePose(0, 0), VehiclePose(1, 0)]
    vehicle = design_vehicle()
    with pytest.raises(ValueError) as before:
        baseline_envelope(vehicle, poses, _turn_intervals=intervals)
    with pytest.raises(ValueError) as after:
        swept.conservative_swept_envelope(vehicle, poses, _turn_intervals=intervals)
    assert str(after.value) == str(before.value)


@pytest.mark.parametrize("vehicle,poses,message", [
    (design_vehicle(length=-1, swept_path_margin=-1), [VehiclePose(float("nan"), 0), VehiclePose(1, 0)], "invalid_vehicle_length"),
    (design_vehicle(swept_path_margin=-1), [VehiclePose(float("nan"), 0), VehiclePose(1, 0)], "finite coordinates"),
    (design_vehicle(swept_path_margin=-1), [VehiclePose(0, 0), VehiclePose(float("nan"), 0)], "margin cannot"),
    (design_vehicle(), [VehiclePose(0, 0), VehiclePose(float("inf"), 0)], "finite coordinates"),
    (design_vehicle(), [VehiclePose(0, 0), VehiclePose(1, 0, float("nan"))], "finite coordinates"),
    (design_vehicle(swept_path_margin=float("nan")), [VehiclePose(0, 0), VehiclePose(1, 0)], "margin cannot"),
])
def test_validation_error_priority_matches_baseline(vehicle, poses, message):
    with pytest.raises(ValueError, match=message) as before:
        baseline_envelope(vehicle, poses)
    with pytest.raises(ValueError, match=message) as after:
        swept.conservative_swept_envelope(vehicle, poses)
    assert str(after.value) == str(before.value)


def test_empty_and_single_pose_keep_original_validation_entry():
    invalid = design_vehicle(length=-1, swept_path_margin=-1)
    assert swept.conservative_swept_envelope(invalid, []).wkb == baseline_envelope(invalid, []).wkb
    for vehicle, pose in ((invalid, VehiclePose(float("nan"), 0)),
                          (design_vehicle(swept_path_margin=-1), VehiclePose(float("nan"), 0)),
                          (design_vehicle(), VehiclePose(1, 2, 37))):
        try:
            expected = baseline_envelope(vehicle, [pose])
        except ValueError as error:
            with pytest.raises(ValueError) as actual:
                swept.conservative_swept_envelope(vehicle, [pose])
            assert str(actual.value) == str(error)
        else:
            assert swept.conservative_swept_envelope(vehicle, [pose]).wkb == expected.wkb


class VehicleSubclass(VehicleSpec):
    pass


class PoseSubclass(VehiclePose):
    pass


class CustomFloat(float):
    pass


@pytest.mark.parametrize("kind", ["vehicle_subclass", "pose_subclass", "duck_vehicle", "duck_pose",
                                   "custom_body", "custom_pose", "custom_rear", "bool_margin"])
def test_nonstandard_objects_keep_scalar_fallback_and_wkb(monkeypatch, kind):
    vehicle = design_vehicle()
    poses = [VehiclePose(float(i), 1, 37) for i in range(5)]
    rear = None
    if kind == "vehicle_subclass":
        vehicle = VehicleSubclass(**asdict(vehicle))
    elif kind == "pose_subclass":
        poses = [PoseSubclass(pose.x, pose.y, pose.heading_degrees) for pose in poses]
    elif kind == "duck_vehicle":
        vehicle = SimpleNamespace(**asdict(vehicle))
    elif kind == "duck_pose":
        poses = [SimpleNamespace(**asdict(pose)) for pose in poses]
    elif kind == "custom_body":
        vehicle = replace(vehicle, width=CustomFloat(vehicle.width))
    elif kind == "custom_pose":
        poses = [replace(pose, x=CustomFloat(pose.x)) for pose in poses]
    elif kind == "custom_rear":
        vehicle = replace(vehicle, front_overhang=None, rear_overhang=None)
        rear = CustomFloat(.7)
    elif kind == "bool_margin":
        vehicle = replace(vehicle, swept_path_margin=False)
    expected = baseline_envelope(vehicle, poses, rear_overhang=rear, _straight_motion=True)
    calls = []
    original = swept.resolve_vehicle_overhangs
    def resolve(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(swept, "resolve_vehicle_overhangs", resolve)
    assert swept.conservative_swept_envelope(vehicle, poses, rear_overhang=rear, _straight_motion=True).wkb == expected.wkb
    assert len(calls) == len(poses)


@pytest.mark.parametrize("count,straight,expected", [(0, False, 0), (1, False, 1),
                                                     (40, True, 1), (40, False, 2)])
def test_standard_multi_pose_resolves_body_once_and_keeps_bound_resolution(monkeypatch, count, straight, expected):
    calls = []
    original = swept.resolve_vehicle_overhangs
    def resolve(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(swept, "resolve_vehicle_overhangs", resolve)
    poses = [VehiclePose(float(i), float(i) / 3, 37) for i in range(count)]
    swept.conservative_swept_envelope(design_vehicle(), poses, _straight_motion=straight)
    assert len(calls) == expected
