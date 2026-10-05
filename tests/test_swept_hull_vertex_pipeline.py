"""Vertex convex hulls preserve the prior point set and injection contract."""
from collections import Counter
from dataclasses import asdict, replace
import math
import sys
from types import SimpleNamespace

import pytest
import shapely
from shapely.geometry import GeometryCollection

import openparkcad.swept_path as swept
from openparkcad.models import VehicleSpec
from openparkcad.vehicle_kinematics import VehiclePose
from tests.road_traversal_support import design_vehicle


def legacy_envelope(vehicle, poses, *, rear_overhang=None, _straight_motion=False, _turn_intervals=None):
    """Freeze 883dbf7 GEOS construction, retaining dynamic provider lookups."""
    if not poses:
        return GeometryCollection()
    if len(poses) == 1:
        return swept.vehicle_footprint(vehicle, poses[0], rear_overhang=rear_overhang)
    footprints = swept.batch_polygons(swept._vehicle_footprint_batch_vertices(vehicle, poses, rear_overhang))
    if _straight_motion:
        return swept.batch_convex_hull(swept.batch_collections(footprints))
    pairs = [[first, second] for first, second in zip(footprints, footprints[1:])]
    slabs = swept.batch_convex_hull(swept.batch_collections(pairs))
    bounds = swept._between_sample_bounds(vehicle, poses, rear_overhang, _turn_intervals)
    if any(bounds):
        slabs = swept.batch_buffer(slabs, bounds, join_style="mitre")
    return swept.unary_union(slabs)


@pytest.mark.parametrize("straight", [False, True])
@pytest.mark.parametrize("offset", [0., -1_000_000., 1_000_000.])
@pytest.mark.parametrize("angle", [-450., 0., 37., 90., 360.])
def test_dense_inputs_preserve_hulls_buffers_ordered_union_and_final_bytes(monkeypatch, straight, offset, angle):
    poses = [VehiclePose(offset + 6 * math.sin(i / 20), -offset + 6 * (1 - math.cos(i / 20)),
                         angle if straight else angle + i * 1.3) for i in range(91)]
    vehicle = design_vehicle()
    union_inputs = []
    original_union = swept.unary_union
    def capture_union(parts):
        union_inputs.append([part.wkb for part in parts])
        return original_union(parts)
    monkeypatch.setattr(swept, "unary_union", capture_union)
    expected = legacy_envelope(vehicle, poses, _straight_motion=straight)
    actual = swept._build_swept_envelope(vehicle, poses, _straight_motion=straight)
    assert actual.wkb == expected.wkb
    assert union_inputs == [] if straight else union_inputs[0] == union_inputs[1]


@pytest.mark.parametrize("delta", [0., -360., 360.])
@pytest.mark.parametrize("rear", [None, .7])
def test_stationary_endpoints_full_revolution_and_explicit_rear_preserve_bytes(delta, rear):
    vehicle = design_vehicle(front_overhang=None, rear_overhang=None)
    poses = [VehiclePose(-0., 0., -90.), VehiclePose(0., -0., -90.)]
    kwargs = {"rear_overhang": rear, "_turn_intervals": [(6., delta)]}
    assert swept._build_swept_envelope(vehicle, poses, **kwargs).wkb == legacy_envelope(vehicle, poses, **kwargs).wkb


@pytest.mark.parametrize("straight", [False, True])
def test_native_pipeline_skips_polygon_and_collection_construction_without_spy_injection(straight):
    counts = Counter()
    def profile(frame, event, arg):
        if event == "call" and frame.f_code.co_filename.replace("\\", "/").endswith("shapely/creation.py"):
            counts[frame.f_code.co_name] += 1
    previous = sys.getprofile()
    sys.setprofile(profile)
    try:
        swept._build_swept_envelope(design_vehicle(), [VehiclePose(i / 5, 0, 0) for i in range(31)], _straight_motion=straight)
    finally:
        sys.setprofile(previous)
    assert counts["polygons"] == counts["geometrycollections"] == 0
    assert counts["linestrings"] == 1


@pytest.mark.parametrize("location,name", [("swept", "batch_polygons"), ("swept", "batch_collections"),
    ("swept", "batch_convex_hull"), ("swept", "batch_linestrings"),
    ("shapely", "polygons"), ("shapely", "geometrycollections"),
    ("shapely", "convex_hull"), ("shapely", "linestrings"),
    ("swept", "_vehicle_body_frame"), ("swept", "_vertices_in_body_frame"),
    ("swept", "_vehicle_footprint_batch_vertices"), ("swept", "resolve_vehicle_overhangs")])
def test_provider_injections_keep_original_path_and_call_order(monkeypatch, location, name):
    provider = swept if location == "swept" else shapely
    original = getattr(provider, name)
    calls = []
    def wrapped(*args, **kwargs):
        calls.append(name)
        return original(*args, **kwargs)
    monkeypatch.setattr(provider, name, wrapped)
    vehicle = design_vehicle()
    poses = [VehiclePose(0, 0), VehiclePose(1, 0, 10), VehiclePose(2, .1, 20)]
    assert not swept._native_hull_vertex_pipeline(vehicle, poses, None)
    expected = legacy_envelope(vehicle, poses)
    before = list(calls)
    calls.clear()
    actual = swept._build_swept_envelope(vehicle, poses)
    assert actual.wkb == expected.wkb
    assert calls == before


@pytest.mark.parametrize("name", ["batch_polygons", "batch_collections", "batch_convex_hull"])
def test_original_constructor_exceptions_precede_invalid_interval_errors(monkeypatch, name):
    def broken(*args, **kwargs):
        raise RuntimeError("injected " + name)
    monkeypatch.setattr(swept, name, broken)
    poses = [VehiclePose(0, 0), VehiclePose(1, 0)]
    for call in (legacy_envelope, swept._build_swept_envelope):
        with pytest.raises(RuntimeError, match="injected " + name):
            call(design_vehicle(), poses, _turn_intervals=[])


@pytest.mark.parametrize("name", ["batch_polygons", "batch_collections", "batch_convex_hull", "batch_linestrings",
                                  "_vehicle_body_frame", "_vertices_in_body_frame",
                                  "_vehicle_footprint_batch_vertices", "resolve_vehicle_overhangs"])
def test_in_place_provider_code_replacement_keeps_original_path(monkeypatch, name):
    provider = getattr(swept, name)
    # Decorated Shapely providers have closure cells. Keep their count while
    # replacing the same function object's code, preserving its identity.
    count = len(provider.__closure__ or ())
    cells = [f"cell_{index}" for index in range(count)]
    source = "def factory():\n" + "".join(f"    {cell} = None\n" for cell in cells)
    source += "    def replacement(*args, **kwargs):\n"
    if cells:
        source += "        ignored = (" + ",".join(cells) + ",)\n"
    source += "        raise RuntimeError('in-place provider code')\n    return replacement\n"
    namespace = {}
    exec(source, namespace)
    replacement = namespace["factory"]()
    monkeypatch.setattr(provider, "__code__", replacement.__code__)
    assert getattr(swept, name) is provider
    vehicle = design_vehicle()
    poses = [VehiclePose(0, 0), VehiclePose(1, 0, 10)]
    assert not swept._native_hull_vertex_pipeline(vehicle, poses, None)
    if name == "batch_linestrings":
        assert swept._build_swept_envelope(vehicle, poses).wkb == legacy_envelope(vehicle, poses).wkb
    else:
        for call in (legacy_envelope, swept._build_swept_envelope):
            with pytest.raises(RuntimeError, match="in-place provider code"):
                call(vehicle, poses)


@pytest.mark.parametrize("name", ["batch_polygons", "batch_collections", "batch_convex_hull", "batch_linestrings",
                                  "_vehicle_body_frame", "_vertices_in_body_frame",
                                  "_vehicle_footprint_batch_vertices", "resolve_vehicle_overhangs"])
@pytest.mark.parametrize("attribute", ["__defaults__", "__kwdefaults__"])
def test_default_mutation_keeps_original_function_identity_and_fallback(monkeypatch, name, attribute):
    provider = getattr(swept, name)
    code = provider.__code__
    original = getattr(provider, attribute)
    if attribute == "__defaults__":
        monkeypatch.setattr(provider, attribute, (None,))
    elif original is None:
        monkeypatch.setattr(provider, attribute, {"unused_default": 1})
    else:
        monkeypatch.setitem(original, "unused_default", 1)
    assert getattr(swept, name) is provider and provider.__code__ is code
    vehicle = design_vehicle()
    poses = [VehiclePose(0, 0), VehiclePose(1, 0, 10)]
    assert not swept._native_hull_vertex_pipeline(vehicle, poses, None)
    assert swept._build_swept_envelope(vehicle, poses).wkb == legacy_envelope(vehicle, poses).wkb


@pytest.mark.parametrize("kind", ["inner_defaults", "inner_kwdefaults", "inner_code", "wrapped_binding"])
def test_wrapped_polygon_provider_changes_keep_original_effect_and_errors(monkeypatch, kind):
    provider = swept.batch_polygons
    inner = provider
    while getattr(inner, "__wrapped__", None) is not None:
        inner = inner.__wrapped__
    assert inner is not provider
    code = provider.__code__
    if kind == "inner_defaults":
        monkeypatch.setattr(inner, "__defaults__", ("invalid-hole-default",))
    elif kind == "inner_kwdefaults":
        monkeypatch.setitem(inner.__kwdefaults__, "indices", [0])
    elif kind == "inner_code":
        def replacement(*args, **kwargs):
            raise RuntimeError("wrapped provider code changed")
        assert inner.__closure__ is None
        monkeypatch.setattr(inner, "__code__", replacement.__code__)
    else:
        monkeypatch.setattr(provider, "__wrapped__", lambda *args, **kwargs: None)
    assert swept.batch_polygons is provider and provider.__code__ is code
    vehicle = design_vehicle()
    poses = [VehiclePose(0, 0), VehiclePose(1, 0, 10)]
    assert not swept._native_hull_vertex_pipeline(vehicle, poses, None)
    try:
        expected = legacy_envelope(vehicle, poses)
    except Exception as original_error:
        with pytest.raises(type(original_error)) as actual_error:
            swept._build_swept_envelope(vehicle, poses)
        assert str(actual_error.value) == str(original_error)
    else:
        assert swept._build_swept_envelope(vehicle, poses).wkb == expected.wkb


class VehicleSubclass(VehicleSpec):
    pass


class PoseSubclass(VehiclePose):
    pass


class CustomFloat(float):
    pass


@pytest.mark.parametrize("kind", ["body_scalar", "pose_scalar", "rear_scalar", "list_sequence", "tuple_sequence"])
def test_type_identity_guard_does_not_invoke_custom_metaclass_equality(kind):
    comparisons = []

    class EqualityTrap(type):
        def __eq__(cls, other):
            comparisons.append(other)
            raise RuntimeError("custom metaclass equality must retain original call order")

    class Scalar(float, metaclass=EqualityTrap):
        pass

    class PoseList(list, metaclass=EqualityTrap):
        pass

    class PoseTuple(tuple, metaclass=EqualityTrap):
        pass

    vehicle = design_vehicle()
    poses = [VehiclePose(0, 0), VehiclePose(1, 0, 10)]
    rear = None
    if kind == "body_scalar":
        vehicle = replace(vehicle, width=Scalar(vehicle.width))
    elif kind == "pose_scalar":
        poses[0] = replace(poses[0], x=Scalar(0))
    elif kind == "rear_scalar":
        rear = Scalar(1)
    elif kind == "list_sequence":
        poses = PoseList(poses)
    else:
        poses = PoseTuple(poses)

    assert not swept._native_hull_vertex_pipeline(vehicle, poses, rear)
    assert comparisons == []
    try:
        expected = legacy_envelope(vehicle, poses, rear_overhang=rear)
    except Exception as original_error:
        comparisons.clear()
        with pytest.raises(type(original_error)) as actual_error:
            swept._build_swept_envelope(vehicle, poses, rear_overhang=rear)
        assert str(actual_error.value) == str(original_error)
    else:
        comparisons.clear()
        assert swept._build_swept_envelope(vehicle, poses, rear_overhang=rear).wkb == expected.wkb
        assert comparisons == []


@pytest.mark.parametrize("kind", ["vehicle_subclass", "pose_subclass", "duck_vehicle", "duck_pose", "body_scalar", "pose_scalar", "rear_scalar", "pose_sequence"])
def test_non_native_inputs_keep_original_path(monkeypatch, kind):
    vehicle = design_vehicle()
    poses = [VehiclePose(0, 0, 37), VehiclePose(1, 1, 47)]
    rear = None
    if kind == "vehicle_subclass":
        vehicle = VehicleSubclass(**asdict(vehicle))
    elif kind == "pose_subclass":
        poses = [PoseSubclass(**asdict(pose)) for pose in poses]
    elif kind == "duck_vehicle":
        vehicle = SimpleNamespace(**asdict(vehicle))
    elif kind == "duck_pose":
        poses = [SimpleNamespace(**asdict(pose)) for pose in poses]
    elif kind == "body_scalar":
        vehicle = replace(vehicle, width=CustomFloat(vehicle.width))
    elif kind == "pose_scalar":
        poses[0] = replace(poses[0], x=CustomFloat(0))
    elif kind == "rear_scalar":
        rear = CustomFloat(1)
    elif kind == "pose_sequence":
        class PoseList(list):
            pass
        poses = PoseList(poses)
    assert not swept._native_hull_vertex_pipeline(vehicle, poses, rear)
    expected = legacy_envelope(vehicle, poses, rear_overhang=rear)
    def unexpected(*args, **kwargs):
        raise AssertionError("custom input entered vertex carrier path")
    monkeypatch.setattr(swept, "batch_linestrings", unexpected)
    assert swept._build_swept_envelope(vehicle, poses, rear_overhang=rear).wkb == expected.wkb


@pytest.mark.parametrize("vehicle,poses,kwargs", [
    (design_vehicle(length=-1, swept_path_margin=-1), [VehiclePose(float("nan"), 0), VehiclePose(1, 0)], {}),
    (design_vehicle(swept_path_margin=-1), [VehiclePose(float("nan"), 0), VehiclePose(1, 0)], {}),
    (design_vehicle(swept_path_margin=-1), [VehiclePose(0, 0), VehiclePose(float("nan"), 0)], {}),
    (design_vehicle(), [VehiclePose(0, 0), VehiclePose(1, 0)], {"_turn_intervals": []}),
    (design_vehicle(), [VehiclePose(0, 0), VehiclePose(1, 0)], {"_turn_intervals": [(float("inf"), 1)]}),
])
def test_original_error_type_and_priority_are_unchanged(vehicle, poses, kwargs):
    with pytest.raises(Exception) as before:
        legacy_envelope(vehicle, poses, **kwargs)
    with pytest.raises(type(before.value)) as after:
        swept._build_swept_envelope(vehicle, poses, **kwargs)
    assert str(after.value) == str(before.value)


def test_empty_single_and_overflow_sized_inputs_keep_original_entry(monkeypatch):
    vehicle = design_vehicle()
    huge = [VehiclePose(1e308, 0), VehiclePose(1e308, 1)]
    assert not swept._native_hull_vertex_pipeline(vehicle, huge, None)
    assert swept._build_swept_envelope(replace(vehicle, length=-1), []).wkb == GeometryCollection().wkb
    calls = []
    original = swept.vehicle_footprint
    def footprint(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(swept, "vehicle_footprint", footprint)
    pose = VehiclePose(0, 0)
    assert swept._build_swept_envelope(vehicle, [pose]).wkb == original(vehicle, pose).wkb
    assert calls == [1]
