"""Shadow construction reuses shape data while checking every connector."""

from dataclasses import replace

import pytest
from shapely.geometry import Polygon

import openparkcad.candidate_snapshot as snapshot
from openparkcad.models import CandidateObject, EntranceSpec, LayoutResult, SiteSpec, StallSpec


def _layout():
    entrance = EntranceSpec("gate", "shared", (30.0, 0.0), 8.0, 90.0)
    site = SiteSpec(
        name="shadow-area-unit", boundary=[(0.0, 0.0), (60.0, 0.0), (60.0, 60.0), (0.0, 60.0)],
        entrances=[entrance], stall=StallSpec(allowed_angles=(90.0,)),
        optimization={"enable_connectors": True, "connector_inset_depths": [0.0, 2.0, 4.0]},
    )
    return LayoutResult(site=site, stalls=[], main_entrance_id="gate", selected_heading_degrees=90.0)


def _branches(starts=(12.0, 24.0, 36.0)):
    return [
        CandidateObject(
            id=f"C-{side}-{index}", kind="aisle_skeleton", role="branch", status="rejected",
            geometry=[(1.0, 1.0), (2.0, 1.0), (2.0, 2.0), (1.0, 2.0)],
            metadata={"source_id": f"A-{side}-{index}", "side": side, "start_u": start, "length": 20.0},
        )
        for side in ("left", "right") for index, start in enumerate(starts)
    ]


def test_available_area_provider_is_called_once_and_each_connector_is_checked(monkeypatch):
    layout = _layout()
    requests, checked_wkb = [], []

    class Usable:
        def covers(self, polygon):
            checked_wkb.append(polygon.wkb)
            # Distinct acceptance results prove shape reuse cannot reuse a gate.
            return len(checked_wkb) % 3 != 0

    def provider(site):
        requests.append(site)
        return Usable()

    monkeypatch.setattr(snapshot, "available_area", provider)
    candidates = snapshot._synthetic_connector_candidates(layout, _branches())
    assert len(candidates) == 12
    assert requests == [layout.site]
    assert checked_wkb == [Polygon(candidate.geometry).wkb for candidate in candidates]
    assert [candidate.status for candidate in candidates] == [
        "invalid" if index % 3 == 0 else "rejected" for index in range(1, 13)
    ]


@pytest.mark.parametrize("skip", ["disabled", "no_entrance", "no_heading", "no_branches", "no_pairs", "no_geometry"])
def test_early_returns_do_not_request_available_area(monkeypatch, skip):
    layout, branches = _layout(), _branches()
    if skip == "disabled":
        layout = replace(layout, site=replace(layout.site, optimization={"enable_connectors": False}))
    elif skip == "no_entrance":
        layout = replace(layout, main_entrance_id="absent")
    elif skip == "no_heading":
        layout = replace(layout, selected_heading_degrees=None)
    elif skip == "no_branches":
        branches = []
    elif skip == "no_pairs":
        branches = _branches((12.0,))
    else:
        monkeypatch.setattr(snapshot, "_synthetic_connector_geometry", lambda *args: None)

    def forbidden(*args):
        raise AssertionError("no connector shape must not query usable geometry")

    monkeypatch.setattr(snapshot, "available_area", forbidden)
    assert snapshot._synthetic_connector_candidates(layout, branches) == []


def test_area_is_requested_after_first_successful_geometry_and_before_polygon(monkeypatch):
    layout, branches = _layout(), _branches()
    original_geometry = snapshot._synthetic_connector_geometry
    events = []

    def geometry(*args):
        events.append("geometry")
        if len(events) == 1:
            return None
        return original_geometry(*args)

    def provider(site):
        events.append("available")
        raise ValueError("controlled usable-area error")

    def forbidden(*args):
        events.append("polygon")
        raise AssertionError("provider error must precede connector polygon construction")

    monkeypatch.setattr(snapshot, "_synthetic_connector_geometry", geometry)
    monkeypatch.setattr(snapshot, "available_area", provider)
    monkeypatch.setattr(snapshot, "ShapelyPolygon", forbidden)
    with pytest.raises(ValueError, match="controlled usable-area error"):
        snapshot._synthetic_connector_candidates(layout, branches)
    assert events == ["geometry", "geometry", "available"]


def test_geometry_error_precedes_area_query(monkeypatch):
    def geometry(*args):
        raise ValueError("controlled connector error")

    def forbidden(*args):
        raise AssertionError("geometry failure must precede available-area query")

    monkeypatch.setattr(snapshot, "_synthetic_connector_geometry", geometry)
    monkeypatch.setattr(snapshot, "available_area", forbidden)
    with pytest.raises(ValueError, match="controlled connector error"):
        snapshot._synthetic_connector_candidates(_layout(), _branches())


def test_each_invocation_uses_fresh_area_after_declared_geometry_mutation(monkeypatch):
    layout, branches = _layout(), _branches()
    original_provider = snapshot.available_area
    requests = []

    def provider(site):
        geometry = original_provider(site)
        requests.append(geometry.wkb)
        return geometry

    monkeypatch.setattr(snapshot, "available_area", provider)
    first = snapshot._synthetic_connector_candidates(layout, branches)
    layout.site.boundary[:] = [(20.0, 0.0), (40.0, 0.0), (40.0, 60.0), (20.0, 60.0)]
    second = snapshot._synthetic_connector_candidates(layout, branches)
    assert len(requests) == 2 and requests[0] != requests[1]
    assert all(candidate.status == "rejected" for candidate in first)
    assert any(candidate.status == "invalid" for candidate in second)
    assert [Polygon(candidate.geometry).wkb for candidate in first] == [
        Polygon(candidate.geometry).wkb for candidate in second
    ]


def test_empty_usable_geometry_is_reused_and_marks_every_candidate_invalid(monkeypatch):
    requests = []

    def provider(site):
        requests.append(site)
        return Polygon()

    monkeypatch.setattr(snapshot, "available_area", provider)
    candidates = snapshot._synthetic_connector_candidates(_layout(), _branches())
    assert len(requests) == 1
    assert len(candidates) == 12
    assert all(candidate.status == "invalid" for candidate in candidates)
