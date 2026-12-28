"""Mutable geometry and evidence must not leak between candidate contexts."""

from copy import deepcopy
from dataclasses import asdict, replace
import weakref

import pytest

from openparkcad.layout_candidates import context_from_layout
from openparkcad.layout_evaluation import evaluate_layout_candidate
from openparkcad.layout_search import search_multi_spine
from openparkcad.models import AngleAttempt, EntranceSpec, SiteAreaSpec, StallSpec
from openparkcad.phase1_candidates import _record_collected_spine, contexts_from_collected_records
import openparkcad.phase1_candidates as phase1
from openparkcad.search_budget import RefinementDeadlineExceeded
from tests.test_layout_search import _context, _evaluation, _layout, _site


def _source_layout():
    layout = _layout(score=10)
    area = SiteAreaSpec("area", "obstacle", {"type": "polygon", "points": [[1, 1], [2, 1], [2, 2]]})
    stall = StallSpec(fixed_features=({"kind": "charger", "tags": ["source"]},))
    site = replace(layout.site, stall=stall, stall_candidates=(stall,), main_stall=stall,
                   branch_stall=stall, obstacle_specs=(area,), reserved_areas=(area,))
    return replace(layout, site=site,
                   attempts=[AngleAttempt(0, 2, branch_candidates=[{"nested": ["source"]}], graph_errors=["source"])],
                   road_traversal_validation={"journeys": [{"events": ["source"]}]},
                   through_corridor_report={"attempts": [{"events": ["source"]}]})


@pytest.mark.parametrize("edit", [
    lambda c: c.site.boundary.append((99, 99)),
    lambda c: c.site.obstacle_specs[0].geometry["points"][0].append(99),
    lambda c: c.site.reserved_areas[0].geometry["points"][0].append(99),
    lambda c: c.site.stall.fixed_features[0]["tags"].append("changed"),
    lambda c: c.site.stall_candidates[0].fixed_features[0]["tags"].append("changed"),
    lambda c: c.site.main_stall.fixed_features[0]["tags"].append("changed"),
    lambda c: c.site.branch_stall.fixed_features[0]["tags"].append("changed"),
    lambda c: c.template_layout.attempts[0].branch_candidates[0]["nested"].append("changed"),
    lambda c: c.template_layout.attempts[0].graph_errors.append("changed"),
    lambda c: c.template_layout.road_traversal_validation["journeys"][0]["events"].append("changed"),
    lambda c: c.template_layout.through_corridor_report["attempts"][0]["events"].append("changed"),
])
def test_nested_context_edits_leave_source_and_sibling_unchanged(edit):
    source = _source_layout()
    first = context_from_layout(source)
    second = context_from_layout(source)
    source_before, sibling_before = asdict(source), _context_payload(second)
    edit(first)
    assert asdict(source) == source_before
    assert _context_payload(second) == sibling_before


def _records(source):
    records = []
    for offset in [0, 1, 2]:
        _record_collected_spine(records, source, family="straight", aisle_lateral_offset=offset,
                                dogleg_offset=None, entrance_id="main", heading_degrees=90,
                                heading_delta_degrees=0, entrance_offset=0)
    return records


def _context_payload(context):
    # Skeleton metadata is deliberately immutable (mappingproxy), which
    # dataclasses.asdict cannot deepcopy. Compare that object separately.
    return asdict(replace(context, skeleton=None)), context.skeleton


def test_consuming_private_records_preserves_order_values_and_isolation():
    source = _source_layout()
    records = _records(source)
    snapshots = [record["layout"] for record in records]
    expected = contexts_from_collected_records(records)
    original_records = deepcopy(records)
    assert records == original_records  # Public conversion leaves its input owned by the caller.
    actual = contexts_from_collected_records(records, consume=True)
    assert records == []
    assert [_context_payload(c) for c in actual] == [_context_payload(c) for c in expected]
    assert all(c.template_layout.site is snapshot.site for c, snapshot in zip(actual, snapshots))
    source_before = asdict(source)
    actual[0].site.boundary.append((99, 99))
    actual[0].template_layout.road_traversal_validation["journeys"][0]["events"].append("changed")
    assert asdict(source) == source_before
    assert _context_payload(actual[1]) == _context_payload(expected[1])
    assert _context_payload(actual[2]) == _context_payload(expected[2])


def test_interrupted_evaluation_owns_site_and_reports(monkeypatch):
    context = context_from_layout(_source_layout())
    before = _context_payload(context)

    def interrupted(layout, *args, **kwargs):
        layout.site.boundary.append((99, 99))
        layout.site.obstacle_specs[0].geometry["points"][0].append(99)
        layout.site.stall.fixed_features[0]["tags"].append("changed")
        layout.road_traversal_validation["journeys"][0]["events"].append("changed")
        raise RefinementDeadlineExceeded("refinement_time_limit")

    monkeypatch.setattr("openparkcad.layout_evaluation._revalidate_candidate", interrupted)
    result = evaluate_layout_candidate(context)
    assert result.failure_class == "budget_exhausted"
    assert _context_payload(context) == before


def test_public_collector_keeps_all_snapshots_without_eager_source_layouts(monkeypatch):
    count = 128
    references, peak = [], 0
    source = _source_layout()

    def build(site, entrance, heading, delta, offset, *args, context_sink, **kwargs):
        nonlocal peak
        layout = replace(source, selected_heading_degrees=heading, selected_heading_delta_degrees=delta)
        references.append(weakref.ref(layout))
        peak = max(peak, sum(ref() is not None for ref in references))
        _record_collected_spine(context_sink, layout, family="straight", aisle_lateral_offset=0,
                                dogleg_offset=None, entrance_id="main", heading_degrees=heading,
                                heading_delta_degrees=delta, entrance_offset=offset)
        return layout, []

    site = replace(source.site, optimization={"heading_deltas_degrees": list(range(count)),
                                              "entrance_offsets": [0], "main_aisle_lateral_offsets": [0]})
    monkeypatch.setattr(phase1, "_generate_for_entrance", build)
    monkeypatch.setattr(phase1, "entry_capable_entrances", lambda site: [
        EntranceSpec(id="main", mode="shared", center=(0, 0), width=8, heading_degrees=0),
    ])
    contexts = phase1.collect_phase1_candidate_contexts(site, None, None, None)
    assert len(contexts) == count
    assert len({context.candidate_id for context in contexts}) == count
    assert [context.source["heading_delta_degrees"] for context in contexts] == list(range(count))
    assert peak <= 2
    assert all(ref() is None for ref in references)


@pytest.mark.parametrize("return_kind", ["none", "list", "lazy"])
def test_collector_preserves_sink_only_and_lazy_injected_hooks(monkeypatch, return_kind):
    source = _source_layout()
    calls = []

    def fill(context_sink):
        calls.append("recorded")
        _record_collected_spine(context_sink, source, family="straight", aisle_lateral_offset=0,
                                dogleg_offset=None, entrance_id="main", heading_degrees=90,
                                heading_delta_degrees=0, entrance_offset=0)

    def injected(*args, context_sink, **kwargs):
        if return_kind == "lazy":
            def iterator():
                fill(context_sink)
                yield phase1.Phase1Candidate(source, "main", 90, 0, 0, [])
            return iterator()
        fill(context_sink)
        return [] if return_kind == "list" else None

    monkeypatch.setattr(phase1, "iter_phase1_candidates", injected)
    contexts = phase1.collect_phase1_candidate_contexts(source.site, None, None, None)
    assert calls == ["recorded"]
    assert len(contexts) == 1
    before = asdict(source)
    contexts[0].site.boundary.append((99, 99))
    assert asdict(source) == before


def test_search_releases_discarded_layouts_before_refinement(monkeypatch):
    count, top_k = 512, 4
    references = []
    alive_during_refinement = []
    evaluated = []
    baseline = _layout(score=1000)
    monkeypatch.setattr("openparkcad.layout_search.spine_geometries_equivalent", lambda *a: False)

    def collect(site):
        contexts = []
        for index in range(count):
            layout = _layout(score=index)
            references.append(weakref.ref(layout))
            contexts.append(_context(f"cand-{index:04}", layout, family="straight"))
        return contexts

    def evaluate(context, **kwargs):
        alive_during_refinement.append(sum(ref() is not None for ref in references))
        evaluated.append(context.candidate_id)
        return _evaluation(context.candidate_id, context.template_layout, score=0)

    result = search_multi_spine(
        _site(layout_search={"mode": "multi_spine", "top_k": top_k, "refinement_budget_seconds": 60}),
        collect_fn=collect, legacy_fn=lambda site: baseline, evaluate_fn=evaluate,
    )
    assert evaluated == [f"cand-{index:04}" for index in range(count - 1, count - top_k - 1, -1)]
    assert max(alive_during_refinement) == top_k
    assert result.layout_search["counts"]["generated"] == count
    assert result.layout_search["counts"]["not_evaluated"] == count - top_k
    assert result is baseline
