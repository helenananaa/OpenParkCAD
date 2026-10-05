"""Envelope scopes observe provider replacement without disabling normal reuse."""

from dataclasses import replace
import gc
import weakref

import pytest
from shapely.affinity import translate
from shapely.geometry import box

import openparkcad.swept_path as swept
from openparkcad.models import VehicleSpec
from openparkcad.vehicle_kinematics import VehiclePose, straight_motion


PROVIDERS = ("_build_swept_envelope", "unary_union", "resolve_vehicle_overhangs", "batch_buffer")


def _vehicle():
    return VehicleSpec(length=4.8, width=1.9, wheelbase=2.7, front_overhang=1.0,
                       rear_overhang=1.1, swept_path_margin=0.2)


def _poses(offset=0.0):
    return (VehiclePose(offset, 0.0, 0.0), VehiclePose(offset + 1.0, 0.15, 10.0),
            VehiclePose(offset + 2.0, 0.45, 20.0))


@pytest.mark.parametrize("name", PROVIDERS)
def test_warm_scope_matches_live_changed_provider_geometry_and_restoration(monkeypatch, name):
    vehicle, poses = _vehicle(), _poses()
    original = getattr(swept, name)
    calls = []

    def changed(*args, **kwargs):
        calls.append(name)
        if name == "resolve_vehicle_overhangs":
            resolution = original(*args, **kwargs)
            return replace(resolution, front_overhang=resolution.front_overhang + 0.5)
        if name == "batch_buffer":
            geometries, distances, *tail = args
            return original(geometries, [distance * 2.0 for distance in distances], *tail, **kwargs)
        return translate(original(*args, **kwargs), xoff=13.0, yoff=7.0)

    cold = swept.conservative_swept_envelope(vehicle, poses)
    with swept._swept_envelope_scope() as memo:
        first = swept.conservative_swept_envelope(vehicle, poses)
        assert swept.conservative_swept_envelope(vehicle, poses) is first
        assert first.wkb == cold.wkb
        monkeypatch.setattr(swept, name, changed)
        expected = swept._build_swept_envelope(vehicle, poses)
        expected_calls = list(calls)
        calls.clear()
        actual = swept.conservative_swept_envelope(vehicle, poses)
        assert actual.wkb == expected.wkb and actual.wkb != first.wkb
        assert calls == expected_calls and calls
        assert swept.conservative_swept_envelope(vehicle, poses) is actual
        assert calls == expected_calls
        monkeypatch.setattr(swept, name, original)
        restored = swept.conservative_swept_envelope(vehicle, poses)
        assert restored.wkb == cold.wkb and restored is not first
        assert swept.conservative_swept_envelope(vehicle, poses) is restored
        assert len(memo.entries) == 1
    assert swept._swept_envelope_memo.get() is None


@pytest.mark.parametrize("name", PROVIDERS)
def test_replaced_provider_first_exception_is_live_and_not_cached(monkeypatch, name):
    vehicle, poses = _vehicle(), _poses()
    original = getattr(swept, name)
    calls = []

    def broken(*args, **kwargs):
        calls.append(name)
        raise RuntimeError("changed provider: " + name)

    with swept._swept_envelope_scope() as memo:
        first = swept.conservative_swept_envelope(vehicle, poses)
        monkeypatch.setattr(swept, name, broken)
        with pytest.raises(ValueError, match="Motion intervals must match consecutive pose pairs"):
            swept.conservative_swept_envelope(vehicle, poses, _turn_intervals=[])
        assert calls == []
        with pytest.raises(RuntimeError) as cold_error:
            swept._build_swept_envelope(vehicle, poses)
        calls.clear()
        for _ in range(2):
            with pytest.raises(RuntimeError) as actual_error:
                swept.conservative_swept_envelope(vehicle, poses)
            assert str(actual_error.value) == str(cold_error.value)
            assert not memo.entries
        assert calls == [name, name]
        monkeypatch.setattr(swept, name, original)
        restored = swept.conservative_swept_envelope(vehicle, poses)
        assert restored.wkb == first.wkb and restored is not first


def test_preinstalled_counted_builder_still_reuses_shapes(monkeypatch):
    vehicle, poses = _vehicle(), _poses()
    original = swept._build_swept_envelope
    expected = original(vehicle, poses)
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(swept, "_build_swept_envelope", counted)
    with swept._swept_envelope_scope() as memo:
        first = swept.conservative_swept_envelope(vehicle, poses)
        assert swept.conservative_swept_envelope(vehicle, poses) is first
        assert first.wkb == expected.wkb
        assert calls == [1] and memo.hits == memo.misses == 1


def test_empty_scope_does_not_retain_obsolete_provider_bindings():
    original = swept._build_swept_envelope

    def unused(*args, **kwargs):
        raise AssertionError("An empty scope must not invoke a builder")

    reference = weakref.ref(unused)
    swept._build_swept_envelope = unused
    try:
        with swept._swept_envelope_scope():
            swept._build_swept_envelope = original
            del unused
            gc.collect()
            assert reference() is None
    finally:
        swept._build_swept_envelope = original
    assert swept._swept_envelope_memo.get() is None


def test_changed_epoch_mixed_keys_lru_and_nested_scopes_remain_bounded(monkeypatch):
    vehicle = _vehicle()
    poses = [_poses(offset) for offset in (0.0, 4.0, 8.0)]
    original = swept._build_swept_envelope
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    with swept._swept_envelope_scope(max_entries=2) as outer:
        first = swept.conservative_swept_envelope(vehicle, poses[0])
        swept.conservative_swept_envelope(vehicle, poses[1])
        assert len(outer.entries) == 2
        monkeypatch.setattr(swept, "_build_swept_envelope", counted)
        replaced = [swept.conservative_swept_envelope(vehicle, item) for item in poses]
        assert calls == [1, 1, 1] and len(outer.entries) == 2 and outer.evictions == 1
        assert swept.conservative_swept_envelope(vehicle, poses[1]) is replaced[1]
        with swept._swept_envelope_scope(max_entries=1) as inner:
            nested = swept.conservative_swept_envelope(vehicle, poses[0])
            assert swept.conservative_swept_envelope(vehicle, poses[0]) is nested
            assert nested.wkb == first.wkb and len(inner.entries) == 1
        assert swept._swept_envelope_memo.get() is outer
        assert swept.conservative_swept_envelope(vehicle, poses[2]) is replaced[2]
        assert calls == [1, 1, 1, 1]
        monkeypatch.setattr(swept, "_build_swept_envelope", original)
        restored = swept.conservative_swept_envelope(vehicle, poses[0])
        assert restored.wkb == first.wkb and restored is not first
        assert len(outer.entries) == 1 and outer.misses == 6
    assert swept._swept_envelope_memo.get() is None


def test_changed_builder_reuses_only_shape_and_rechecks_boundary_and_obstacles(monkeypatch):
    vehicle = _vehicle()
    args = (vehicle, VehiclePose(0.0, 0.0, 0.0), (straight_motion(6.0),))
    scenarios = [(box(-20, -20, 30, 20), []),
                 (box(-20, -20, 30, 20), [box(4, -1, 5, 1)]),
                 (box(-20, -20, 4, 20), [])]
    references = [swept.validate_swept_path(*args, boundary=boundary, obstacles=obstacles)
                  for boundary, obstacles in scenarios]
    assert references[0].valid and not references[1].valid and not references[2].valid
    original = swept._build_swept_envelope
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    with swept._swept_envelope_scope() as memo:
        first = swept.validate_swept_path(*args, boundary=scenarios[0][0])
        monkeypatch.setattr(swept, "_build_swept_envelope", counted)
        for (boundary, obstacles), expected in zip(scenarios, references, strict=True):
            actual = swept.validate_swept_path(*args, boundary=boundary, obstacles=obstacles)
            assert (actual.valid, actual.reason, actual.colliding_obstacle_indices) == (
                expected.valid, expected.reason, expected.colliding_obstacle_indices,
            )
            assert actual.envelope.wkb == first.envelope.wkb == expected.envelope.wkb
            assert actual.kinematics == expected.kinematics
        assert calls == [1] and memo.hits == 2 and memo.misses == 2
