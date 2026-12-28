"""A tight evaluation cap must reach another skeleton after one spacing try."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from openparkcad.generator import _layout_valid
from openparkcad.models import LayoutResult, site_from_dict
from openparkcad.road_network_search import apply_road_network_search
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.topology_generators.ladder_spacing import PHASE_SCHEDULE, SCHEDULE, expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons


FIXTURE = Path(__file__).parent / "fixtures/search_diversity/side_obstacles.json"


@pytest.mark.parametrize("zero_only", [False, True])
def test_spacing_expansion_reaches_second_skeleton_before_second_variant(zero_only):
    site = site_from_dict(json.loads(FIXTURE.read_text()))
    bases = generate_parallel_ladder_skeletons(site)
    assert len(bases.candidates) >= 2
    config = parse_road_network_mapping(site.optimization["road_network"]).spacing_search
    if zero_only:
        config = replace(config, stall_start_phases=(0.0,))
    expanded, report = expand_spacing_candidates(site, bases, config)
    assert report["candidate_schedule"] == (SCHEDULE if zero_only else PHASE_SCHEDULE)
    assert [candidate.skeleton.source.get("base_skeleton_id", candidate.skeleton.skeleton_id)
            for candidate in expanded.candidates[:3]] == [
        bases.candidates[0].skeleton.skeleton_id,
        bases.candidates[0].skeleton.skeleton_id,
        bases.candidates[1].skeleton.skeleton_id,
    ]
    if zero_only:
        assert expanded.candidates[3].skeleton.source["base_skeleton_id"] == bases.candidates[1].skeleton.skeleton_id


def test_cap_three_checks_another_skeleton_and_preserves_verified_incumbent():
    raw = json.loads(FIXTURE.read_text())
    raw["optimization"]["road_network"]["max_full_evaluations"] = 3
    site = site_from_dict(raw)
    result = apply_road_network_search(site, LayoutResult(site=site, stalls=[]))
    report = result.layout_search["road_network_search"]
    rows = report["skeletons"]
    assert report["counts"]["attempted_evaluations"] == 3
    assert rows[0]["repair"]["accepted"] is False
    assert rows[1]["valid"] is True
    assert rows[2]["valid"] is True
    assert rows[2]["spacing"] is None  # A distinct unmodified skeleton.
    assert rows[2]["skeleton_id"] != rows[0]["skeleton_id"]
    assert _layout_valid(result) and result.stall_count == 24
    assert result.road_traversal_validation["stall_coverage"] == result.stall_count
