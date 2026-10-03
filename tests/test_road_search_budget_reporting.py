"""Search limits must remain distinguishable from geometric rejection."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

import openparkcad.generator as generator
import openparkcad.road_network_search as search
from openparkcad.models import LayoutResult
from tests.v0_5_parallel_ladder_support import load_case_site


def run_search(monkeypatch, *, max_full=1, elapsed=0, incomplete=False, repair_reason=None):
    site = load_case_site("N-T01")
    config = {
        "enabled": True, "max_skeletons": 8, "max_full_evaluations": max_full,
        "families": ["legacy", "parallel_ladder"],
        "cross_aisle_policy": "both_ends", "allow_one_way_loop": False,
        "refinement_budget_seconds": 5,
    }
    if repair_reason:
        config["repair"] = {"enabled": True}
    site = replace(site, optimization={**site.optimization, "road_network": config})
    clock = [0.0]
    monkeypatch.setattr(search, "time", SimpleNamespace(perf_counter=lambda: clock[0]))

    def finalize(layout, **kwargs):
        clock[0] += elapsed
        return replace(layout, road_traversal_validation={
            "requested": True, "status": "incomplete" if incomplete else "passed",
            "valid": None if incomplete else True,
            "pose_graph": {"entry_to_exit_reachable": True,
                           "entry_reachable_parking_start_count": 13,
                           "exit_reachable_parking_exit_count": 10,
                           "stall_count_with_both_road_legs": 3},
        })

    monkeypatch.setattr(generator, "_finalize_candidate", finalize)
    monkeypatch.setattr(generator, "_layout_valid", lambda layout: bool(layout.stalls) and not incomplete)
    if repair_reason:
        import openparkcad.ladder_repair as repair
        monkeypatch.setattr(repair, "repair_ladder_layout", lambda layout, *args, **kwargs: (
            finalize(layout), {"status": "incomplete", "accepted": False, "reason": repair_reason},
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
    assert report["counts"]["attempted_evaluations"] == report["counts"]["fully_evaluated"] == 1
    skipped = [row for row in report["skeletons"] if row["selected_reason"] == "budget_exhausted"]
    assert skipped
    assert all(row["budget_reasons"] == reasons and row["incomplete"] and not row["valid"] for row in skipped)


def test_unfinished_road_check_is_not_a_full_evaluation(monkeypatch):
    report = run_search(monkeypatch, incomplete=True, max_full=100)
    assert report["counts"]["attempted_evaluations"] > 0
    assert report["counts"]["fully_evaluated"] == report["counts"]["verified"] == 0
    assert report["counts"]["incomplete"] == report["counts"]["attempted_evaluations"]
    assert report["budget"]["exhaustion_reasons"] == ["road_traversal_incomplete"]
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
