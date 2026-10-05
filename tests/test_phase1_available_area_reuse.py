"""Stream-local pure area reuse preserves callbacks, mutations and old hooks."""

from contextlib import contextmanager
from dataclasses import asdict, replace
from itertools import product
import sys

import pytest

from openparkcad import layout_geometry, phase1_candidates as phase1, site_constraints
from openparkcad.models import AisleClassSpec, EntranceSpec, LayoutResult, SiteAreaSpec, SiteSpec, StallSpec


def _site(*, branches=False, enumeration=False):
    entrance = EntranceSpec("main", "shared", (30, 0), 8.0, 90.0)
    return SiteSpec(
        name="stream-area", boundary=[(0, 0), (60, 0), (60, 40), (0, 40)],
        obstacles=[[(1, 34), (3, 34), (3, 37), (1, 37)]], margin=0.0,
        stall=StallSpec(width=2.5, length=5.0, allowed_angles=(90.0,)),
        entrances=[entrance, replace(entrance, id="second")] if enumeration else [entrance],
        aisle_classes=[AisleClassSpec("wide", 6.0, capacity="two_vehicle", directionality="two_way")],
        fixed_aisle_class="wide",
        optimization={"heading_deltas_degrees": [0, 2] if enumeration else [0, 2, 4],
            "entrance_offsets": [-0.5, 0.5] if enumeration else [0],
            "main_aisle_lateral_offsets": [-1, 1] if enumeration else [0],
            "enable_branches": branches, "enable_connectors": False, "max_branches": 1,
            "branch_start_positions": [20.0], "branch_sides": ["left"],
            "enable_main_aisle_dogleg": False, "enable_dual_entrance": False,
            "enable_t_end_caps": False, "auto_lateral_offsets_for_obstacles": False},
    )


@contextmanager
def _area_requests():
    code = layout_geometry.available_area.__code__
    requests, outputs = [], []
    previous = sys.getprofile()

    def profile(frame, event, value):
        if frame.f_code is code:
            if event == "call":
                requests.append(frame.f_back.f_code.co_name)
            elif event == "return" and value is not None:
                outputs.append(value.wkb)

    sys.setprofile(profile)
    try:
        yield requests, outputs
    finally:
        sys.setprofile(previous)


def _run(site, monkeypatch, *, cached=True, callback_mutation=None, callback="finalize", yield_mutation=None):
    events, changed = [], False

    def visit(name, layout):
        nonlocal changed
        events.append(name)
        if not changed and name == callback and callback_mutation is not None:
            changed = True
            callback_mutation(site)

    def finalize(layout):
        visit("finalize", layout)
        return layout

    def valid(layout):
        visit("valid", layout)
        return True

    def score(layout):
        visit("score", layout)
        return float(layout.stall_count)

    with monkeypatch.context() as context:
        if not cached:
            context.setattr(phase1._Phase1AvailableAreaMemo, "resolve", lambda self, assigned: phase1.available_area(assigned))
        with _area_requests() as (requests, outputs):
            payloads = []
            for index, candidate in enumerate(phase1.stream_phase1_candidates(site, finalize, valid, score)):
                payloads.append(asdict(candidate))
                if index == 0 and yield_mutation is not None:
                    yield_mutation(site)
    return payloads, requests, outputs, events


def test_stream_reuses_one_area_lazily_without_changing_candidate_order_or_payloads(monkeypatch):
    site = _site(enumeration=True)
    with _area_requests() as (requests, outputs):
        stream = phase1.stream_phase1_candidates(site, lambda layout: layout, lambda layout: True,
                                                lambda layout: float(layout.stall_count))
        assert requests == outputs == []
        first = next(stream)
        assert len(requests) == 1
        candidates = [first, *stream]
    assert len(requests) == 1
    expected = list(product(["main", "second"], [0.0, 2.0], [-0.5, 0.5], [-1.0, 1.0]))
    assert [(row.entrance_id, row.heading_delta_degrees, row.entrance_offset, row.aisle_lateral_offset)
            for row in candidates] == expected
    cached, cached_requests, _, cached_events = _run(_site(enumeration=True), monkeypatch)
    original, original_requests, _, original_events = _run(_site(enumeration=True), monkeypatch, cached=False)
    assert cached == original
    assert cached_events == original_events
    assert len(cached_requests) == 1 and len(original_requests) == 16


def _mutate(site, field):
    if field == "boundary":
        site.boundary[1:3] = [(61, 0), (61, 40)]
    elif field == "margin":
        object.__setattr__(site, "margin", 0.1)
    elif field == "obstacles":
        site.obstacles.append([(56, 34), (58, 34), (58, 37), (56, 37)])
    elif field == "setback":
        site.constraints["setbacks"] = {"obstacle": 0.2}
    elif field == "feature":
        site.site_features.append({"id": "extra", "affects": ["stall"], "geometry": {
            "type": "rectangle", "origin": [54, 35], "width": 2, "height": 2}})
    elif field == "areas":
        object.__setattr__(site, "reserved_areas", (SiteAreaSpec("extra", "reserve", {
            "type": "circle", "center": [55, 35], "radius": 1.0}),))
    elif field == "route":
        site.pedestrian_and_emergency["accessible_routes"] = [{"id": "route", "affects": ["stall"],
            "geometry": {"type": "rectangle", "origin": [54, 35], "width": 2, "height": 2}}]
    elif field == "quota":
        site.parking_quotas["accessible_min"] = 1


@pytest.mark.parametrize("callback", ["finalize", "valid", "score"])
@pytest.mark.parametrize("field", ["boundary", "margin", "obstacles", "setback", "feature", "areas", "route", "quota"])
def test_each_callback_mutation_invalidates_area_and_preserves_all_results(monkeypatch, callback, field):
    def mutate(site):
        _mutate(site, field)
    cached = _run(_site(branches=True), monkeypatch, callback_mutation=mutate, callback=callback)
    original = _run(_site(branches=True), monkeypatch, cached=False, callback_mutation=mutate, callback=callback)
    assert callback in cached[3]
    assert cached[0] == original[0] and cached[3] == original[3]
    assert len(cached[1]) == 2 and len(original[1]) == 3


def test_mutation_between_yields_and_separate_streams_do_not_reuse_old_area(monkeypatch):
    def mutate(site):
        _mutate(site, "obstacles")
    cached = _run(_site(), monkeypatch, yield_mutation=mutate)
    original = _run(_site(), monkeypatch, cached=False, yield_mutation=mutate)
    assert cached[0] == original[0] and cached[3] == original[3]
    assert len(cached[1]) == 2 and cached[2][0] != cached[2][1]
    site = _site()
    for _ in range(2):
        assert len(_run(site, monkeypatch)[1]) == 1


def test_old_generate_provider_keeps_its_exact_signature_and_all_calls(monkeypatch):
    site = _site(enumeration=True)
    calls = []

    def provider(assigned, entrance, heading, delta, offset, finalize, valid, score,
                 aisle_lateral_offset=0.0, context_sink=None):
        calls.append((entrance.id, delta, offset, aisle_lateral_offset))
        return LayoutResult(assigned, []), []

    monkeypatch.setattr(phase1, "_generate_for_entrance", provider)
    result = list(phase1.stream_phase1_candidates(site, None, None, None))
    assert len(result) == 16
    assert calls == list(product(["main", "second"], [0.0, 2.0], [-0.5, 0.5], [-1.0, 1.0]))


def test_in_place_generate_code_replacement_keeps_the_old_signature(monkeypatch):
    def provider(assigned, entrance, heading, delta, offset, finalize, valid, score,
                 aisle_lateral_offset=0.0, context_sink=None):
        return LayoutResult(assigned, []), [{"entrance": entrance.id, "offset": offset}]

    monkeypatch.setattr(phase1._generate_for_entrance, "__code__", provider.__code__)
    rows = list(phase1.stream_phase1_candidates(_site(enumeration=True), None, None, None))
    assert len(rows) == 16
    assert [row.branch_candidates for row in rows] == [
        [{"entrance": entrance, "offset": offset}]
        for entrance, _, offset, _ in product(["main", "second"], [0.0, 2.0], [-0.5, 0.5], [-1.0, 1.0])
    ]


@pytest.mark.parametrize("owner", [phase1.BaseGeometry, phase1.ShapelyPolygon,
                                  phase1.MultiPolygon, phase1.GeometryCollection])
@pytest.mark.parametrize("name", ["buffer", "difference", "area", "is_empty", "is_valid"])
def test_warm_native_class_override_replays_the_original_operation(monkeypatch, owner, name):
    site = _site()
    memo = phase1._Phase1AvailableAreaMemo()
    memo.resolve(site)
    original = getattr(owner, name)
    calls = []

    if isinstance(original, property):
        def getter(geometry):
            calls.append(name)
            return original.__get__(geometry, type(geometry))

        replacement = property(getter)
    else:
        def method(geometry, *args, **kwargs):
            calls.append(name)
            return original(geometry, *args, **kwargs)

        replacement = method
    monkeypatch.setattr(owner, name, replacement, raising=False)
    assert not phase1._available_area_providers_unchanged()
    expected = phase1.available_area(site)
    expected_calls = list(calls)
    calls.clear()
    actual = memo.resolve(site)
    assert actual.wkb == expected.wkb
    assert calls == expected_calls
    assert memo.key is memo.geometry is None


def test_warm_property_getter_code_replacement_does_not_return_cached_geometry(monkeypatch):
    site = _site()
    memo = phase1._Phase1AvailableAreaMemo()
    memo.resolve(site)

    def replacement(geometry):
        raise ValueError("live validity provider")

    monkeypatch.setattr(phase1.BaseGeometry.is_valid.fget, "__code__", replacement.__code__)
    assert not phase1._available_area_providers_unchanged()
    for query in (phase1.available_area, memo.resolve):
        with pytest.raises(ValueError, match="live validity provider"):
            query(site)


@pytest.mark.parametrize("owner", [site_constraints.SiteAreaSpec, site_constraints.ConstraintGeometry])
def test_warm_declaration_constructor_replacement_keeps_each_original_call(monkeypatch, owner):
    site = _site()
    memo = phase1._Phase1AvailableAreaMemo()
    memo.resolve(site)
    original = owner.__init__
    calls = []

    def provider(instance, *args, **kwargs):
        calls.append(1)
        return original(instance, *args, **kwargs)

    monkeypatch.setattr(owner, "__init__", provider)
    expected = phase1.available_area(site)
    expected_calls = list(calls)
    calls.clear()
    actual = memo.resolve(site)
    assert actual.wkb == expected.wkb
    assert calls == expected_calls and calls
    assert memo.key is memo.geometry is None


@pytest.mark.parametrize("owner, name", [(phase1, "available_area"), (layout_geometry, "site_usable_area"),
                                       (site_constraints, "declared_constraint_geometries"),
                                       (site_constraints, "_valid_polygon")])
def test_patched_actual_provider_keeps_each_original_call(monkeypatch, owner, name):
    original = getattr(owner, name)
    calls = []

    def provider(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(owner, name, provider)
    cached = _run(_site(), monkeypatch)
    cached_calls = len(calls)
    calls.clear()
    uncached = _run(_site(), monkeypatch, cached=False)
    assert cached[0] == uncached[0] and cached[3] == uncached[3]
    assert cached_calls == len(calls) and cached_calls > 0
    assert len(cached[1]) == len(uncached[1]) == 3


def test_provider_replaced_between_yields_does_not_use_warm_area(monkeypatch):
    site = _site()
    original = phase1.available_area
    calls = []

    def provider(assigned):
        calls.append(1)
        return original(assigned)

    stream = phase1.stream_phase1_candidates(site, lambda layout: layout, lambda layout: True, lambda layout: 0.0)
    next(stream)
    monkeypatch.setattr(phase1, "available_area", provider)
    assert len(list(stream)) == 2
    assert len(calls) == 2


def test_direct_builder_and_unsupported_candidates_preserve_lazy_area_behavior(monkeypatch):
    site = _site()
    with _area_requests() as (requests, _):
        for _ in range(2):
            phase1._generate_for_entrance(site, site.entrances[0], 90.0, 0.0, 0.0,
                lambda layout: layout, lambda layout: True, lambda layout: 0.0)
    assert len(requests) == 2

    def forbidden(assigned):
        pytest.fail("unsupported candidate must not compute its available area")

    monkeypatch.setattr(phase1, "available_area", forbidden)
    unsupported = replace(site, fixed_aisle_class="missing", boundary=[(0, 0)])
    assert len(list(phase1.stream_phase1_candidates(
        unsupported, lambda layout: layout, lambda layout: True, lambda layout: 0.0))) == 3


def test_custom_conversion_that_makes_inputs_native_is_never_cached_under_new_key(monkeypatch):
    def run(cached):
        site = _site()
        calls = []

        class Coordinate:
            def __float__(self):
                calls.append("coordinate")
                site.boundary[0] = (-2, 0)
                return 0.0

        site.boundary[0] = (Coordinate(), 0)
        return _run(site, monkeypatch, cached=cached), calls

    cached, cached_calls = run(True)
    original, original_calls = run(False)
    assert cached_calls == original_calls == ["coordinate"]
    assert cached[0] == original[0] and cached[3] == original[3]
    assert len(cached[1]) == 2 and len(original[1]) == 3
    assert cached[2][0] != cached[2][1]


@pytest.mark.parametrize("warm", [False, True])
def test_first_exception_keeps_boundary_before_custom_reserved_geometry(warm):
    events = []

    class Radius:
        def __float__(self):
            events.append("radius")
            raise ValueError("custom radius evaluated")

    site = _site()
    memo = phase1._Phase1AvailableAreaMemo()
    if warm:
        memo.resolve(site)
    object.__setattr__(site, "reserved_areas", (SiteAreaSpec("custom", "reserve", {
        "type": "circle", "center": [5, 5], "radius": Radius()}),))
    site.boundary[:] = [(0, 0), (1, 1)]
    for query in (memo.resolve, phase1.available_area):
        with pytest.raises(ValueError, match="site.boundary must contain at least three points"):
            query(site)
    assert events == []


def test_large_or_cyclic_input_keeps_original_path_without_retained_keys():
    site = _site()
    site.metadata["irrelevant"] = object()
    memo = phase1._Phase1AvailableAreaMemo()
    assert memo.resolve(site).wkb == phase1.available_area(site).wkb
    assert memo.key is not None  # Unrelated metadata cannot disable geometry reuse.
    site.constraints["cycle"] = site.constraints
    assert memo.resolve(site).wkb == phase1.available_area(site).wkb
    assert memo.key is memo.geometry is None
    large = replace(_site(), boundary=[(float(index), 0) for index in range(513)] + [(512, 40), (0, 40)])
    assert memo.resolve(large).wkb == phase1.available_area(large).wkb
    assert memo.key is memo.geometry is None


def test_missing_field_does_not_move_a_later_error_before_boundary_validation():
    site = _site()
    object.__delattr__(site, "reserved_areas")
    site.boundary[:] = [(0, 0), (1, 1)]
    memo = phase1._Phase1AvailableAreaMemo()
    for query in (memo.resolve, phase1.available_area):
        with pytest.raises(ValueError, match="site.boundary must contain at least three points"):
            query(site)


@pytest.mark.parametrize("owner,name", [(SiteSpec, "reserved_areas"), (SiteAreaSpec, "geometry")])
def test_custom_dataclass_descriptor_preserves_boundary_error_priority(monkeypatch, owner, name):
    site = _site()
    object.__setattr__(site, "reserved_areas", (SiteAreaSpec("reserved", "reserve", {
        "type": "circle", "center": [5, 5], "radius": 1}),))
    memo = phase1._Phase1AvailableAreaMemo()
    memo.resolve(site)

    def changed(instance):
        raise RuntimeError("custom later field")

    monkeypatch.setattr(owner, name, property(changed), raising=False)
    site.boundary[:] = [(0, 0), (1, 1)]
    for query in (memo.resolve, phase1.available_area):
        with pytest.raises(ValueError, match="site.boundary must contain at least three points"):
            query(site)


@pytest.mark.parametrize("kind", ["positional", "keyword_in_place"])
def test_provider_default_argument_mutations_do_not_reuse_old_area(monkeypatch, kind):
    site = _site()
    site.site_features.extend([
        {"id": "aisle-only", "affects": ["aisle"], "geometry": {
            "type": "rectangle", "origin": [40, 30], "width": 2, "height": 2}},
        {"id": "advisory", "authority": "advisory", "affects": ["stall"], "geometry": {
            "type": "rectangle", "origin": [44, 30], "width": 2, "height": 2}},
    ])
    memo = phase1._Phase1AvailableAreaMemo()
    warm = memo.resolve(site)
    if kind == "positional":
        monkeypatch.setattr(phase1.available_area, "__defaults__", ("stall",))
    else:
        monkeypatch.setitem(site_constraints.declared_constraint_geometries.__kwdefaults__, "include_advisory", True)
    expected = phase1.available_area(site)
    actual = memo.resolve(site)
    assert not phase1._available_area_providers_unchanged()
    assert warm.wkb != expected.wkb
    assert actual.wkb == expected.wkb
    assert memo.key is memo.geometry is None
