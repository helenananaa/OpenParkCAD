"""Candidate streaming preserves order, evidence and the generation hook."""

from dataclasses import asdict, replace
from itertools import product
import weakref

import pytest

import openparkcad.generator as generator
import openparkcad.phase1_candidates as phase1
from tests.road_traversal_support import through_layout


def _enumeration_site():
    template = through_layout(enabled=False)
    entrance = replace(template.site.entrances[0], mode="shared", allowed_movements=("enter", "exit"))
    site = replace(
        template.site,
        entrances=[entrance, replace(entrance, id="second"),
                   replace(entrance, id="exit-only", mode="exit_only", allowed_movements=("exit",))],
        optimization={"heading_deltas_degrees": [10, 0, -10], "entrance_offsets": [1, 0, -1, 100],
                      "main_aisle_lateral_offsets": [2, -2, 0, 2]},
    )
    return template, site


def test_stream_is_lazy_and_visits_every_original_candidate_in_order(monkeypatch):
    template, site = _enumeration_site()
    calls = []
    sink = []
    finalize, valid, score = object(), object(), object()

    def build(assigned, entrance, heading, delta, offset, *callbacks, aisle_lateral_offset, context_sink):
        assert callbacks == (finalize, valid, score)
        row = (entrance.id, delta, offset, aisle_lateral_offset)
        calls.append(row)
        assert assigned is site
        assert context_sink is sink
        context_sink.append({"source": row})
        return replace(template, site=assigned), [{"source": row, "reason": "retained"}]

    monkeypatch.setattr(phase1, "_generate_for_entrance", build)
    candidates = phase1.stream_phase1_candidates(site, finalize, valid, score, context_sink=sink)
    assert calls == sink == []
    first = next(candidates)
    assert len(calls) == len(sink) == 1
    all_candidates = [first, *candidates]
    expected = list(product([site.entrances[0].id, "second"], [10.0, 0.0, -10.0],
                            [1.0, 0.0, -1.0], [-2.0, 0.0, 2.0]))
    assert calls == expected
    assert [row["source"] for row in sink] == expected
    assert [(c.entrance_id, c.heading_delta_degrees, c.entrance_offset, c.aisle_lateral_offset)
            for c in all_candidates] == expected
    assert [c.branch_candidates for c in all_candidates] == [
        [{"source": row, "reason": "retained"}] for row in expected
    ]


def test_legacy_candidate_api_still_returns_a_complete_eager_list(monkeypatch):
    template, site = _enumeration_site()
    calls = []
    sink = []

    def build(*args, context_sink, **kwargs):
        calls.append(args[1].id)
        context_sink.append({"index": len(calls)})
        return template, [{"index": len(calls)}]

    monkeypatch.setattr(phase1, "_generate_for_entrance", build)
    candidates = phase1.iter_phase1_candidates(site, None, None, None, context_sink=sink)
    assert isinstance(candidates, list)
    assert len(candidates) == len(calls) == len(sink) == 54
    assert candidates[-1].branch_candidates == [{"index": 54}]


def _controlled_generation(monkeypatch, specs, *, eager=False, context=False):
    template = through_layout(enabled=False)
    site = replace(template.site, optimization={"heading_deltas_degrees": list(range(len(specs))),
                                               "entrance_offsets": [0], "main_aisle_lateral_offsets": [0]})
    references = []
    calls = []
    peak_live = 0
    sink = [] if context else None

    def build(assigned, entrance, heading, delta, offset, *args, context_sink, **kwargs):
        nonlocal peak_live
        index = len(calls)
        total, status = specs[index]
        calls.append((entrance.id, heading, delta, offset))
        layout = replace(
            template, site=replace(assigned, metadata={"generated_index": index}),
            selected_heading_degrees=heading, selected_heading_delta_degrees=delta,
            selected_branches=[{"index": index, "diagnostic": "preserved"}], score={"total": total},
        )
        if status == "structural":
            layout = replace(layout, stalls=[])
        elif status == "vehicle":
            layout = replace(layout, maneuver_validation={"valid": False, "invalid_stalls": [index],
                             "vehicle_validation": {"valid": False, "result_scope": "all_generated_stalls_rejected"}})
        elif status == "operational":
            layout = replace(layout, operational_quality={"valid": False, "risk_score": total,
                                                          "promotion_blockers": [index]})
        elif status == "graph":
            layout = replace(layout, graph_validation={"valid": False, "errors": [f"graph-{index}"]})
        elif status == "engineering":
            layout = replace(layout, engineering_validation={"valid": False, "rules": {"failed": [index]}})
        references.append(weakref.ref(layout))
        peak_live = max(peak_live, sum(ref() is not None for ref in references))
        if context_sink is not None:
            phase1._record_collected_spine(
                context_sink, layout, family="straight", aisle_lateral_offset=0, dogleg_offset=None,
                entrance_id=entrance.id, heading_degrees=heading, heading_delta_degrees=delta,
                entrance_offset=offset, branch_diagnostics=[{"index": index}],
            )
        return layout, [{"index": index, "status": status}]

    with monkeypatch.context() as patcher:
        patcher.setattr(phase1, "_generate_for_entrance", build)
        # Isolate enumeration/ranking; production publication rules still run.
        for name in ("_with_score", "_with_engineering_validation", "_with_graph_validation",
                     "_with_site_constraint_validation", "_with_operational_quality", "apply_maneuver_filter",
                     "apply_road_traversal"):
            patcher.setattr(generator, name, lambda layout: layout)
        if eager:
            patcher.setattr(generator, "iter_phase1_candidates", phase1.iter_phase1_candidates)
        layout = generator._generate_layout_for_site(site, context_sink=sink)
    return {"layout": asdict(layout), "order": calls,
            "contexts": [asdict(row["layout"]) | {"source": row["source"],
                         "branch_diagnostics": row["branch_diagnostics"]} for row in sink or []],
            "peak_live": peak_live, "live_after_return": sum(ref() is not None for ref in references)}


@pytest.mark.parametrize("specs", [
    [(9, "valid"), (9, "valid"), (0, "valid")],
    [(999, "graph"), (1, "valid"), (2, "valid")],
    [(4, "structural"), (9, "structural"), (9, "structural")],
    [(9, "vehicle"), (1, "operational"), (5, "engineering")],
    [(9, "operational"), (1, "vehicle"), (5, "graph")],
    [(1, "vehicle"), (9, "vehicle"), (3, "vehicle")],
    [(1, "engineering"), (9, "engineering")],
])
def test_streaming_preserves_full_layout_rejection_evidence_and_contexts(monkeypatch, specs):
    eager = _controlled_generation(monkeypatch, specs, eager=True, context=True)
    lazy = _controlled_generation(monkeypatch, specs, context=True)
    assert lazy["layout"] == eager["layout"]
    assert lazy["order"] == eager["order"]
    assert lazy["contexts"] == eager["contexts"]
    assert len(lazy["layout"]["attempts"]) == len(specs)


@pytest.mark.parametrize("first_best", [False, True])
def test_normal_generation_releases_losing_candidate_layouts(monkeypatch, first_best):
    specs = [(float(1000 - index if first_best else index), "valid") for index in range(256)]
    eager = _controlled_generation(monkeypatch, specs, eager=True)
    lazy = _controlled_generation(monkeypatch, specs)
    assert lazy["layout"] == eager["layout"]
    assert lazy["order"] == eager["order"]
    assert eager["peak_live"] == 256
    assert lazy["peak_live"] <= 3
    assert lazy["live_after_return"] == 0
    assert len(lazy["layout"]["attempts"]) == 256


def test_rejection_representatives_remain_bounded_without_losing_diagnostics(monkeypatch):
    statuses = ("valid", "structural", "vehicle", "operational", "graph", "engineering")
    specs = [(float(480 - index), statuses[index % len(statuses)]) for index in range(480)]
    eager = _controlled_generation(monkeypatch, specs, eager=True)
    lazy = _controlled_generation(monkeypatch, specs)
    assert lazy["layout"] == eager["layout"]
    assert lazy["order"] == eager["order"]
    assert eager["peak_live"] == 480
    # Winner plus three rejection representatives and the previous/new item.
    assert lazy["peak_live"] <= 6
    assert lazy["live_after_return"] == 0
    assert [attempt["branch_candidates"][0]["status"] for attempt in lazy["layout"]["attempts"]] == [
        statuses[index % len(statuses)] for index in range(480)
    ]


def test_generator_candidate_injection_point_remains_replaceable(monkeypatch):
    template = through_layout(enabled=False)
    calls = []
    sink = []

    def injected(site, finalize, valid, score, *, context_sink):
        assert context_sink is sink
        calls.append(site)
        return [phase1.Phase1Candidate(template, "injected-entrance", 73, 3, 1,
                                      [{"reason": "injected"}], aisle_lateral_offset=2)]

    monkeypatch.setattr(generator, "iter_phase1_candidates", injected)
    result = generator._generate_layout_for_site(template.site, context_sink=sink)
    assert calls == [template.site]
    assert len(result.attempts) == 1
    assert result.attempts[0].entrance_id == "injected-entrance"
    assert result.attempts[0].angle_degrees == 73
    assert result.attempts[0].branch_candidates == [{"reason": "injected"}]


def test_direct_context_collection_keeps_eager_entrypoint_and_all_records(monkeypatch):
    template = through_layout(enabled=False)
    calls = []

    def injected(site, finalize, valid, score, *, context_sink):
        calls.append(site)
        phase1._record_collected_spine(context_sink, template, family="straight", aisle_lateral_offset=0,
                                      dogleg_offset=None, entrance_id="entry-gate", heading_degrees=0,
                                      heading_delta_degrees=0, entrance_offset=0,
                                      branch_diagnostics=[{"reason": "injected"}])
        return []

    monkeypatch.setattr(phase1, "iter_phase1_candidates", injected)
    contexts = phase1.collect_phase1_candidate_contexts(template.site, None, None, None)
    assert calls == [template.site]
    assert len(contexts) == 1
    assert contexts[0].branch_diagnostics == [{"reason": "injected"}]
