"""Checks across the operator, certification and publication boundaries."""
from dataclasses import replace
import json
from pathlib import Path
import time

import pytest

from openparkcad.generator import generate_capacity_layout
from openparkcad.models import site_from_dict
from openparkcad.planning.engine import Proposal
from openparkcad.planning.neighborhoods import Feedback, design_key, relocate_aisle, repack_rows
from openparkcad.planning.portfolio import prepare_portfolio
from openparkcad.publication import official_layout_valid
from openparkcad.review_bundle import build_review_bundle
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.road_network_search import _complete_journeys
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons

FIXTURES = Path(__file__).parent / "fixtures" / "generation_quality"


def site_for(name="interior_obstacle", **overrides):
    data = json.loads((FIXTURES / f"{name}.json").read_bytes())
    data["optimization"]["road_network"].update(overrides)
    return site_from_dict(data)


def portfolio(site):
    config = parse_road_network_mapping(site.optimization["road_network"])
    generation = generate_parallel_ladder_skeletons(site)
    _, candidates, _, _ = prepare_portfolio(site, generation, config, time.perf_counter() + 60, maximize=True)
    return config, [Proposal(c.candidate_id, c) for c in candidates]


def test_move_one_road_keeps_input_and_other_parking_roads_unchanged():
    site = site_for("two_obstacles")
    config, seeds = portfolio(site)
    parent = seeds[0]
    before = design_key(parent.design)
    child = relocate_aisle(site, config, parent, Feedback((("S-PARK-0", 3),)), time.perf_counter() + 60)
    assert child and child.parent == parent.key and child.operator == "relocate_aisle"
    assert design_key(child.design) != before == design_key(parent.design)
    assert not validate_skeleton(child.design.skeleton, site=site)
    old = {s.id: s.centerline for s in parent.design.skeleton.segments if s.role == "parking_aisle"}
    new = {s.id: s.centerline for s in child.design.skeleton.segments if s.role == "parking_aisle"}
    assert old.keys() == new.keys()
    assert sum(old[k] != new[k] for k in old) == 1
    assert child.design.aisle_count <= config.max_parallel_aisles


def test_repacking_preserves_road_identity_and_tracks_different_placement():
    site = site_for()
    config, seeds = portfolio(site)
    parent = seeds[1]
    child = repack_rows(site, config, parent, Feedback((("S-PARK-1", 1000),)), time.perf_counter() + 60)
    assert child and child.key != parent.key and design_key(child.design) != design_key(parent.design)
    assert child.design.skeleton.skeleton_id == parent.design.skeleton.skeleton_id
    assert "S-PARK-1" not in child.design.skeleton.source["move"]["changed_phases"]
    assert "segment_phases" not in parent.design.skeleton.source


def test_verified_incumbent_owns_exact_export_and_trace():
    site = site_for()
    layout = generate_capacity_layout(site, joint_search=True)
    assert official_layout_valid(layout) and _complete_journeys(layout)
    report = layout.layout_search["road_network_search"]
    joint = report["joint_search"]
    trace = joint["trace"]
    assert len(trace) == report["counts"]["attempted_evaluations"] == 4
    assert len({row["candidate_id"] for row in trace}) == len(trace)
    assert len(report["skeletons"]) == report["counts"]["retained"]
    assert any(t["operator"] != "seed" for t in trace)
    counts = [t["incumbent_stalls"] for t in trace if t["incumbent_stalls"]]
    assert counts == sorted(counts) and counts[-1] == layout.stall_count
    winner = next(row for row in report["skeletons"] if row["candidate_id"] == joint["winner_id"])
    assert winner["valid"] and winner["gates"]["locks"]
    assert winner["repair"]["final_validation"]["stall_coverage"] == layout.stall_count
    assert sum(winner["verified_per_aisle"].values()) == layout.stall_count
    bundle = build_review_bundle(layout)
    assert bundle["official"]["candidate_id"] == joint["winner_id"] == trace[-1]["incumbent_id"]
    assert {j["stall_id"] for j in bundle["journeys"]} == {s.id for s in layout.stalls}
    assert not _complete_journeys(replace(layout, road_traversal_validation={}))


@pytest.mark.parametrize("case", ["too_narrow", "gate_barrier"])
def test_no_geometry_is_not_a_verified_zero(case):
    layout = generate_capacity_layout(site_for(case), joint_search=True)
    assert not official_layout_valid(layout)
    report = layout.layout_search["road_network_search"]["joint_search"]
    assert report["winner_id"] is None and report["trace"] == []


def test_expired_search_never_issues_unverified_fallback():
    site = site_for(refinement_budget_seconds=1e-12)
    layout = generate_capacity_layout(site, joint_search=True)
    assert not official_layout_valid(layout)
    report = layout.layout_search["road_network_search"]
    assert "refinement_time_limit" in report["budget"]["exhaustion_reasons"]
    assert not report["joint_search"]["trace"]
