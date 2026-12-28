from __future__ import annotations

from dataclasses import replace

import pytest

from openparkcad import layout_candidates, layout_search
from openparkcad.layout_candidates import _BaselineSpineMatcher, spine_geometries_equivalent
from tests.test_layout_search import _context, _layout


def _with_polygons(polygons, *, roles=None):
    layout = _layout(score=50, stalls=5)
    prototype = layout.aisles[0]
    return replace(layout, aisles=[
        replace(prototype, id=f"A-{index}", polygon=polygon, role=(roles or ["main"] * len(polygons))[index])
        for index, polygon in enumerate(polygons)
    ])


@pytest.mark.parametrize("left,right", [
    ([], []),
    ([], [[(0, 0), (4, 0), (4, 4), (0, 4)]]),
    ([[(0, 0), (4, 0), (4, 4), (0, 4)]], []),
    ([[(0, 0), (4, 0), (4, 4), (0, 4)]], [[(0, 0), (4, 0), (4, 4), (0, 4)]]),
    ([[(0, 0), (4, 0), (4, 4), (0, 4)]], [[(0.0001, 0), (4.0001, 0), (4.0001, 4), (0.0001, 4)]]),
    ([[(0, 0), (4, 0), (4, 4), (0, 4)]], [[(1, 0), (5, 0), (5, 4), (1, 4)]]),
    ([[(0, 0), (4, 4), (0, 4), (4, 0)]], [[(0, 0), (4, 4), (0, 4), (4, 0)]]),
    ([[(0, 0), (1, 1), (2, 2)]], [[(0, 0), (1, 1), (2, 2)]]),
    ([[(0, 0), (1, 0)]], [[(0, 0), (1, 0)]]),
    ([[(0, 0), (4, 0), (4, 4), (0, 4)], [(2, 0), (6, 0), (6, 4), (2, 4)]],
     [[(0, 0), (6, 0), (6, 4), (0, 4)]]),
])
def test_scoped_matcher_keeps_spine_equivalence(left, right):
    candidate = _with_polygons(left)
    baseline = _with_polygons(right)
    expected = spine_geometries_equivalent(candidate, baseline)
    matcher = _BaselineSpineMatcher(baseline)
    assert matcher.equivalent(candidate) is expected
    assert matcher.equivalent(candidate) is expected


def test_spine_matching_reuses_baseline_union_and_keeps_tie_order(monkeypatch):
    baseline = _layout(score=50, stalls=5)
    contexts = [_context(f"cand-{index:02d}", replace(baseline), family="straight") for index in range(16, 0, -1)]
    calls = []
    original = layout_candidates._spine_union

    def counted(layout):
        calls.append(layout)
        return original(layout)

    monkeypatch.setattr(layout_candidates, "_spine_union", counted)
    matched = layout_search.match_baseline_context(contexts, baseline)
    assert matched.candidate_id == "cand-01"
    assert sum(item is baseline for item in calls) == 1
    assert len(calls) == 17
    assert calls[0] is contexts[0].template_layout
    assert calls[1] is baseline


def test_spine_matching_does_not_prepare_filtered_baseline(monkeypatch):
    baseline = _layout(score=50, stalls=5)
    context = _context("cand-other-family", replace(baseline), family="dogleg")

    def unexpected(layout):
        raise AssertionError("filtered geometry must not be built")

    monkeypatch.setattr(layout_candidates, "_spine_union", unexpected)
    assert layout_search.match_baseline_context([context], baseline) is None


def test_spine_matching_preserves_comparator_injection(monkeypatch):
    baseline = _layout(score=50, stalls=5)
    contexts = [_context(f"cand-{index}", replace(baseline), family="straight") for index in range(4)]
    calls = []

    def injected(left, right):
        calls.append((left, right))
        return left is contexts[2].template_layout

    monkeypatch.setattr(layout_search, "spine_geometries_equivalent", injected)
    assert layout_search.match_baseline_context(contexts, baseline) is contexts[2]
    assert calls == [(item.template_layout, baseline) for item in contexts]


def test_spine_matching_does_not_retain_geometry_between_calls():
    baseline = _layout(score=50, stalls=5)
    candidate = replace(baseline, aisles=[replace(baseline.aisles[0], polygon=list(baseline.aisles[0].polygon))])
    context = _context("cand-same", candidate, family="straight")
    assert layout_search.match_baseline_context([context], baseline) is context
    baseline.aisles[0].polygon[:] = [(0, 0), (4, 0), (4, 16), (0, 16)]
    assert layout_search.match_baseline_context([context], baseline) is None


def test_spine_matching_keeps_candidate_before_baseline_exception(monkeypatch):
    baseline = _layout(score=50, stalls=5)
    context = _context("cand-broken", replace(baseline), family="straight")
    calls = []

    def fail_candidate(layout):
        calls.append(layout)
        if layout is context.template_layout:
            raise ValueError("candidate geometry")
        raise ValueError("baseline geometry")

    monkeypatch.setattr(layout_candidates, "_spine_union", fail_candidate)
    with pytest.raises(ValueError, match="^candidate geometry$"):
        layout_search.match_baseline_context([context], baseline)
    assert calls == [context.template_layout]


def test_spine_matching_checks_baseline_even_when_candidate_spine_empty(monkeypatch):
    baseline = _layout(score=50, stalls=5)
    candidate = replace(baseline, aisles=[])
    context = _context("cand-empty", candidate, family="straight")
    original = layout_candidates._spine_union

    def fail_baseline(layout):
        if layout is baseline:
            raise ValueError("baseline geometry")
        return original(layout)

    monkeypatch.setattr(layout_candidates, "_spine_union", fail_baseline)
    with pytest.raises(ValueError, match="^baseline geometry$"):
        layout_search.match_baseline_context([context], baseline)


def test_spine_union_ignores_branch_aisles_but_includes_exit_and_passing_bay():
    rectangle = [(0, 0), (4, 0), (4, 4), (0, 4)]
    distant = [(20, 20), (24, 20), (24, 24), (20, 24)]
    baseline = _with_polygons([rectangle])
    branch = _with_polygons([rectangle, distant], roles=["main", "branch"])
    exit_layout = _with_polygons([rectangle, distant], roles=["main", "exit"])
    bay_layout = _with_polygons([rectangle, distant], roles=["main", "passing_bay"])
    matcher = _BaselineSpineMatcher(baseline)
    assert matcher.equivalent(branch) is True
    assert matcher.equivalent(exit_layout) is False
    assert matcher.equivalent(bay_layout) is False
