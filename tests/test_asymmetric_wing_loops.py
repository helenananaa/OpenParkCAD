"""Unequal wings retain exact site, aisle-cap and complete-journey gates."""
from dataclasses import replace
from copy import deepcopy

import pytest
from shapely.affinity import affine_transform
from shapely.geometry import LineString

from openparkcad.generator import _layout_valid
from openparkcad.models import LayoutResult
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.road_network_search import apply_road_network_search
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import (
    ASYMMETRIC_WING_LOOP_VERSION, generate_parallel_ladder_skeletons,
)
from tests.test_ladder_rotation import _transform_site
from tests.test_side_wing_loops import _site


def _loops(site, **config):
    generation = generate_parallel_ladder_skeletons(site, config=config or None)
    return generation, [c for c in generation.candidates
                        if c.skeleton.source.get("topology_variant") == ASYMMETRIC_WING_LOOP_VERSION]


@pytest.mark.parametrize("name", ["stepped_left", "stepped_right"])
@pytest.mark.parametrize("angle", [0, 23, 137])
def test_independent_depths_spacing_and_return_parking_rotate_together(name, angle):
    original = _site(name)
    transformed, inverse = _transform_site(original, angle)
    config = parse_road_network_mapping(original.optimization["road_network"])
    variants = []
    for site in (original, transformed):
        generated, loops = _loops(site)
        assert len(loops) == 1 and len(generated.candidates) <= config.max_skeletons
        loop = loops[0]
        assert sorted(loop.skeleton.source["wing_terminal_us"]) == pytest.approx([28, 54])
        assert loop.aisle_count == 3
        expanded, _ = expand_spacing_candidates(site, generated, config.spacing_search)
        wing_variants = [c for c in expanded.candidates
                         if c.skeleton.source.get("topology_variant") == ASYMMETRIC_WING_LOOP_VERSION]
        assert len(wing_variants) == config.spacing_search.max_variants
        for candidate in wing_variants:
            assert not validate_skeleton(candidate.skeleton, site=site)
            assert candidate.aisle_count == sum(s.role == "parking_aisle" for s in candidate.skeleton.segments) == 3
            assert all(s.width == site.aisle_width for s in candidate.skeleton.segments)
            assert sorted(candidate.skeleton.source["wing_terminal_us"]) == pytest.approx([28, 54])
            assert {"S-LOOP-0", "S-LOOP-1", "S-RETURN-0", "S-RETURN-1"} <= {s.id for s in candidate.skeleton.segments}
        variants.append(wing_variants)
    for before, after in zip(*variants):
        expected = {s.id: LineString(s.centerline) for s in before.skeleton.segments}
        for segment in after.skeleton.segments:
            assert affine_transform(LineString(segment.centerline), inverse).hausdorff_distance(expected[segment.id]) < 1e-7


@pytest.mark.parametrize("cap", [1, 2, 3, 4])
def test_actual_parking_roads_obey_override_cap(cap):
    site = _site("stepped_left")
    generation, loops = _loops(site, max_parallel_aisles=cap)
    for candidate in generation.candidates:
        assert candidate.aisle_count == sum(s.role == "parking_aisle" for s in candidate.skeleton.segments) <= cap
    if cap == 1:
        assert not generation.candidates
    elif cap >= 3:
        assert loops and loops[0].skeleton.source["parking_return_ids"]


def test_one_seed_cap_preserves_nonempty_incumbent():
    generation, loops = _loops(_site("stepped_left"), max_skeletons=1)
    assert len(generation.candidates) == 1 and not loops


@pytest.mark.parametrize("name", ["narrow_strip", "gate_blocked"])
def test_asymmetric_proposals_cannot_bypass_hard_geometry(name):
    generation, loops = _loops(_site(name))
    assert not generation.candidates and not loops


def test_complete_search_retains_only_fully_validated_stalls():
    site = _site("stepped_left")
    # This checks complete-journey semantics under coverage instrumentation.
    # The source-frozen corpus separately measures the unchanged 120/60-second
    # product budgets; tracing must not turn this into a timing assertion.
    optimization = deepcopy(site.optimization)
    optimization["road_network"]["refinement_budget_seconds"] = 300
    optimization["road_network"]["repair"]["time_budget_seconds"] = 180
    site = replace(site, optimization=optimization)
    layout = apply_road_network_search(site, LayoutResult(site=site, stalls=[]))
    assert _layout_valid(layout) and layout.stall_count >= 35
    assert layout.road_traversal_validation["stall_coverage"] == layout.stall_count
    assert layout.road_traversal_validation["pose_graph"]["entry_to_exit_reachable"]
    assert layout.site.vehicle == site.vehicle and layout.site.stall == site.stall
    rows = layout.layout_search["road_network_search"]["skeletons"]
    assert any(r.get("topology_variant") == ASYMMETRIC_WING_LOOP_VERSION and r["valid"] for r in rows)


def test_disabling_spacing_keeps_search_dimension_contract():
    site = _site("stepped_left")
    generation, loops = _loops(site)
    config = parse_road_network_mapping(site.optimization["road_network"])
    expanded, report = expand_spacing_candidates(site, generation, replace(config.spacing_search, enabled=False))
    assert expanded is generation and report is None and loops


@pytest.mark.parametrize("phases", [(0.0,), (0.0, .5, .75)])
def test_clearance_first_schedule_obeys_explicit_phase_choices(phases):
    site = _site("stepped_left")
    generation, loops = _loops(site)
    config = parse_road_network_mapping(site.optimization["road_network"])
    expanded, report = expand_spacing_candidates(site, generation,
                                                 replace(config.spacing_search, stall_start_phases=phases))
    loop_candidates = [c for c in expanded.candidates
                       if c.skeleton.source.get("topology_variant") == ASYMMETRIC_WING_LOOP_VERSION]
    assert all(c.skeleton.source.get("stall_start_phase", 0) in phases for c in loop_candidates)
    if phases == (0.0,):
        assert loop_candidates[0].skeleton.skeleton_id == loops[0].skeleton.skeleton_id
        assert "asymmetric_wing_seed_schedule" not in report
    else:
        assert loop_candidates[0].skeleton.source["stall_start_phase"] == .5
        assert loop_candidates[0].skeleton.source["stall_gap_m"] > 0
        assert loop_candidates[0].skeleton.source["inter_aisle_gap_m"] == 0
        assert report["asymmetric_wing_seed_schedule"] == "configured_clearance_phase_first-1"
