"""Fixed extents may be reused; candidate decisions and provider calls may not."""

from contextlib import contextmanager
from dataclasses import asdict, replace
import sys

import pytest
from shapely.geometry import Polygon

from openparkcad import phase1_candidates as phase1
from openparkcad import phase1_stall_placement as placement
from openparkcad.layout_geometry import available_area
from openparkcad.models import EntranceSpec, LayoutResult, SiteSpec, StallSpec
from openparkcad.phase1_clip_geometry import _BranchClipGeometryCache


def _site():
    return SiteSpec(
        name="extent-reuse", boundary=[(0, 0), (80, 0), (80, 60), (0, 60)],
        obstacles=[[(55, 15), (75, 15), (75, 45), (55, 45)]],
        stall=StallSpec(width=2.5, length=5.0, allowed_angles=(90.0,)),
        entrances=[EntranceSpec("main", "shared", (20, 0), 8.0, 90.0)], margin=0.0,
        optimization={"enable_branches": True, "enable_connectors": False,
                      "enable_t_end_caps": False, "max_branches": 2,
                      "branch_start_positions": [20.0, 25.0], "branch_sides": ["left", "right"]},
    )


@contextmanager
def _calls(*functions):
    codes = {function.__code__: function.__name__ for function in functions}
    counts = dict.fromkeys(codes.values(), 0)
    previous = sys.getprofile()

    def profile(frame, event, arg):
        if event == "call" and frame.f_code in codes:
            counts[codes[frame.f_code]] += 1

    sys.setprofile(profile)
    try:
        yield counts
    finally:
        sys.setprofile(previous)


def _report(site, cache=None, *, geometry=None, entrance=None, heading=90.0, position=25.0, side="left"):
    return phase1._branch_length_clip_report(
        site, available_area(site) if geometry is None else geometry,
        site.entrances[0] if entrance is None else entrance, heading, position, side, clip_cache=cache,
    )


def test_repeated_rounds_preserve_reports_and_geometry_with_one_third_of_extent_work():
    site = _site()
    available = available_area(site)
    outputs = []
    counters = []
    for cache in (None, _BranchClipGeometryCache()):
        reports = []
        with _calls(phase1._max_clear_branch_length, phase1.branch_with_turnaround) as counts:
            for _ in range(2):
                for position in (20.0, 25.0):
                    for side in ("left", "right"):
                        report = _report(site, cache, geometry=available, position=position, side=side)
                        geometry = phase1.branch_with_turnaround(
                            site, site.entrances[0], 90.0, position, side, report["clear_length"])
                        reports.append((report, geometry.wkb))
        outputs.append(reports)
        counters.append(counts)
    assert outputs[0] == outputs[1]
    assert counters[0]["_max_clear_branch_length"] == 24
    assert counters[1]["_max_clear_branch_length"] == 8
    # Search lengths vary by side; all eight output geometries still run.
    assert counters[1]["branch_with_turnaround"] < counters[0]["branch_with_turnaround"]


@pytest.mark.parametrize("change", ["boundary", "width", "main_pitch", "branch_pitch", "parallel_pitch",
                                   "position", "heading", "frame", "available", "signed_zero", "numeric_type"])
def test_complete_geometry_inputs_isolate_reuse(change):
    site = _site()
    cache = _BranchClipGeometryCache()
    kwargs = {"heading": 0.0} if change in {"signed_zero", "numeric_type"} else {}
    _report(site, cache, **kwargs)
    if change == "boundary":
        site = replace(site, boundary=[(0, 0), (81, 0), (81, 60), (0, 60)])
    elif change == "width":
        site = replace(site, aisle_width=7.0)
    elif change == "main_pitch":
        site = replace(site, main_stall=replace(site.stall, width=2.4))
    elif change == "branch_pitch":
        site = replace(site, branch_stall=replace(site.stall, width=2.3))
    elif change == "parallel_pitch":
        site = replace(site, main_stall=replace(site.stall, family="parallel", length=4.9),
                       branch_stall=replace(site.stall, family="parallel", length=4.8))
    elif change == "position":
        kwargs["position"] = 26.0
    elif change == "heading":
        kwargs["heading"] = 88.0
    elif change == "frame":
        kwargs["entrance"] = replace(site.entrances[0], center=(21, 0))
    elif change == "available":
        kwargs["geometry"] = available_area(site).buffer(-0.1)
    elif change == "signed_zero":
        kwargs["heading"] = -0.0
    elif change == "numeric_type":
        kwargs["heading"] = 0
    with _calls(phase1._max_clear_branch_length) as counts:
        actual = _report(site, cache, **kwargs)
    assert actual == _report(site, **kwargs)
    assert counts["_max_clear_branch_length"] == (2 if change == "available" else 3)


def test_scope_and_side_remain_distinct_even_when_geometry_wkb_matches():
    site = replace(_site(), obstacles=[])
    cache = _BranchClipGeometryCache()
    available = Polygon(site.boundary)
    with _calls(phase1._max_clear_branch_length) as counts:
        left = _report(site, cache, geometry=available)
        right = _report(site, cache, geometry=available, side="right")
        assert _report(site, cache, geometry=available) == left
        assert _report(site, cache, geometry=available, side="right") == right
    assert counts["_max_clear_branch_length"] == 4


@pytest.mark.parametrize("target", ["maximum", "pitch", "union"])
def test_stateful_injected_providers_receive_every_original_call(monkeypatch, target):
    events = []
    if target == "maximum":
        original = phase1._max_clear_branch_length

        def provider(*args):
            events.append(args[-1])
            return original(*args)

        monkeypatch.setattr(phase1, "_max_clear_branch_length", provider)
    elif target == "pitch":
        original = placement._module_pitch

        def provider(*args):
            events.append(args[0].id)
            return original(*args)

        monkeypatch.setattr(placement, "_module_pitch", provider)
    else:
        providers = phase1.branch_with_turnaround.__globals__
        original = providers["unary_union"]

        def provider(*args):
            events.append("union")
            return original(*args)

        monkeypatch.setitem(providers, "unary_union", provider)
    site = _site()
    _report(site)
    expected_events = list(events)
    events.clear()
    cache = _BranchClipGeometryCache()
    _report(site, cache)
    _report(site, cache)
    assert events == expected_events * 2
    assert not cache._maximums


def test_old_branch_provider_signature_and_enumeration_order_survive(monkeypatch):
    events = []

    def provider(site, available, entrance, heading, base, position, side, index,
                 finalize, valid, score, *, parent_aisle_id):
        events.append((position, side, index, parent_aisle_id))
        return None, {"reason": "injected"}

    monkeypatch.setattr(phase1, "_branch_layout", provider)
    site = _site()
    base = LayoutResult(site, [])
    _, diagnostics = phase1._with_best_branch(
        site, available_area(site), site.entrances[0], 90.0, base, 60.0,
        lambda layout: layout, lambda layout: True, lambda layout: 0.0)
    assert events == [(position, side, 1, "A-MAIN") for position in (20.0, 25.0) for side in ("left", "right")]
    assert [entry["iteration"] for entry in diagnostics] == [1] * 4


def test_old_clip_provider_signature_survives(monkeypatch):
    events = []

    def provider(site, available, entrance, heading, position, side):
        events.append(side)
        return {"clear_length": 0.0, "open_boundary_length": 0.0, "clip_amount": 0.0,
                "clipped_by_exclusion": False, "opposite_side_clear_length": 0.0, "prefer_side_hint": None}

    monkeypatch.setattr(phase1, "_branch_length_clip_report", provider)
    site = _site()
    result, diagnostic = phase1._branch_layout(
        site, available_area(site), site.entrances[0], 90.0, LayoutResult(site, []), 25.0, "left", 1,
        lambda layout: layout, lambda layout: True, lambda layout: 0.0, clip_cache=_BranchClipGeometryCache())
    assert result is None
    assert diagnostic["reason"] == "branch_too_short_for_turnaround"
    assert events == ["left"]


@pytest.mark.parametrize("caps", [False, True])
@pytest.mark.parametrize("family", ["perpendicular", "t_end"])
def test_cap_reservation_and_candidate_geometry_are_recomputed(caps, family):
    site = _site()
    cache = _BranchClipGeometryCache()
    _report(site, cache)
    site = replace(site, branch_stall=replace(site.stall, family=family),
                   optimization={**site.optimization, "enable_t_end_caps": caps})
    arguments = (site, available_area(site), site.entrances[0], 90.0, LayoutResult(site, []), 25.0, "left", 1,
                 lambda layout: layout, lambda layout: True, lambda layout: float(layout.stall_count))
    expected, expected_diagnostic = phase1._branch_layout(*arguments)
    actual, actual_diagnostic = phase1._branch_layout(*arguments, clip_cache=cache)
    assert actual_diagnostic == expected_diagnostic
    assert (asdict(actual) if actual else None) == (asdict(expected) if expected else None)


@pytest.mark.parametrize("warm", [False, True])
@pytest.mark.parametrize("kind", ["short_boundary", "custom_coordinate", "custom_pitch", "custom_angle"])
def test_custom_and_malformed_values_preserve_original_error_and_callback_order(warm, kind):
    events = []

    class Scalar:
        def __float__(self):
            events.append("float")
            raise ValueError("custom scalar evaluated")

        def __lt__(self, other):
            events.append("less")
            raise ValueError("custom scalar compared")

    site = _site()
    cache = _BranchClipGeometryCache()
    if warm:
        _report(site, cache)
    scalar = Scalar()
    stall = replace(site.stall, family="angled", allowed_angles=(20.0,))
    if kind in {"short_boundary", "custom_angle"}:
        object.__setattr__(stall, "allowed_angles", (scalar,))
    if kind == "custom_pitch":
        object.__setattr__(stall, "width", scalar)
    boundary = [(0, 0), (1, 1)] if kind in {"short_boundary", "custom_pitch"} else site.boundary
    if kind == "custom_coordinate":
        boundary = [(scalar, 0), *site.boundary[1:]]
    site = replace(site, boundary=boundary, main_stall=stall, branch_stall=stall)
    geometry = Polygon(_site().boundary)

    def outcome(cache):
        events.clear()
        try:
            result = _report(site, cache, geometry=geometry)
            return ("result", result, list(events))
        except Exception as error:
            return (type(error).__name__, str(error), list(events))

    assert outcome(cache) == outcome(None)
    if kind == "custom_angle":
        with _calls(phase1._max_clear_branch_length) as counts:
            _report(site, cache, geometry=geometry)
        assert counts["_max_clear_branch_length"] == 3


def test_enumeration_invocations_do_not_share_extents():
    site = _site()
    base = LayoutResult(site, [])
    calls = []
    for _ in range(2):
        with _calls(phase1._max_clear_branch_length) as counts:
            phase1._with_best_branch(
                site, available_area(site), site.entrances[0], 90.0, base, 60.0,
                lambda layout: layout, lambda layout: False, lambda layout: 0.0)
        calls.append(counts["_max_clear_branch_length"])
    assert calls == [8, 8]
