"""Only successful pure geometry is reused; acceptance and metadata stay fresh."""
from dataclasses import replace
import inspect
import math
import threading

import pytest
import shapely
from shapely.geometry import LinearRing, Polygon
from shapely.geometry.base import BaseGeometry

import openparkcad.site_constraints as constraints
from openparkcad.constraint_geometry_cache import (
    _ConstraintGeometryMemo, _constraint_geometry_memo, _constraint_geometry_scope,
)
from openparkcad.models import LayoutResult, ParkingStall, SiteSpec


def square(x=0, y=0, size=20):
    return [(x, y), (x + size, y), (x + size, y + size), (x, y + size)]


@pytest.mark.parametrize("raw", [
    square(size=2), {"type": "polygon", "points": square(size=2)},
    {"type": "circle", "center": [1, 2], "radius": 1},
    {"type": "rectangle", "origin": [1, 2], "width": 2, "height": 3, "rotation_degrees": 37},
    {"type": "polyline_buffer", "points": [[0, 0], [3, 1], [4, 4]], "width": 2},
])
def test_native_shapes_preserve_exact_wkb_and_reuse_with_different_labels(raw):
    expected = constraints._declared_geometry(raw, "original")
    with _constraint_geometry_scope() as memo:
        first = constraints._declared_geometry(raw, "first")
        second = constraints._declared_geometry(raw, "second")
        assert first is second
        assert first.wkb == expected.wkb
        assert memo.hits >= 1
    assert constraints._declared_geometry(raw, "outside") is not first


def test_in_place_geometry_clearance_and_boundary_changes_are_fresh():
    declaration = {"id": "reserved", "geometry": {"type": "rectangle", "origin": [5, 5],
                   "width": 1, "height": 1}, "clearance": 0.5, "affects": ["stall"]}
    site = SiteSpec(name="changes", boundary=square(), margin=0, site_features=[declaration])
    with _constraint_geometry_scope():
        first = constraints.declared_constraint_geometries(site)[0]
        declaration["geometry"]["origin"][0] = 7
        moved = constraints.declared_constraint_geometries(site)[0]
        assert moved.base_geometry.wkb != first.base_geometry.wkb
        declaration["clearance"] = 1
        expanded = constraints.declared_constraint_geometries(site)[0]
        assert expanded.base_geometry is moved.base_geometry
        assert expanded.exclusion_geometry.wkb != moved.exclusion_geometry.wkb
        original = constraints.site_usable_area(site)
        site.boundary[1] = (25, 0)
        assert constraints.site_usable_area(site).wkb != original.wkb
        assert constraints.site_usable_area(replace(site, margin=1)).wkb != original.wkb


def test_metadata_authority_scope_and_required_flags_are_rebuilt():
    row = {"id": "feature", "geometry": {"type": "rectangle", "origin": [5, 5],
           "width": 1, "height": 1}, "affects": ["stall"]}
    route = {"id": "walk", "geometry": {"type": "polyline_buffer", "points": [[2, 0], [2, 20]],
             "width": 1}, "required": False, "affects": ["stall"]}
    site = SiteSpec(name="metadata", boundary=square(), margin=0, site_features=[row],
                    pedestrian_and_emergency={"pedestrian_routes": [route]})
    with _constraint_geometry_scope():
        first = constraints.declared_constraint_geometries(site, include_advisory=True)
        row.update(id="renamed", authority="jurisdictional", priority="hard", affects=["swept_path"])
        route["required"] = True
        second = constraints.declared_constraint_geometries(site, include_advisory=True)
        assert second[0] is not first[0]
        assert second[0].base_geometry is first[0].base_geometry
        assert second[0].id == "renamed"
        assert second[0].authority == "jurisdictional"
        assert second[0].purposes == frozenset({"swept_path"})
        assert second[1].required and not first[1].required
        row["authority"] = "advisory"
        assert "renamed" not in {item.id for item in constraints.declared_constraint_geometries(site)}
        row["enabled"] = False
        assert "renamed" not in {item.id for item in constraints.declared_constraint_geometries(site, include_advisory=True)}


def test_collision_and_quota_decisions_are_not_cached():
    row = {"id": "feature", "geometry": {"type": "rectangle", "origin": [5, 5],
           "width": 1, "height": 1}, "affects": ["stall"]}
    site = SiteSpec(name="decisions", boundary=square(), margin=0, site_features=[row])
    layout = LayoutResult(site, [ParkingStall("S", square(10, 10, 2), 0)], [])
    with _constraint_geometry_scope():
        first = constraints.validate_site_constraints(layout)
        assert first["conflicts"]["stalls"] == []
        layout.stalls[0].polygon[:] = square(5, 5, 2)
        second = constraints.validate_site_constraints(layout)
        assert second["conflicts"]["stalls"][0]["constraint_id"] == "feature"
        site.parking_quotas["accessible_min"] = 1
        assert not constraints.validate_parking_quotas(layout)["valid"]


def test_invalid_mutation_keeps_original_label_and_exception_priority():
    raw = {"type": "rectangle", "origin": [1, 2], "width": 2, "height": 3}
    with _constraint_geometry_scope():
        constraints._declared_geometry(raw, "warm")
        raw["width"] = -1
        with pytest.raises(ValueError, match=r"current.width must be positive"):
            constraints._declared_geometry(raw, "current")
        with pytest.raises(ValueError, match=r"later.width must be positive"):
            constraints._declared_geometry(raw, "later")


def test_custom_scalar_effects_and_conversion_errors_remain_on_original_path():
    calls = []

    class Scalar:
        def __float__(self):
            calls.append("converted")
            return 2.0

    raw = {"type": "rectangle", "origin": [1, 2], "width": Scalar(), "height": 3}
    with _constraint_geometry_scope() as memo:
        first = constraints._declared_geometry(raw, "first")
        second = constraints._declared_geometry(raw, "second")
        assert first.wkb == second.wkb
        assert calls == ["converted", "converted"]
        assert memo.hits == 0


@pytest.mark.parametrize("module,name", [(constraints, "_point"), (constraints, "_positive_float"),
    (constraints, "ShapelyPolygon"), (constraints, "_build_declared_geometry"),
    (shapely, "polygons"), (shapely.affinity, "rotate"), (shapely.affinity, "translate")])
def test_provider_replacement_after_warmup_follows_original_calls(monkeypatch, module, name):
    raw = {"type": "rectangle", "origin": [1, 2], "width": 2, "height": 3}
    original = getattr(module, name)
    calls = []

    def wrapped(*args, **kwargs):
        calls.append(name)
        return original(*args, **kwargs)

    with _constraint_geometry_scope() as memo:
        constraints._declared_geometry(raw, "warm")
        hits = memo.hits
        monkeypatch.setattr(module, name, wrapped)
        actual = constraints._declared_geometry(raw, "changed")
        assert not constraints._constraint_providers_unchanged()
        assert memo.hits == hits
        expected = constraints._build_declared_geometry(raw, "changed")
        assert actual.wkb == expected.wkb
        # Some changed providers are not used by this geometry type. Others
        # retain all original calls; no skipped-provider assumption is needed.
        if name in ("_point", "_positive_float", "_build_declared_geometry", "rotate", "translate"):
            assert calls


def test_same_function_code_mutation_after_warmup_is_detected():
    raw = {"type": "circle", "center": [1, 2], "radius": 1}
    original = constraints._positive_float.__code__

    def changed(raw, label):
        raise ValueError("changed provider")

    try:
        with _constraint_geometry_scope():
            constraints._declared_geometry(raw, "warm")
            constraints._positive_float.__code__ = changed.__code__
            with pytest.raises(ValueError, match="changed provider"):
                constraints._declared_geometry(raw, "current")
    finally:
        constraints._positive_float.__code__ = original


@pytest.mark.parametrize("module,name", [(BaseGeometry, "buffer"), (Polygon, "buffer"), (shapely, "buffer")])
def test_buffer_provider_replacement_after_warmup_is_not_skipped(monkeypatch, module, name):
    geometry = Polygon(square(size=2))
    original = getattr(module, name)
    calls = []

    def wrapped(*args, **kwargs):
        calls.append(name)
        return original(*args, **kwargs)

    with _constraint_geometry_scope() as memo:
        constraints._constraint_buffer(geometry, 1, join_style="mitre")
        monkeypatch.setattr(module, name, wrapped)
        actual = constraints._constraint_buffer(geometry, 1, join_style="mitre")
        assert memo.hits == 0 and calls
        assert actual.wkb == geometry.buffer(1, join_style="mitre").wkb


def test_buffer_identity_distance_bits_and_options_remain_distinct():
    memo = _ConstraintGeometryMemo()
    first = Polygon(square(size=2))
    equal = Polygon(square(size=2))
    positive = memo.buffer(first, 0.0, {}, lambda: first.buffer(0.0))
    assert memo.buffer(first, 0.0, {}, lambda: None) is positive
    negative = memo.buffer(first, -0.0, {}, lambda: first.buffer(-0.0))
    other = memo.buffer(equal, 0.0, {}, lambda: equal.buffer(0.0))
    assert negative is not positive and other is not positive
    assert memo.hits == 1
    assert any(entry[0] is first for entry in memo.entries.values())


def test_buffer_positional_default_changes_after_warmup_are_fresh(monkeypatch):
    geometry = Polygon(square(size=2))
    with _constraint_geometry_scope():
        first = constraints._constraint_buffer(geometry, 1)
        provider = inspect.unwrap(BaseGeometry.buffer)
        defaults = provider.__defaults__
        monkeypatch.setattr(provider, "__defaults__", (1, *defaults[1:]))
        expected = geometry.buffer(1)
        actual = constraints._constraint_buffer(geometry, 1)
        assert first.wkb != expected.wkb
        assert actual.wkb == expected.wkb


@pytest.mark.parametrize("owner", [BaseGeometry, Polygon])
def test_area_property_override_after_warmup_preserves_validation_error(monkeypatch, owner):
    with _constraint_geometry_scope():
        constraints._valid_polygon(square(size=2), "warm")
        monkeypatch.setattr(owner, "area", property(lambda self: 0))
        with pytest.raises(ValueError, match="current must have positive area"):
            constraints._valid_polygon(square(size=2), "current")


def test_in_place_property_getter_code_change_is_detected():
    original = BaseGeometry.area.fget.__code__

    def zero(self):
        return 0

    try:
        with _constraint_geometry_scope():
            constraints._valid_polygon(square(size=2), "warm")
            BaseGeometry.area.fget.__code__ = zero.__code__
            with pytest.raises(ValueError, match="current must have positive area"):
                constraints._valid_polygon(square(size=2), "current")
    finally:
        BaseGeometry.area.fget.__code__ = original


@pytest.mark.parametrize("location", ["creation", "ring_constructor", "polygon_ring_binding"])
def test_polygon_ring_construction_changes_after_warmup_are_not_skipped(monkeypatch, location):
    def changed(*args, **kwargs):
        raise RuntimeError("changed ring construction")

    with _constraint_geometry_scope():
        constraints._valid_polygon(square(size=2), "warm")
        if location == "creation":
            monkeypatch.setattr(shapely, "linearrings", changed)
        elif location == "ring_constructor":
            monkeypatch.setattr(LinearRing, "__new__", changed)
        else:
            monkeypatch.setitem(Polygon.__new__.__globals__, "LinearRing", changed)
        with pytest.raises(RuntimeError, match="changed ring construction"):
            constraints._valid_polygon(square(size=2), "current")


def test_capacity_bounds_lru_and_oversized_shapes_fall_back():
    memo = _ConstraintGeometryMemo(max_entries=2)
    for width in (1, 2, 3):
        raw = {"width": width}
        memo.shape("polygon", raw, "shape", lambda: Polygon(square(size=width)))
    assert len(memo.entries) == 2 and memo.evictions == 1
    large = Polygon([(math.cos(i * 2 * math.pi / 600), math.sin(i * 2 * math.pi / 600)) for i in range(600)])
    for _ in range(2):
        assert memo.shape("large", [], "shape", lambda: large) is large
    assert len(memo.entries) == 2
    assert memo.hits == 0


def test_scope_nested_exception_reset_and_thread_isolation():
    assert _constraint_geometry_memo.get() is None
    seen = []
    with pytest.raises(RuntimeError, match="leave scope"):
        with _constraint_geometry_scope() as outer:
            with _constraint_geometry_scope() as inner:
                assert inner is outer

            def in_thread():
                with _constraint_geometry_scope() as separate:
                    seen.append(separate)

            worker = threading.Thread(target=in_thread)
            worker.start()
            worker.join(timeout=5)
            assert not worker.is_alive() and seen[0] is not outer
            raise RuntimeError("leave scope")
    assert _constraint_geometry_memo.get() is None
    with _constraint_geometry_scope() as fresh:
        assert fresh is not outer
