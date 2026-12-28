"""Connect multi-spine budget receipts to the public review bundle."""

from copy import deepcopy
from dataclasses import replace

import pytest

from openparkcad.layout_candidates import LayoutCandidateContext
from openparkcad.layout_search import search_multi_spine
from openparkcad.review_bundle import build_review_bundle
from tests.road_traversal_support import through_layout


def _review_row(row, *, stale=False):
    layout = replace(through_layout(enabled=False), layout_search={"candidates": [row]})
    before = deepcopy(layout)
    bundle = build_review_bundle(layout, stale=stale)
    assert layout == before
    result = next(item for item in bundle["candidates"] if item["candidate_id"] == row["candidate_id"])
    return layout, bundle, result


def test_real_multi_spine_unstarted_candidate_keeps_budget_receipt_in_review():
    baseline = replace(
        through_layout(enabled=False),
        generation_mode="phase1_main_aisle",
        main_entrance_id="entry-gate",
        selected_heading_degrees=0.0,
        score={"total": 80.0},
    )
    contexts = [
        LayoutCandidateContext(
            candidate_id=candidate_id,
            spine_id=f"spine-{candidate_id}",
            site=baseline.site,
            template_layout=baseline,
            source={"family": family, "entrance_id": "entry-gate"},
        )
        for candidate_id, family in (("cand-base", "straight"), ("cand-unstarted", "dogleg"))
    ]
    calls = []
    clock = iter([0.0] * 4 + [5.0] * 8)

    def legacy(_site):
        calls.append("legacy")
        return baseline

    def collect(_site):
        calls.append("collect")
        return contexts

    def evaluate(context, **_kwargs):
        calls.append(context.candidate_id)
        raise AssertionError("The exhausted candidate must never be evaluated")

    site = replace(baseline.site, optimization={
        "layout_search": {"mode": "multi_spine", "top_k": 4, "refinement_budget_seconds": 1.0},
    })
    result = search_multi_spine(
        site, time_fn=lambda: next(clock), legacy_fn=legacy, collect_fn=collect, evaluate_fn=evaluate,
    )
    assert result is baseline
    assert calls == ["legacy", "collect"]
    assert result.layout_search["status"] == "budget_exhausted"
    assert result.layout_search["publication"]["replaced"] is False
    assert result.layout_search["budget"]["unfinished_candidate_ids"] == ["cand-unstarted"]
    source_row = next(item for item in result.layout_search["candidates"] if item["candidate_id"] == "cand-unstarted")
    assert source_row == {
        "candidate_id": "cand-unstarted", "spine_id": "spine-cand-unstarted",
        "retain_reason": "family_coverage", "status": "not_evaluated", "reason": "budget_exhausted",
    }
    before = deepcopy(result)
    bundle = build_review_bundle(result)
    assert result == before
    assert bundle["search"]["budget"] == result.layout_search["budget"]
    assert bundle["official"]["candidate_id"] == result.layout_search["official_candidate_id"]
    assert [item["candidate_id"] for item in bundle["candidates"]] == [
        result.layout_search["official_candidate_id"], "cand-base", "cand-unstarted",
    ]
    row = bundle["candidates"][2]
    assert row["status"] == "not_solved"
    assert row["not_evaluated"] is True
    assert row["budget_reasons"] == ["budget_exhausted"]
    assert row["failure_class"] is None
    assert row["incomplete"] is False and row["checks_passed"] is False
    assert row["stall_count"] is None and row["duration_seconds"] is None
    assert row["score"] == {"total": None}
    assert row["geometry"] == {"aisles": [], "stalls": []}
    bundle["search"]["budget"]["unfinished_candidate_ids"].clear()
    assert result == before


@pytest.mark.parametrize("marker", [
    {"status": "not_evaluated"},
    {"status": "not_evaluated", "not_evaluated": False},
    {"status": "not_solved"},
    {"status": "not_solved", "not_evaluated": False},
    {"not_evaluated": True},
])
def test_existing_unstarted_markers_have_consistent_review_flags(marker):
    _, _, row = _review_row({"candidate_id": "unstarted", "reason": "budget_exhausted", **marker})
    assert row["status"] == "not_solved" and row["not_evaluated"] is True
    assert row["budget_reasons"] == ["budget_exhausted"]
    assert row["failure_class"] is None and row["incomplete"] is False


@pytest.mark.parametrize("marker", [
    {"status": "not_evaluated"}, {"status": "not_solved"}, {"not_evaluated": True},
])
def test_unstarted_markers_keep_precedence_and_do_not_rewrite_stored_evidence(marker):
    source = {
        "candidate_id": "explicit", "official_score_total": 92.0, "stall_count": 12,
        "duration_seconds": 4.5, "valid": True, "incomplete": True,
        "failure_class": "stored_failure", "reason": "budget_exhausted",
        "budget_reasons": ["full_evaluation_limit", "stored_reason"],
        "checks": {"road_traversal": {"status": "unsupported"}},
        "geometry": {"aisles": [], "stalls": [{"id": "P-1", "polygon": [[0.0, 0.0]]}]},
        **marker,
    }
    layout, bundle, row = _review_row(source)
    assert row["status"] == "not_solved" and row["not_evaluated"] is True
    assert row["score"] == {"total": 92.0}
    assert row["stall_count"] == 12 and row["duration_seconds"] == 4.5
    assert row["checks_passed"] is True and row["incomplete"] is True
    assert row["failure_class"] == "stored_failure"
    assert row["budget_reasons"] == ["full_evaluation_limit", "stored_reason"]
    assert row["geometry"] == source["geometry"]
    row["budget_reasons"].clear()
    row["geometry"]["stalls"][0]["polygon"].clear()
    assert layout.layout_search["candidates"][0] == source
    assert bundle["candidates"][0]["official"] is True


@pytest.mark.parametrize("stall_count,incomplete,road_status,valid,expected_status", [
    (0, True, "passed", False, "over_budget"),
    (12, True, "passed", False, "over_budget"),
    (12, False, "incomplete", False, "over_budget"),
    (12, False, "unsupported", False, "unsupported"),
    (12, False, "passed", True, "preview"),
    (None, False, "failed", False, "failed"),
])
def test_attempted_or_completed_candidates_keep_existing_review_classification(
    stall_count, incomplete, road_status, valid, expected_status,
):
    source = {
        "candidate_id": "attempted", "not_evaluated": False,
        "official_score_total": 80.0, "stall_count": stall_count, "duration_seconds": 3.0,
        "valid": valid, "incomplete": incomplete, "failure_class": "stored_failure" if not valid else None,
        "reason": "budget_exhausted", "budget_reasons": ["repair_time_cap"],
        "checks": {"road_traversal": {"status": road_status}},
    }
    _, _, row = _review_row(source)
    assert row["status"] == expected_status and row["not_evaluated"] is False
    assert row["score"] == {"total": 80.0}
    assert row["stall_count"] == stall_count and row["duration_seconds"] == 3.0
    assert row["checks_passed"] is valid and row["incomplete"] is incomplete
    assert row["failure_class"] == source["failure_class"]
    assert row["budget_reasons"] == ["repair_time_cap"]


def test_nonbudget_unstarted_reason_does_not_invent_budget_failure():
    _, _, row = _review_row({"candidate_id": "unstarted", "status": "not_evaluated", "reason": "not_evaluated"})
    assert row["status"] == "not_solved" and row["not_evaluated"] is True
    assert row["budget_reasons"] == [] and row["failure_class"] is None


def test_stale_unstarted_candidate_retains_normalized_budget_evidence():
    _, _, row = _review_row({
        "candidate_id": "unstarted", "status": "not_evaluated", "reason": "budget_exhausted",
    }, stale=True)
    assert row["status"] == "stale" and row["not_evaluated"] is True
    assert row["budget_reasons"] == ["budget_exhausted"] and row["failure_class"] is None


def test_official_marker_keeps_priority_for_matching_candidate_id():
    marker = {"candidate_id": "official-marker", "status": "not_evaluated"}
    _, _, row = _review_row(marker)
    layout = replace(through_layout(enabled=False), layout_search={
        "official_candidate_id": "official-marker", "candidates": [marker],
    })
    bundle = build_review_bundle(layout)
    assert row["status"] == "not_solved"
    search_row = bundle["candidates"][1]
    assert search_row["status"] == "official" and search_row["official"] is True
    assert search_row["not_evaluated"] is True
