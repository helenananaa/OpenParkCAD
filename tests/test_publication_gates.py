"""All official decisions must read the same complete evidence contract."""

from dataclasses import replace

import pytest

from openparkcad.candidate_snapshot import _promoted_official_valid
from openparkcad.cli import _final_layout_errors
from openparkcad.generator import _layout_valid, generate_layout
from openparkcad.layout_candidates import LayoutCandidateEvaluation
from openparkcad.layout_evaluation import _checks
from openparkcad.layout_search import _evaluation_complete, _publishable
from openparkcad.models import site_from_dict
from openparkcad.publication import official_layout_errors, official_layout_valid, official_publication_issues
from openparkcad.review_bundle import _checks_passed
from openparkcad.road_traversal import road_traversal_satisfied
from openparkcad.road_traversal_models import layout_traversal_identity, parse_traversal_policy
from tests.test_cli_and_exporters import _valid_site_data


@pytest.fixture(scope="module")
def valid_layout():
    layout = generate_layout(site_from_dict(_valid_site_data()))
    assert official_layout_valid(layout)
    return layout


def assert_same_decision(layout, expected):
    decisions = [gate(layout) for gate in (
        official_layout_valid, _layout_valid, _publishable, _promoted_official_valid, _checks_passed,
    )]
    assert decisions == [expected] * len(decisions)
    assert _final_layout_errors(layout) == official_layout_errors(layout)
    assert (not _final_layout_errors(layout)) is expected


def test_fully_valid_layout_passes_every_official_gate(valid_layout):
    assert_same_decision(valid_layout, True)


@pytest.mark.parametrize("field", [
    "graph_validation", "maneuver_validation", "site_constraint_validation",
    "engineering_validation", "operational_quality",
])
@pytest.mark.parametrize("evidence", [None, {}, [], {"valid": False}, {"valid": 1}, {"valid": "true"}])
def test_missing_failed_or_malformed_evidence_blocks_every_official_gate(valid_layout, field, evidence):
    assert_same_decision(replace(valid_layout, **{field: evidence}), False)


@pytest.mark.parametrize("field", ["stalls", "aisles"])
def test_empty_geometry_content_blocks_every_official_gate(valid_layout, field):
    assert_same_decision(replace(valid_layout, **{field: []}), False)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
@pytest.mark.parametrize("key", ["total", "operational_risk"])
def test_every_recorded_score_component_must_be_finite(valid_layout, key, value):
    assert_same_decision(replace(valid_layout, score={**valid_layout.score, key: value}), False)


@pytest.mark.parametrize("score", [None, [], {"total": None}, {"total": "NaN"}])
def test_malformed_score_blocks_every_official_gate(valid_layout, score):
    assert_same_decision(replace(valid_layout, score=score), False)


def requested_road_layout(valid_layout):
    site = replace(valid_layout.site, constraints={
        **valid_layout.site.constraints, "road_traversal": {"enabled": True},
    })
    layout = replace(valid_layout, site=site)
    record = {
        "requested": True, "executed": True, "status": "passed", "valid": True,
        "layout_identity": layout_traversal_identity(layout, parse_traversal_policy(site)),
    }
    return replace(layout, road_traversal_validation=record)


def test_requested_road_matching_pass_evidence_is_required(valid_layout):
    assert_same_decision(requested_road_layout(valid_layout), True)
    # An absent optional road check is allowed only when the site did not ask.
    assert_same_decision(replace(valid_layout, road_traversal_validation={}), True)


@pytest.mark.parametrize("status", ["not_requested", "failed", "incomplete", "unsupported"])
def test_requested_road_failure_status_blocks_every_official_gate(valid_layout, status):
    layout = requested_road_layout(valid_layout)
    road = {**layout.road_traversal_validation, "status": status, "valid": False}
    if status == "not_requested":
        road["requested"] = False
    assert_same_decision(replace(layout, road_traversal_validation=road), False)


@pytest.mark.parametrize("evidence", [None, {}, [], {"status": "passed", "valid": True}])
def test_requested_road_missing_or_unbound_evidence_blocks_every_official_gate(valid_layout, evidence):
    layout = replace(requested_road_layout(valid_layout), road_traversal_validation=evidence)
    assert not road_traversal_satisfied(layout)
    assert_same_decision(layout, False)


@pytest.mark.parametrize("field", ["requested", "executed"])
@pytest.mark.parametrize("value", [False, None])
def test_passed_road_cannot_contradict_requested_or_executed_evidence(valid_layout, field, value):
    layout = requested_road_layout(valid_layout)
    road = {**layout.road_traversal_validation, field: value}
    contradicted = replace(layout, road_traversal_validation=road)
    assert not road_traversal_satisfied(contradicted)
    assert_same_decision(contradicted, False)


def test_road_pass_from_other_geometry_cannot_authorize_current_layout(valid_layout):
    layout = requested_road_layout(valid_layout)
    aisle = layout.aisles[0]
    changed = replace(aisle, polygon=[(x + 0.25, y) for x, y in aisle.polygon])
    assert_same_decision(replace(layout, aisles=[changed, *layout.aisles[1:]]), False)


def test_finished_failed_candidate_is_complete_but_not_publishable(valid_layout):
    failed = replace(valid_layout, graph_validation={"valid": False, "errors": ["blocked"]})
    evaluation = LayoutCandidateEvaluation(
        candidate_id="complete-failure", spine_id="complete-failure", requested_backend="greedy",
        actual_backend="greedy", fallback_reason=None, preview={}, rebuilt_layout=failed,
        checks=_checks(failed), score=failed.score, duration_seconds=0.0, failure_class=None, used_template=True,
    )
    assert _evaluation_complete(evaluation)
    assert_same_decision(failed, False)


def test_partial_candidate_is_incomplete_and_not_publishable(valid_layout):
    partial = replace(valid_layout, engineering_validation={})
    evaluation = LayoutCandidateEvaluation(
        candidate_id="partial", spine_id="partial", requested_backend="greedy", actual_backend="greedy",
        fallback_reason=None, preview={}, rebuilt_layout=partial, checks=_checks(partial), score=partial.score,
        duration_seconds=0.0, failure_class=None, used_template=True,
    )
    assert not _evaluation_complete(evaluation)
    assert_same_decision(partial, False)


def test_cli_messages_and_structured_issues_preserve_failure_details(valid_layout):
    failed = replace(
        valid_layout, graph_validation={"valid": False, "errors": ["blocked"]},
        maneuver_validation={"valid": False, "invalid_stalls": ["P-001"]},
        site_constraint_validation={"valid": False, "errors": ["site error"]},
        engineering_validation={"valid": False, "rules": {"failed": ["rule"]}},
        operational_quality={"valid": False, "risk_score": 7.0},
    )
    assert official_layout_errors(failed) == [
        "traffic graph validation failed (blocked)", "maneuver validation failed (1 invalid stalls)",
        "site constraint validation failed (1 errors)", "engineering validation failed (1 failed rules)",
        "operational quality hard rejection (risk score 7)",
    ]
    assert [issue.code for issue in official_publication_issues(failed)] == [
        "graph_invalid", "maneuver_invalid", "site_invalid", "engineering_invalid", "operational_invalid",
    ]
