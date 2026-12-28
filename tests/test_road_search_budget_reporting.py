"""Search limits must remain distinguishable from geometric rejection."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

import openparkcad.generator as generator
import openparkcad.road_network_search as search
import openparkcad.search_budget as budget
from openparkcad.models import LayoutResult
from tests.v0_5_parallel_ladder_support import load_case_site


def run_search(monkeypatch, *, max_full=1, elapsed=0, incomplete=False, repair_reason=None, module_elapsed=0,
               partial_exception=False, locks_elapsed=0, row_elapsed=0, promotion=False):
    site = load_case_site("N-T01")
    config = {
        "enabled": True, "max_skeletons": 8, "max_full_evaluations": max_full,
        "families": ["legacy", "parallel_ladder"],
        "cross_aisle_policy": "both_ends", "allow_one_way_loop": False,
        "refinement_budget_seconds": 5,
    }
    if repair_reason:
        config["repair"] = {"enabled": True}
    site = replace(site, optimization={**site.optimization, "road_network": config,
                                      "promote_candidate_layout_preview": promotion})
    clock = [0.0]
    monkeypatch.setattr(search, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    monkeypatch.setattr(budget, "time", SimpleNamespace(perf_counter=lambda: clock[0]))
    if module_elapsed:
        real_modules = search.build_and_select_ladder_modules

        def modules(*args, **kwargs):
            result = real_modules(*args, **kwargs)
            clock[0] += module_elapsed
            return result

        monkeypatch.setattr(search, "build_and_select_ladder_modules", modules)

    def finalize(layout, **kwargs):
        assert kwargs["deadline"] == 5.0
        clock[0] += elapsed
        result = replace(layout, road_traversal_validation={
            "requested": True, "executed": True, "status": "incomplete" if incomplete else "passed",
            "valid": None if incomplete else True,
            "pose_graph": {"entry_to_exit_reachable": True,
                           "entry_reachable_parking_start_count": 13,
                           "exit_reachable_parking_exit_count": 10,
                           "stall_count_with_both_road_legs": 3},
        })
        if partial_exception:
            exc = budget.RefinementDeadlineExceeded("refinement_time_limit")
            exc.partial_layout = result
            raise exc
        return result

    monkeypatch.setattr(generator, "_finalize_candidate", finalize)
    monkeypatch.setattr(generator, "_layout_valid", lambda layout: bool(layout.stalls) and not incomplete)
    if locks_elapsed:
        def locks(layout):
            clock[0] += locks_elapsed
            return True
        monkeypatch.setattr(search, "_locks_valid", locks)
    if row_elapsed:
        real_row = search._evaluated_skeleton_row
        def row(*args, **kwargs):
            result = real_row(*args, **kwargs)
            clock[0] += row_elapsed
            return result
        monkeypatch.setattr(search, "_evaluated_skeleton_row", row)
    if repair_reason:
        import openparkcad.ladder_repair as repair
        monkeypatch.setattr(repair, "repair_ladder_layout", lambda layout, *args, **kwargs: (
            finalize(layout, deadline=kwargs["deadline"]), {"status": "incomplete", "accepted": False, "reason": repair_reason},
        ))
    result = search.apply_road_network_search(site, LayoutResult(site=site, stalls=[]))
    return result.layout_search["road_network_search"]


@pytest.mark.parametrize("max_full,elapsed,reasons", [
    (1, 0, ["full_evaluation_limit"]),
    (100, 10, ["refinement_time_limit"]),
    (1, 10, ["full_evaluation_limit", "refinement_time_limit"]),
])
def test_outer_limits_record_actual_causes(monkeypatch, max_full, elapsed, reasons):
    report = run_search(monkeypatch, max_full=max_full, elapsed=elapsed)
    assert report["budget"]["exhausted"]
    assert report["budget"]["exhaustion_reasons"] == reasons
    assert report["counts"]["attempted_evaluations"] == 1
    assert report["counts"]["fully_evaluated"] == (0 if elapsed >= 5 else 1)
    if elapsed >= 5:
        first = report["skeletons"][0]
        assert first["attempted"] and first["incomplete"] and not first["valid"]
        assert first["failure_class"] == "budget_exhausted"
        assert first["budget_reasons"] == ["refinement_time_limit"]
        assert report["counts"]["verified"] == 0
        assert report["baseline_retained"]
    skipped = [row for row in report["skeletons"] if row["selected_reason"] == "budget_exhausted" and not row["attempted"]]
    assert skipped
    assert all(row["budget_reasons"] == reasons and row["incomplete"] and not row["valid"] for row in skipped)


def test_unfinished_road_check_is_not_a_full_evaluation(monkeypatch):
    report = run_search(monkeypatch, incomplete=True, max_full=100)
    assert report["counts"]["attempted_evaluations"] > 0
    assert report["counts"]["fully_evaluated"] == report["counts"]["verified"] == 0
    assert report["counts"]["incomplete"] == report["counts"]["attempted_evaluations"]
    assert report["budget"]["exhaustion_reasons"] == ["road_traversal_incomplete"]
    assert report["baseline_retained"]


def test_catalog_overrun_stops_before_finalization_and_preserves_attempt(monkeypatch):
    report = run_search(monkeypatch, max_full=100, module_elapsed=10)
    first = report["skeletons"][0]
    assert first["attempted"] and first["incomplete"] and not first["valid"]
    assert first["elapsed_seconds"] == 10
    assert first["gates"] is None
    assert first["budget_reasons"] == ["refinement_time_limit"]
    assert report["counts"]["attempted_evaluations"] == 1
    assert report["counts"]["fully_evaluated"] == report["counts"]["verified"] == 0
    assert report["baseline_retained"]


def test_finalization_exception_retains_partial_incomplete_road_evidence(monkeypatch):
    report = run_search(monkeypatch, max_full=100, elapsed=10, incomplete=True, partial_exception=True)
    first = report["skeletons"][0]
    assert first["gates"]["road_traversal"]["status"] == "incomplete"
    assert first["gates"]["locks"] is None
    assert first["incomplete"] and not first["valid"] and first["attempted"]
    assert first["budget_reasons"] == ["road_traversal_incomplete", "refinement_time_limit"]
    assert report["counts"]["fully_evaluated"] == report["counts"]["verified"] == 0
    assert report["baseline_retained"]


@pytest.mark.parametrize("overrun", ["locks", "row"])
def test_final_gates_and_review_snapshot_cannot_promote_after_deadline(monkeypatch, overrun):
    report = run_search(monkeypatch, max_full=100, promotion=True,
                        locks_elapsed=10 if overrun == "locks" else 0,
                        row_elapsed=10 if overrun == "row" else 0)
    first = report["skeletons"][0]
    assert first["incomplete"] and not first["valid"] and first["attempted"]
    assert first["selected_reason"] == first["failure_class"] == "budget_exhausted"
    assert first["budget_reasons"] == ["refinement_time_limit"]
    assert report["counts"]["fully_evaluated"] == report["counts"]["verified"] == 0
    assert report["baseline_retained"]


@pytest.mark.parametrize("reason,expected", [
    ("repair_time_budget_exhausted", "repair_time_limit"),
    ("repair_round_budget_exhausted", "repair_round_limit"),
])
def test_repair_limits_have_distinct_reasons(monkeypatch, reason, expected):
    report = run_search(monkeypatch, max_full=100, repair_reason=reason)
    assert report["budget"]["exhaustion_reasons"] == [expected]
    assert report["counts"]["fully_evaluated"] == report["counts"]["verified"] == 0
    assert report["baseline_retained"]


def test_all_shortlisted_candidates_finished_is_not_budget_exhaustion(monkeypatch):
    report = run_search(monkeypatch, max_full=100)
    assert report["counts"]["attempted_evaluations"] == report["counts"]["fully_evaluated"] > 0
    assert report["budget"]["exhausted"] is False
    assert report["budget"]["exhaustion_reasons"] == []


def test_candidate_report_preserves_directed_road_leg_diagnostics(monkeypatch):
    report = run_search(monkeypatch, max_full=1)
    road = report["skeletons"][0]["gates"]["road_traversal"]
    assert road["pose_graph_entry_reachable_parking_start_count"] == 13
    assert road["pose_graph_exit_reachable_parking_exit_count"] == 10
    assert road["pose_graph_stall_count_with_both_road_legs"] == 3
