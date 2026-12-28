"""Refinement cannot promote expired work or discard existing road evidence."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

import openparkcad.candidate_cpsat as cpsat
import openparkcad.candidate_selector as selector
import openparkcad.layout_evaluation as evaluation_mod
import openparkcad.search_budget as budget
from openparkcad.layout_candidates import context_from_layout
from openparkcad.layout_search import (
    _evaluation_complete, _evaluation_from_baseline, choose_official, search_multi_spine,
)
from openparkcad.road_traversal import apply_road_traversal
from tests.road_traversal_support import through_layout
from tests.test_layout_search import _context, _evaluation, _layout, _site


def test_zero_score_outranks_negative_when_recovering_and_previewing():
    zero = _evaluation("zero", _layout(score=0), score=0)
    negative = _evaluation("negative", _layout(score=-1), score=-1)
    baseline = _layout(score=-100, stalls=0, valid=False)
    official, publication, preview = choose_official(baseline, [zero, negative], promotion_requested=True)
    assert official is zero.rebuilt_layout
    assert publication["official_candidate_id"] == preview == "zero"


def test_reused_baseline_preserves_completed_road_and_vehicle_evidence():
    baseline = replace(apply_road_traversal(through_layout()), main_entrance_id="entry-gate")
    assert baseline.road_traversal_validation["status"] == "passed"
    context = context_from_layout(baseline)
    evaluation = _evaluation_from_baseline(context, baseline)
    assert _evaluation_complete(evaluation)
    assert evaluation.checks["road_traversal"]["executed"]
    assert evaluation.checks["road_traversal"]["satisfied"]
    # Do not invent a successful vehicle check when the original record lacks it.
    assert evaluation.checks["vehicle"]["executed"] is False
    assert evaluation.checks["vehicle"]["valid"] is None
    result = search_multi_spine(
        baseline.site, collect_fn=lambda site: [context], legacy_fn=lambda site: baseline,
    )
    assert result.layout_search["counts"]["verified"] == 1
    assert result.layout_search["best_preview_candidate_id"] == context.candidate_id


def test_last_overrunning_candidate_cannot_promote_and_baseline_cost_is_excluded():
    baseline = _layout(score=80, stalls=3)
    contexts = [
        _context("baseline", baseline, family="straight"),
        _context("other", _layout(score=70), family="dogleg"),
    ]
    clock = [0.0]
    received = {}

    def legacy(site):
        clock[0] += 1000.0
        return baseline

    def evaluate(context, **kwargs):
        received.update(kwargs)
        clock[0] += 5.0
        return _evaluation(context.candidate_id, context.template_layout, score=200)

    result = search_multi_spine(
        _site(layout_search={"mode": "multi_spine", "top_k": 2, "refinement_budget_seconds": 1},
              promote_candidate_layout_preview=True),
        time_fn=lambda: clock[0], legacy_fn=legacy, collect_fn=lambda site: contexts,
        evaluate_fn=evaluate,
    )
    report = result.layout_search
    assert received["deadline"] == 1001.0
    assert received["selector_time_limit_seconds"] <= 1.0
    assert result is baseline and not report["publication"]["replaced"]
    assert report["budget"]["baseline_seconds"] == 1000.0
    assert report["budget"]["elapsed_seconds"] == 5.0
    assert report["status"] == "budget_exhausted" and report["budget"]["exhausted"]
    assert report["counts"]["verified"] == 1
    expired = next(row for row in report["candidates"] if row["candidate_id"] == "other")
    assert expired["incomplete"] and not expired["valid"]
    assert expired["failure_class"] == "budget_exhausted"
    assert report["budget"]["unfinished_candidate_ids"] == ["other"]


def test_evaluator_stops_after_expired_stage_instead_of_starting_selector(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(budget, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    monkeypatch.setattr(evaluation_mod, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    context = _context("candidate", _layout(score=10), family="dogleg")

    def revalidate(layout, candidate_id, *, deadline=None):
        assert deadline == 1.0
        clock[0] = 2.0
        return layout

    def forbidden(*args, **kwargs):
        raise AssertionError("expired refinement must not build the catalog or start a selector")

    monkeypatch.setattr(evaluation_mod, "_revalidate_candidate", revalidate)
    monkeypatch.setattr(evaluation_mod, "build_candidate_objects", forbidden)
    monkeypatch.setattr(evaluation_mod, "select_candidate_objects", forbidden)
    result = evaluation_mod.evaluate_layout_candidate(context, deadline=1.0)
    assert result.failure_class == "budget_exhausted"
    assert result.duration_seconds == 2.0
    assert result.checks["refinement"]["status"] == "incomplete"
    assert not _evaluation_complete(result)


def test_selector_uses_remaining_deadline_even_below_old_minimum(monkeypatch):
    monkeypatch.setattr(budget, "time", SimpleNamespace(perf_counter=lambda: 10.0))
    calls = []

    def solve(**kwargs):
        calls.append(kwargs["time_limit_seconds"])
        return None, "controlled_no_solution"

    monkeypatch.setattr(cpsat, "try_solve_cpsat", solve)
    selector.select_candidate_objects([], _site(selector_backend="cpsat", selector_time_limit_seconds=2), deadline=10.005)
    assert len(calls) == 1
    assert 0 < calls[0] <= .005000000001


def test_revalidation_and_preview_forward_the_same_absolute_road_deadline(monkeypatch):
    import openparkcad.candidate_layout_preview as preview_mod
    import openparkcad.road_traversal as road_mod

    monkeypatch.setattr(budget, "time", SimpleNamespace(perf_counter=lambda: 0.0))
    deadlines = []
    layout = through_layout(enabled=False)

    def road(layout, **kwargs):
        deadlines.append(kwargs.get("outer_deadline"))
        return layout

    monkeypatch.setattr(evaluation_mod, "apply_road_traversal", road)
    monkeypatch.setattr(road_mod, "apply_road_traversal", road)
    evaluation_mod._revalidate_candidate(layout, "audit", deadline=25.0)
    preview_mod._validate_layout_preview(layout, layout, [], [], deadline=25.0)
    assert deadlines == [25.0, 25.0]


def test_expired_road_stage_keeps_incomplete_evidence_without_old_validation(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(budget, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    monkeypatch.setattr(evaluation_mod, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    context = _context("candidate", _layout(score=10), family="dogleg")

    def road(layout, **kwargs):
        assert kwargs["outer_deadline"] == 1.0
        clock[0] = 2.0
        return replace(layout, road_traversal_validation={
            "requested": True, "executed": True, "valid": None,
            "status": "incomplete", "reason": "time_budget_exhausted",
        })

    monkeypatch.setattr(evaluation_mod, "apply_road_traversal", road)
    result = evaluation_mod.evaluate_layout_candidate(context, deadline=1.0)
    assert result.failure_class == "budget_exhausted"
    assert result.checks["road_traversal"]["status"] == "incomplete"
    assert result.checks["road_traversal"]["executed"] is True
    assert result.checks["engineering"]["executed"] is False
    assert result.score is None
    assert not _evaluation_complete(result)


def test_generator_finalization_stops_after_first_expired_stage(monkeypatch):
    import openparkcad.generator as generator

    clock = [0.0]
    calls = []
    monkeypatch.setattr(budget, "time", SimpleNamespace(perf_counter=lambda: clock[0]))

    def maneuver(layout):
        calls.append("maneuver")
        clock[0] = 2.0
        return layout

    def forbidden(*args, **kwargs):
        raise AssertionError("expired finalization must not start another stage")

    monkeypatch.setattr(generator, "apply_maneuver_filter", maneuver)
    for name in ("apply_contact_retarget", "apply_contact_filter", "_with_graph_validation",
                 "_with_site_constraint_validation", "_with_operational_quality", "apply_road_traversal",
                 "_with_engineering_validation", "_with_score"):
        monkeypatch.setattr(generator, name, forbidden)
    with pytest.raises(budget.RefinementDeadlineExceeded) as caught:
        generator._finalize_candidate(_layout(score=100), deadline=1.0)
    assert calls == ["maneuver"]
    partial = caught.value.partial_layout
    assert partial.score == partial.engineering_validation == partial.road_traversal_validation == {}


def test_generator_without_deadline_keeps_legacy_stage_order_and_object(monkeypatch):
    import openparkcad.generator as generator

    monkeypatch.setattr(budget, "time", SimpleNamespace(perf_counter=lambda: 100.0))
    calls = []
    names = ("apply_maneuver_filter", "apply_contact_retarget", "apply_contact_filter",
             "_with_graph_validation", "_with_site_constraint_validation", "_with_operational_quality",
             "apply_road_traversal", "_with_engineering_validation", "_with_score")
    for name in names:
        def stage(layout, _name=name, **kwargs):
            calls.append(_name)
            return layout
        monkeypatch.setattr(generator, name, stage)
    layout = _layout(score=100)
    assert generator._finalize_candidate(layout) is layout
    assert calls == list(names)


def test_repair_catches_finalization_expiry_as_its_own_time_budget(monkeypatch):
    import openparkcad.generator as generator
    import openparkcad.ladder_repair as repair
    from openparkcad.road_network_config import RepairConfig

    clock = [0.0]
    fake_time = SimpleNamespace(perf_counter=lambda: clock[0])
    monkeypatch.setattr(budget, "time", fake_time)
    monkeypatch.setattr(repair, "time", fake_time)
    monkeypatch.setattr(repair, "parking_motion_for_stall", lambda *args: SimpleNamespace(valid=True))

    def maneuver(layout):
        clock[0] = 2.0
        return layout

    monkeypatch.setattr(generator, "apply_maneuver_filter", maneuver)
    layout, report = repair.repair_ladder_layout(
        replace(through_layout(), generation_mode="parallel_ladder"),
        RepairConfig(enabled=True, time_budget_seconds=1, min_retained_stalls=1), deadline=5.0,
    )
    assert report["status"] == "incomplete" and not report["accepted"]
    assert report["reason"] == "repair_time_budget_exhausted"
    assert layout.score == layout.engineering_validation == {}
    assert report["final_validation"]["engineering_valid"] is None


def test_repair_final_lock_overrun_is_incomplete_in_direct_api(monkeypatch):
    import openparkcad.generator as generator
    import openparkcad.ladder_repair as repair
    from openparkcad.road_network_config import RepairConfig

    clock = [0.0]
    monkeypatch.setattr(repair, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    monkeypatch.setattr(repair, "parking_motion_for_stall", lambda *args: SimpleNamespace(valid=True))
    monkeypatch.setattr(generator, "_finalize_candidate", lambda layout, **kwargs: layout)
    monkeypatch.setattr(generator, "_layout_valid", lambda layout: True)
    lock_calls = []

    def locks_satisfied(*args):
        lock_calls.append("satisfied")
        if len(lock_calls) == 2:
            clock[0] = 2.0
        return True, []

    conflict_calls = []
    monkeypatch.setattr(repair, "locks_satisfied", locks_satisfied)
    monkeypatch.setattr(repair, "lock_site_conflicts", lambda *args: conflict_calls.append("conflicts") or [])
    _, report = repair.repair_ladder_layout(
        replace(through_layout(), generation_mode="parallel_ladder"),
        RepairConfig(enabled=True, time_budget_seconds=1, min_retained_stalls=1), deadline=5.0,
    )
    assert report["status"] == "incomplete" and not report["accepted"]
    assert report["reason"] == "repair_time_budget_exhausted"
    assert conflict_calls == ["conflicts"]  # Initial gate only; no stage after the overrun.


def test_both_cpsat_selectors_deduct_model_build_time_from_solver_budget(monkeypatch):
    cp_model = pytest.importorskip("ortools.sat.python.cp_model")
    from openparkcad.topology_generators.ladder_modules import _cpsat_select

    clock = [10.0]
    monkeypatch.setattr(budget, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    real_model = cp_model.CpModel

    def build_model():
        clock[0] += .75
        return real_model()

    monkeypatch.setattr(cp_model, "CpModel", build_model)
    selected, reason = cpsat.try_solve_cpsat(
        branch_records=[], connector_records=[], module_records=[], max_branches=0,
        time_limit_seconds=2, seed=None, source_id=lambda item: item["id"], connects=lambda item: [],
        deadline=11.0,
    )
    assert reason is None and selected is not None
    assert selected["solver_provenance"]["time_limit_seconds"] == .25
    clock[0] = 10.0
    selected_ids, metadata = _cpsat_select([], [], deadline=11.0)
    assert selected_ids == []
    assert metadata["time_limit_seconds"] == .25
