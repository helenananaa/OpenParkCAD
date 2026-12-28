"""Compare bounded scalar reuse with the independent pre-reuse search."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from functools import _lru_cache_wrapper
from itertools import product
import json
import math
from pathlib import Path
import subprocess
import sys
import time
from types import ModuleType
import warnings

import pytest
from shapely.geometry import GeometryCollection, Point, Polygon

from openparkcad import generator, layout_geometry, phase1_candidates as phase1, phase1_extent_reuse as extent_reuse
from openparkcad.models import AisleClassSpec, EntranceSpec, SiteSpec, StallSpec
from openparkcad.phase1_extent_reuse import _Phase1ExtentMemo, _finite_native_extent_wkb, _phase1_extent_memo, _phase1_extent_scope


def _site():
    specs = (StallSpec(id="standard", width=2.5, length=5, allowed_angles=(90.0,)),
             StallSpec(id="compact", width=2.2, length=4.8, allowed_angles=(90.0,)))
    return SiteSpec(
        "extent-reuse", [(0, 0), (40, 0), (40, 32), (0, 32)],
        stall=specs[0], stall_candidates=specs, margin=0.0,
        entrances=[EntranceSpec("entry", "shared", (20.0, 0.0), 8.0, 90.0)],
        aisle_classes=[AisleClassSpec("wide", 6.0)], fixed_aisle_class="wide",
        optimization={"heading_deltas_degrees": [0.0, 2.0], "entrance_offsets": [0.0],
                      "main_aisle_lateral_offsets": [0.0], "enable_branches": False,
                      "enable_main_aisle_dogleg": False, "enable_dual_entrance": False,
                      "enable_connectors": False, "enable_t_end_caps": False},
    )


def _old_extent(site, available, entrance, heading, start):
    # Independent body from HEAD 7ea19ca, prior to the scalar cache. In
    # particular, keep its iterative addition and all 16 binary decisions.
    min_x, min_y, max_x, max_y = phase1.ShapelyPolygon(site.boundary).bounds
    diagonal = math.hypot(max_x - min_x, max_y - min_y)
    step = max(phase1._module_step_width(site), 0.5)
    best = start
    length = start + site.aisle_width * 2
    while length <= diagonal * 1.5:
        candidate = phase1.main_aisle_with_turnaround(site, entrance, heading, start, length)
        if not phase1._geometry_fits(available, candidate):
            break
        best = length
        length += step
    low = best
    high = min(length, diagonal * 1.5)
    for _ in range(16):
        mid = (low + high) / 2
        candidate = phase1.main_aisle_with_turnaround(site, entrance, heading, start, mid)
        if phase1._geometry_fits(available, candidate):
            low = mid
        else:
            high = mid
    return low


def _query(site, *, available=None, heading=90.0, start=0.0):
    return phase1._max_clear_aisle_length(site, available if available is not None else Polygon(site.boundary),
                                        site.entrances[0], heading, start)


@pytest.mark.parametrize("heading", [0.0, 25.0, 90.0, 92.0, -90.0])
@pytest.mark.parametrize("start", [0.0, -0.0, 0.2])
def test_every_original_float_bit_and_full_assignment_order_is_retained(heading, start):
    site = _site()
    expected, actual = [], []
    with _phase1_extent_scope() as memo:
        for main, branch in product(site.stall_candidates, repeat=2):
            assigned = replace(site, stall=main, main_stall=main, branch_stall=branch)
            available = Polygon(assigned.boundary)
            expected.append(_old_extent(assigned, available, assigned.entrances[0], heading, start).hex())
            actual.append(_query(assigned, available=available, heading=heading, start=start).hex())
    assert actual == expected
    assert memo.misses == 2 and memo.hits == 2


def test_branch_pitch_is_required_even_when_main_type_and_frame_are_identical():
    site = _site()
    first = replace(site, main_stall=site.stall_candidates[0], branch_stall=site.stall_candidates[0])
    second = replace(site, main_stall=site.stall_candidates[0], branch_stall=site.stall_candidates[1])
    with _phase1_extent_scope() as memo:
        standard = _query(first)
        compact = _query(second)
    assert standard.hex() != compact.hex()
    assert memo.misses == 2 and memo.hits == 0


@pytest.mark.parametrize("field", ["boundary", "width", "center", "heading", "start", "available", "pitch"])
def test_each_actual_input_change_misses_and_matches_original(field):
    site = _site()
    available, heading, start = Polygon(site.boundary), 90.0, 0.0
    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        if field == "boundary":
            site.boundary[2] = (40.0, 33.0)
        elif field == "width":
            object.__setattr__(site, "aisle_width", 5.8)
        elif field == "center":
            site.entrances[0] = replace(site.entrances[0], center=(20.1, 0.0))
        elif field == "heading":
            heading = 91.0
        elif field == "start":
            start = 0.1
        elif field == "available":
            available = available.difference(Polygon([(15, 25), (25, 25), (25, 32), (15, 32)]))
        elif field == "pitch":
            object.__setattr__(site, "branch_stall", site.stall_candidates[1])
        actual = _query(site, available=available, heading=heading, start=start)
        expected = _old_extent(site, available, site.entrances[0], heading, start)
    assert actual.hex() == expected.hex()
    assert memo.misses == 2 and memo.hits == 0


@pytest.mark.parametrize("owner,name", [
    (phase1, "_geometry_fits"), (phase1, "_module_step_width"),
    (layout_geometry, "main_aisle_polygon"), (layout_geometry.affinity, "rotate"),
    (phase1._geometry_operations, "union_all"),
    # Shapely 2.2 dispatches scalar geometries directly to the native predicate.
    ((phase1._geometry_operations.lib, "covers_scalar")
     if hasattr(phase1._geometry_operations.lib, "covers_scalar") else (phase1._geometry_operations, "covers")),
    (phase1._geometry_operations, "linearrings"), (phase1.BaseGeometry, "covers"),
    (phase1.ShapelyPolygon, "covers"),
])
def test_warm_provider_override_keeps_all_original_calls(monkeypatch, owner, name):
    site = _site()
    available = Polygon(site.boundary)
    calls = []
    original = getattr(owner, name)

    def provider(*args, **kwargs):
        calls.append(name)
        return original(*args, **kwargs)

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(owner, name, provider, raising=False)
        expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
        expected_calls = list(calls)
        calls.clear()
        assert not phase1._main_extent_providers_unchanged()
        actual = _query(site, available=available)
    assert actual.hex() == expected.hex()
    assert calls == expected_calls and calls
    assert memo.hits == 0


@pytest.mark.parametrize("owner,name", [(phase1.BaseGeometry, "bounds"), (phase1.ShapelyPolygon, "bounds"),
                                       (phase1.BaseGeometry, "area"), (phase1.BaseGeometry, "wkb"),
                                       (phase1.BaseGeometry, "is_empty"), (phase1.ShapelyPolygon, "is_empty"),
                                       (phase1.BaseGeometry, "has_z"), (phase1.ShapelyPolygon, "has_z"),
                                       (phase1.LinearRing, "is_empty")])
def test_warm_property_replacement_preserves_original_first_exception(monkeypatch, owner, name):
    site = _site()
    available = Polygon(site.boundary)
    original = getattr(owner, name)
    calls = []

    def getter(geometry):
        calls.append(name)
        return original.__get__(geometry, type(geometry))

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(owner, name, property(getter), raising=False)
        assert not phase1._main_extent_providers_unchanged()
        expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
        expected_calls = list(calls)
        calls.clear()
        actual = _query(site, available=available)
    assert actual.hex() == expected.hex() and calls == expected_calls
    assert memo.hits == 0


@pytest.mark.parametrize("kind", ["code", "defaults", "kwdefaults", "wrapped", "property-code"])
def test_in_place_provider_mutation_disables_warm_reuse(monkeypatch, kind):
    site = _site()
    available = Polygon(site.boundary)
    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        if kind == "code":
            def replacement(value):
                return 2.1
            monkeypatch.setattr(phase1._module_step_width, "__code__", replacement.__code__)
        elif kind == "defaults":
            monkeypatch.setattr(phase1._geometry_fits, "__defaults__", (None,))
        elif kind == "kwdefaults":
            monkeypatch.setattr(phase1._geometry_fits, "__kwdefaults__", {"extra": 1})
        elif kind == "wrapped":
            monkeypatch.setattr(phase1._geometry_fits, "__wrapped__", lambda: None, raising=False)
        else:
            def getter(geometry):
                return (0.0, 0.0, 42.0, 34.0)
            monkeypatch.setattr(phase1.BaseGeometry.bounds.fget, "__code__", getter.__code__)
        assert not phase1._main_extent_providers_unchanged()
        expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
        actual = _query(site, available=available)
    assert actual.hex() == expected.hex() and memo.hits == 0


def test_unknown_coordinate_keeps_boundary_conversion_before_pitch_failure():
    site = _site()
    available = Polygon(site.boundary)
    events = []

    class Coordinate:
        def __float__(self):
            events.append("boundary")
            raise ValueError("boundary before pitch")

    class Pitch:
        def __lt__(self, other):
            events.append("pitch")
            raise ValueError("pitch evaluated")

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        site.boundary[0] = (Coordinate(), 0.0)
        object.__setattr__(site.stall, "width", Pitch())
        with pytest.raises(ValueError, match="boundary before pitch"):
            _query(site, available=available)
    assert events == ["boundary"] and memo.hits == 0


@pytest.mark.parametrize("owner", [phase1.BaseGeometry, phase1.ShapelyPolygon])
def test_geometry_attribute_override_keeps_bounds_before_cache_key_wkb(monkeypatch, owner):
    site = _site()
    available = Polygon(site.boundary)
    original = owner.__getattribute__

    def attribute(geometry, name):
        if name == "bounds":
            raise RuntimeError("first-bounds")
        if name == "wkb":
            raise RuntimeError("first-wkb")
        return original(geometry, name)

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(owner, "__getattribute__", attribute)
        assert not phase1._main_extent_providers_unchanged()
        for query in (_old_extent, phase1._max_clear_aisle_length):
            with pytest.raises(RuntimeError, match="first-bounds"):
                query(site, available, site.entrances[0], 90.0, 0.0)
    assert memo.hits == 0


@pytest.mark.parametrize("owner,field", [(SiteSpec, "boundary"), (StallSpec, "width"), (EntranceSpec, "center")])
def test_model_attribute_override_does_not_read_ahead_of_original_geometry(monkeypatch, owner, field):
    site = _site()
    available = Polygon(site.boundary)
    original = owner.__getattribute__
    calls = []

    def attribute(instance, name):
        if name == field:
            calls.append(field)
        return original(instance, name)

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(owner, "__getattribute__", attribute)
        assert not phase1._main_extent_providers_unchanged()
        expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
        expected_calls = list(calls)
        calls.clear()
        actual = _query(site, available=available)
    assert expected.hex() == actual.hex() and calls == expected_calls and calls
    assert memo.hits == 0


@pytest.mark.parametrize("owner,name", [(phase1.BaseGeometry, "is_empty"), (phase1.BaseGeometry, "has_z")])
def test_affinity_property_getter_code_change_disables_warm_cache(monkeypatch, owner, name):
    site = _site()
    available = Polygon(site.boundary)

    def getter(geometry):
        raise RuntimeError("live affinity property")

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(getattr(owner, name).fget, "__code__", getter.__code__)
        assert not phase1._main_extent_providers_unchanged()
        for query in (_old_extent, phase1._max_clear_aisle_length):
            with pytest.raises(RuntimeError, match="live affinity property"):
                query(site, available, site.entrances[0], 90.0, 0.0)
    assert memo.hits == 0


@pytest.mark.parametrize("owner", [phase1.ShapelyPolygon, phase1.LinearRing,
                                   phase1.MultiPolygon, phase1.GeometryCollection])
def test_in_place_static_constructor_code_change_preserves_first_exception(monkeypatch, owner):
    site = _site()
    available = Polygon(site.boundary)
    original = owner.__new__

    def constructor(kind, *args, **kwargs):
        raise RuntimeError("live static constructor")

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(original, "__code__", constructor.__code__)
        assert owner.__new__ is original
        assert not phase1._main_extent_providers_unchanged()
        if owner is phase1.ShapelyPolygon or owner is phase1.LinearRing:
            for query in (_old_extent, phase1._max_clear_aisle_length):
                with pytest.raises(RuntimeError, match="live static constructor"):
                    query(site, available, site.entrances[0], 90.0, 0.0)
        else:
            # These constructors are conservatively watched for their native
            # geometry carrier classes; a Polygon query does not invoke them.
            expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
            actual = _query(site, available=available)
            assert expected.hex() == actual.hex()
    assert memo.hits == 0


def test_native_lru_wrapped_python_code_is_watched_without_changing_wrapper_identity(monkeypatch):
    site = _site()
    available = Polygon(site.boundary)
    wrapper, function = next((wrapper, function) for wrapper, function in phase1._DEFAULT_MAIN_EXTENT_PROVIDERS.wrappers
                             if type(wrapper) is _lru_cache_wrapper)
    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        constants = tuple(value + " [live message]" if type(value) is str else value
                          for value in function.__code__.co_consts)
        monkeypatch.setattr(function, "__code__", function.__code__.replace(co_consts=constants))
        assert wrapper.__wrapped__ is function
        assert not phase1._main_extent_providers_unchanged()
        expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
        actual = _query(site, available=available)
    assert actual.hex() == expected.hex() and memo.hits == 0


def test_native_lru_metadata_change_never_reads_unknown_callable_attributes(monkeypatch):
    site = _site()
    available = Polygon(site.boundary)
    wrapper, _ = next((wrapper, function) for wrapper, function in phase1._DEFAULT_MAIN_EXTENT_PROVIDERS.wrappers
                     if type(wrapper) is _lru_cache_wrapper)

    class Unknown:
        def __getattribute__(self, name):
            if name == "__class__":
                return Unknown  # pytest inspects this while installing the patch.
            raise AssertionError("unknown callable attributes were read")

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(wrapper, "__wrapped__", Unknown())
        assert not phase1._main_extent_providers_unchanged()
        expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
        actual = _query(site, available=available)
    assert actual.hex() == expected.hex() and memo.hits == 0


def test_native_wrapper_mutable_closure_contents_are_watched():
    site = _site()
    available = Polygon(site.boundary)
    values = [value for cells in phase1._DEFAULT_MAIN_EXTENT_PROVIDERS.closures
              for _, value, _ in cells if type(value) is list]
    assert values
    names = values[0]
    original = names[:]
    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        names.append("extent-closure-probe")
        try:
            assert not phase1._main_extent_providers_unchanged()
            expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
            actual = _query(site, available=available)
        finally:
            names[:] = original
    assert actual.hex() == expected.hex() and memo.hits == 0


def test_numpy_affinity_dispatcher_underlying_code_is_watched(monkeypatch):
    import numpy

    site = _site()
    available = Polygon(site.boundary)
    wrapper = numpy.stack
    function = wrapper.__wrapped__
    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(function, "__code__", function.__code__.replace(co_filename="live_numpy_provider.py"))
        assert numpy.stack is wrapper and wrapper.__wrapped__ is function
        assert not phase1._main_extent_providers_unchanged()
        expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
        actual = _query(site, available=available)
    assert actual.hex() == expected.hex() and memo.hits == 0


def test_global_used_by_nested_wkb_scanner_code_is_watched(monkeypatch):
    site = _site()
    available = Polygon(site.boundary)
    assert "int" not in extent_reuse.__dict__
    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setitem(extent_reuse.__dict__, "int", None)
        assert not phase1._main_extent_providers_unchanged()
        expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
        actual = _query(site, available=available)
    assert actual.hex() == expected.hex() and memo.hits == 0


def test_actual_multipart_base_attribute_override_is_detected(monkeypatch):
    from shapely.geometry.base import BaseMultipartGeometry

    site = _site()
    available = phase1.MultiPolygon([Polygon(site.boundary)])
    original = BaseMultipartGeometry.__getattribute__

    def attribute(geometry, name):
        if name == "wkb":
            raise RuntimeError("cache key must be bypassed")
        return original(geometry, name)

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(BaseMultipartGeometry, "__getattribute__", attribute, raising=False)
        assert not phase1._main_extent_providers_unchanged()
        actual = _query(site, available=available)
        expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
    assert actual.hex() == expected.hex() and memo.hits == 0


def test_custom_role_bool_is_never_called_before_the_original_boundary():
    site = _site()
    available = Polygon(site.boundary)
    events = []

    class Boundary:
        def __float__(self):
            events.append("boundary")
            raise RuntimeError("first boundary")

    class Role:
        def __bool__(self):
            events.append("role bool")
            raise RuntimeError("role bool read early")

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        site.boundary[0] = (Boundary(), 0.0)
        object.__setattr__(site, "main_stall", Role())
        with pytest.raises(RuntimeError, match="first boundary"):
            _query(site, available=available)
    assert events == ["boundary"] and memo.hits == 0


def test_added_native_role_len_keeps_its_original_calls(monkeypatch):
    site = _site()
    object.__setattr__(site, "main_stall", site.stall)
    available = Polygon(site.boundary)
    calls = []

    def length(role):
        calls.append("role len")
        return 1

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(StallSpec, "__len__", length, raising=False)
        assert not phase1._main_extent_providers_unchanged()
        expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
        expected_calls = list(calls)
        calls.clear()
        actual = _query(site, available=available)
    assert actual.hex() == expected.hex() and calls == expected_calls and calls
    assert memo.hits == 0


def test_new_explicit_none_global_shadow_is_distinct_from_an_absent_binding(monkeypatch):
    site = _site()
    available = Polygon(site.boundary)
    assert "max" not in phase1._compute_max_clear_aisle_length.__globals__
    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setitem(phase1._compute_max_clear_aisle_length.__globals__, "max", None)
        assert not phase1._main_extent_providers_unchanged()
        for query in (phase1._compute_max_clear_aisle_length, phase1._max_clear_aisle_length):
            with pytest.raises(TypeError, match="not callable"):
                query(site, available, site.entrances[0], 90.0, 0.0)
    assert memo.hits == 0


def test_new_explicit_none_native_bool_slot_keeps_original_failure(monkeypatch):
    site = _site()
    object.__setattr__(site, "main_stall", site.stall)
    available = Polygon(site.boundary)
    assert "__bool__" not in StallSpec.__dict__
    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(StallSpec, "__bool__", None, raising=False)
        assert not phase1._main_extent_providers_unchanged()
        for query in (phase1._compute_max_clear_aisle_length, phase1._max_clear_aisle_length):
            with pytest.raises(TypeError, match="not callable"):
                query(site, available, site.entrances[0], 90.0, 0.0)
    assert memo.hits == 0


def test_module_class_override_is_refused_before_reading_its_getter(monkeypatch):
    site = _site()
    available = Polygon(site.boundary)
    calls = []

    class LiveModule(ModuleType):
        def __getattribute__(self, name):
            if name == "hypot" or name == "isfinite":
                calls.append(name)
                raise RuntimeError("live module getter")
            return ModuleType.__getattribute__(self, name)

    with _phase1_extent_scope() as memo:
        _query(site, available=available)
        monkeypatch.setattr(phase1.math, "__class__", LiveModule)
        assert not phase1._main_extent_providers_unchanged()
        assert calls == []
        for query in (phase1._compute_max_clear_aisle_length, phase1._max_clear_aisle_length):
            with pytest.raises(RuntimeError, match="live module getter"):
                query(site, available, site.entrances[0], 90.0, 0.0)
    assert calls == ["hypot", "hypot"] and memo.hits == 0


@pytest.mark.parametrize("coordinate", [float("nan"), float("inf"), -float("inf")])
@pytest.mark.parametrize("kind", ["polygon", "collection"])
def test_nonfinite_available_geometry_replays_warning_policy_and_never_caches(coordinate, kind):
    site = _site()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if kind == "polygon":
            available = Polygon([(0, 0), (40, 0), (40, 32), (coordinate, 32), (0, 0)])
        else:
            available = GeometryCollection([Polygon(site.boundary), Point(coordinate, 0.0)])

    def result(query):
        try:
            return "success", query(site, available, site.entrances[0], 90.0, 0.0).hex()
        except Exception as error:
            return type(error).__name__, str(error)

    with _phase1_extent_scope() as memo:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            assert result(phase1._max_clear_aisle_length) == result(_old_extent)
        assert not memo.entries
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            assert result(phase1._max_clear_aisle_length) == result(_old_extent)
    assert memo.hits == memo.misses == 0


@pytest.mark.parametrize("dimension", [2, 3])
@pytest.mark.parametrize("endian", [0, 1])
@pytest.mark.parametrize("flavor", ["extended", "iso"])
def test_finite_native_wkb_scanner_accepts_explicit_dimensions_and_endianness(dimension, endian, flavor):
    import shapely

    geometry = Polygon([(0, 0, 1), (40, 0, 1), (40, 32, 2), (0, 32, 2)])
    data = shapely.to_wkb(geometry, output_dimension=dimension, byte_order=endian, flavor=flavor)
    assert _finite_native_extent_wkb(data)


@pytest.mark.parametrize("data", [b"", b"\x01", b"\x01\xff\xff\xff\xff", b"\x02" + bytes(24),
                                   b"\x01\x03\x00\x00\x00\xff\xff\xff\x7f", bytes(65537)],
                         ids=["empty", "header-only", "unknown-type", "bad-endian", "oversized-ring-count", "oversized"])
def test_unknown_truncated_or_oversized_wkb_is_not_reusable(data):
    assert not _finite_native_extent_wkb(data)


def test_post_compute_input_mutation_cannot_publish_result_under_new_inputs():
    site = _site()
    available = Polygon(site.boundary)
    previous = sys.getprofile()
    changed = False

    def observe(frame, event, value):
        nonlocal changed
        if not changed and event == "return" and frame.f_code is phase1._compute_max_clear_aisle_length.__code__:
            changed = True
            site.boundary[2] = (40.0, 33.0)

    with _phase1_extent_scope() as memo:
        sys.setprofile(observe)
        try:
            _query(site, available=available)
        finally:
            sys.setprofile(previous)
        assert changed and not memo.entries
        actual = _query(site, available=available)
        expected = _old_extent(site, available, site.entrances[0], 90.0, 0.0)
    assert actual.hex() == expected.hex() and memo.hits == 0


def test_scope_is_lazy_bounded_nested_and_restored_after_failure():
    assert _phase1_extent_memo.get() is None
    site = _site()
    with _phase1_extent_scope() as outer:
        assert not outer.entries
        _query(site)
        with pytest.raises(RuntimeError, match="nested failure"):
            with _phase1_extent_scope() as inner:
                assert inner is not outer and not inner.entries
                _query(site)
                raise RuntimeError("nested failure")
        assert _phase1_extent_memo.get() is outer
        _query(site)
        assert outer.hits == 1 and inner.hits == 0
    assert _phase1_extent_memo.get() is None
    memo = _Phase1ExtentMemo(max_entries=2)
    for value in range(3):
        memo.resolve(lambda: (value,), lambda: True, lambda: float(value))
    assert list(memo.entries) == [(1,), (2,)] and memo.evictions == 1


def test_disabled_memo_never_reads_providers_or_input_keys():
    memo = _Phase1ExtentMemo(enabled=False)
    calls = []

    def forbidden():
        raise AssertionError("disabled memo inspected an input/provider")

    assert memo.resolve(forbidden, forbidden, lambda: calls.append("original") or 1.0) == 1.0
    assert calls == ["original"] and not memo.entries and memo.hits == memo.misses == 0


def _catalog_site(count):
    site = _site()
    specs = tuple(replace(site.stall, id=f"type-{index}", width=2.5 - index * 0.1) for index in range(count))
    return replace(site, stall=specs[0], stall_candidates=specs)


@pytest.mark.parametrize("count", [1, 2, 3, 4])
@pytest.mark.parametrize("entrypoint", [generator.generate_layout_legacy, generator.collect_layout_candidate_contexts])
@pytest.mark.parametrize("container", [tuple, list])
def test_public_generation_admits_only_four_native_types_at_original_enumeration(count, entrypoint, container):
    site = _catalog_site(count)
    site = replace(site, stall_candidates=container(site.stall_candidates))
    previous = sys.getprofile()
    calls, memos, callbacks = [], [], []
    compute_code = phase1._compute_max_clear_aisle_length.__code__
    finalize_code = generator._finalize_candidate.__code__

    def observe(frame, event, value):
        if event == "call" and frame.f_code is compute_code:
            memo = _phase1_extent_memo.get()
            calls.append(memo.enabled)
            if not any(existing is memo for existing in memos):
                memos.append(memo)
        elif event == "call" and frame.f_code is finalize_code:
            assigned = frame.f_locals["layout"].site
            callbacks.append((assigned.main_stall.id, assigned.branch_stall.id))

    sys.setprofile(observe)
    try:
        result = entrypoint(site)
    finally:
        sys.setprofile(previous)
    expected = [(main.id, branch.id) for main, branch in product(site.stall_candidates, repeat=2)]
    assert callbacks == [pair for pair in expected for _ in range(2)]
    assert len(memos) == 1
    memo = memos[0]
    if count < 4:
        assert calls == [False] * (2 * count * count)
        assert not memo.entries and memo.hits == memo.misses == 0
    else:
        assert calls == [True] * (2 * count)
        assert memo.misses == 2 * count and memo.hits == 2 * count * count - 2 * count
    if entrypoint is generator.generate_layout_legacy:
        assert [(row["main_stall_type_id"], row["branch_stall_type_id"])
                for row in result.stall_assignment_attempts] == expected
    else:
        assert len(result) == 2 * count * count


def test_four_type_public_generation_matches_uncached_geometry_ranking_and_attempts(monkeypatch):
    monkeypatch.setattr(time, "perf_counter", lambda: 0.0)
    result = generator.generate_layout_legacy(_catalog_site(4))
    with monkeypatch.context() as context:
        context.setattr(phase1, "_main_extent_providers_unchanged", lambda: False)
        original = generator.generate_layout_legacy(_catalog_site(4))
    assert asdict(result) == asdict(original)


@pytest.mark.parametrize("entrypoint", [generator.generate_layout_legacy, generator.collect_layout_candidate_contexts])
def test_public_disabled_scope_does_not_inspect_site_ahead_of_original_candidate_read(monkeypatch, entrypoint):
    site = _catalog_site(4)
    original = SiteSpec.__getattribute__

    def attribute(instance, name):
        if name == "stall_candidates":
            raise RuntimeError("original candidate read first")
        if name == "boundary":
            raise RuntimeError("geometry read early")
        return original(instance, name)

    monkeypatch.setattr(SiteSpec, "__getattribute__", attribute)
    with pytest.raises(RuntimeError, match="original candidate read first"):
        entrypoint(site)
    assert _phase1_extent_memo.get() is None


def test_custom_candidate_container_keeps_original_bool_length_and_iteration_events():
    site = _catalog_site(4)
    values = site.stall_candidates
    events = []

    class Candidates:
        def __bool__(self):
            events.append("bool")
            return True

        def __len__(self):
            events.append("len")
            return len(values)

        def __iter__(self):
            events.append("iter")
            return iter(values)

    object.__setattr__(site, "stall_candidates", Candidates())
    original_candidates = generator._candidate_stalls(site)
    expected = list(product(original_candidates, original_candidates))
    original_events = events[:]
    events.clear()
    with _phase1_extent_scope(enabled=False) as memo:
        actual = list(generator._iter_candidate_stall_assignments(site))
    assert actual == expected and events == original_events
    assert not memo.enabled and not memo.entries


@pytest.mark.parametrize("name", ["type", "all", "list", "tuple"])
def test_admission_does_not_call_new_generator_namespace_bindings(monkeypatch, name):
    site = _catalog_site(4)
    expected = list(product(site.stall_candidates, site.stall_candidates))

    def forbidden(*args, **kwargs):
        raise AssertionError("admission called a new generator namespace binding")

    monkeypatch.setattr(generator, name, forbidden, raising=False)
    with _phase1_extent_scope(enabled=False) as memo:
        actual = list(generator._iter_candidate_stall_assignments(site))
    assert actual == expected and memo.enabled


@pytest.mark.parametrize("module_kind", ["none", "unknown", "str_subclass"])
def test_import_with_custom_provider_module_metadata_keeps_original_queries_and_generation(module_kind):
    _assert_provider_metadata_import_keeps_queries_and_generation(module_kind)


def test_import_with_custom_provider_function_dict_keeps_original_queries_and_generation():
    _assert_provider_metadata_import_keeps_queries_and_generation("function_dict")


def _assert_provider_metadata_import_keeps_queries_and_generation(module_kind):
    # A subprocess is necessary: replace the actual Shapely provider metadata
    # before Phase 1 creates its default snapshot, with no prior module state.
    script = r'''
import json
import sys
import time
sys.path.insert(0, sys.argv[1])
import shapely

events = []
class UnknownModule:
    def __getattribute__(self, name):
        events.append(name)
        raise AssertionError("unknown module metadata was read")
class ModuleText(str):
    def startswith(self, *args, **kwargs):
        events.append("startswith")
        raise AssertionError("str subclass module metadata was called")
class FunctionDictionary(dict):
    def get(self, *args, **kwargs):
        events.append("dict.get")
        raise AssertionError("function metadata dictionary method was called")

mode = sys.argv[2]
metadata = None if mode == "none" else UnknownModule() if mode == "unknown" else ModuleText("shapely.measurement")
provider = shapely.bounds
original_module = provider.__module__
original_dictionary = provider.__dict__
original_clock = time.perf_counter
try:
    healthy = mode == "function_dict"
    if healthy:
        provider.__dict__ = FunctionDictionary(original_dictionary)
    else:
        provider.__module__ = metadata
    from dataclasses import asdict
    from shapely.geometry import Polygon
    from openparkcad import generator, phase1_candidates as phase1
    from openparkcad.models import AisleClassSpec, EntranceSpec, SiteSpec, StallSpec
    from openparkcad.phase1_extent_reuse import _phase1_extent_memo, _phase1_extent_scope
    assert events == []
    assert phase1._main_extent_providers_unchanged() is healthy
    specs = tuple(StallSpec(id=f"type-{index}", width=2.5-index*.1, length=5.0, allowed_angles=(90.0,))
                  for index in range(4))
    site = SiteSpec("metadata", [(0, 0), (40, 0), (40, 32), (0, 32)],
                    stall=specs[0], stall_candidates=specs, margin=0.0,
                    entrances=[EntranceSpec("entry", "shared", (20.0, 0.0), 8.0, 90.0)],
                    aisle_classes=[AisleClassSpec("wide", 6.0)], fixed_aisle_class="wide",
                    optimization={"heading_deltas_degrees": [0.0, 2.0], "entrance_offsets": [0.0],
                                  "main_aisle_lateral_offsets": [0.0], "enable_branches": False,
                                  "enable_main_aisle_dogleg": False, "enable_dual_entrance": False,
                                  "enable_connectors": False, "enable_t_end_caps": False})
    available, entrance = Polygon(site.boundary), site.entrances[0]
    arguments = (site, available, entrance, 90.0, 0.0)
    original = phase1._compute_max_clear_aisle_length(*arguments)
    with _phase1_extent_scope() as memo:
        actual = [phase1._max_clear_aisle_length(*arguments) for _ in range(2)]
    assert all(value.hex() == original.hex() for value in actual)
    if healthy:
        assert memo.hits == memo.misses == 1 and len(memo.entries) == 1
    else:
        assert memo.hits == memo.misses == 0 and not memo.entries
    time.perf_counter = lambda: 0.0
    code = phase1._compute_max_clear_aisle_length.__code__
    bodies, public_memos = [], []
    def observe(frame, event, value):
        if event == "call" and frame.f_code is code:
            bodies.append(1)
            memo = _phase1_extent_memo.get()
            if not any(existing is memo for existing in public_memos):
                public_memos.append(memo)
    original_profile = sys.getprofile()
    sys.setprofile(observe)
    try:
        result = generator.generate_layout_legacy(site)
    finally:
        sys.setprofile(original_profile)
    body_count = 8 if healthy else 32
    assert len(bodies) == body_count and len(public_memos) == 1
    assert public_memos[0].enabled
    if healthy:
        assert public_memos[0].hits == 24 and public_memos[0].misses == 8
    else:
        assert public_memos[0].hits == public_memos[0].misses == 0 and not public_memos[0].entries
    original_guard = phase1._main_extent_providers_unchanged
    try:
        phase1._main_extent_providers_unchanged = lambda: False
        uncached = generator.generate_layout_legacy(site)
    finally:
        phase1._main_extent_providers_unchanged = original_guard
    assert asdict(result) == asdict(uncached)
    assert events == []
    print(json.dumps({"module_kind": mode, "body_count": len(bodies), "events": events, "guard": healthy}))
finally:
    provider.__module__ = original_module
    provider.__dict__ = original_dictionary
    time.perf_counter = original_clock
'''
    result = subprocess.run(
        [sys.executable, "-I", "-c", script, str(Path(__file__).resolve().parents[1]), module_kind],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    healthy = module_kind == "function_dict"
    assert json.loads(result.stdout) == {"module_kind": module_kind, "body_count": 8 if healthy else 32,
                                        "events": [], "guard": healthy}


def test_threads_and_separate_generations_have_independent_memos():
    def run():
        with _phase1_extent_scope() as memo:
            _query(_site())
            _query(_site())
            return memo, memo.hits, memo.misses
    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = list(executor.map(lambda _: run(), range(2)))
    assert first[0] is not second[0]
    assert first[1:] == second[1:] == (1, 1)


def test_production_generation_preserves_all_callbacks_and_candidate_payloads(monkeypatch):
    def run(reuse):
        events, candidates = [], []

        def finalize(layout):
            events.append(("finalize", layout.site.main_stall.id, layout.site.branch_stall.id))
            return layout

        def valid(layout):
            events.append(("valid", layout.site.main_stall.id, layout.site.branch_stall.id))
            return True

        def score(layout):
            events.append(("score", layout.site.main_stall.id, layout.site.branch_stall.id))
            return float(layout.stall_count)

        with monkeypatch.context() as context:
            if not reuse:
                context.setattr(phase1, "_main_extent_providers_unchanged", lambda: False)
            with _phase1_extent_scope() as memo:
                for main, branch in product(_site().stall_candidates, repeat=2):
                    assigned = generator._site_with_stall_assignment(_site(), main, branch)
                    candidates.extend(asdict(candidate) for candidate in
                                      phase1.stream_phase1_candidates(assigned, finalize, valid, score))
        return candidates, events, memo

    cached, cached_events, memo = run(True)
    original, original_events, _ = run(False)
    assert cached == original and cached_events == original_events
    assert len(cached) == 8 and memo.misses == 4 and memo.hits == 4
