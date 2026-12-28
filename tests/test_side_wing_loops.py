"""Empty shortened catalogs need complete circulation through side wings."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path

import pytest
from shapely.affinity import affine_transform
from shapely.geometry import LineString

from openparkcad.generator import _layout_valid
from openparkcad.models import LayoutResult, site_from_dict
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.road_network_search import apply_road_network_search
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import SIDE_WING_LOOP_VERSION, generate_parallel_ladder_skeletons
from tests.test_ladder_rotation import _transform_site

FIXTURES = Path(__file__).parent / "fixtures/generation_shapes_v3"


def _site(name="deep_rear_court"):
    return site_from_dict(json.loads((FIXTURES / f"{name}.json").read_text()))


@pytest.mark.parametrize("angle", [0, 23, 137])
def test_loop_roads_and_spacing_are_rigid_transform_invariant(angle):
    original = _site()
    transformed, inverse = _transform_site(original, angle)
    config = parse_road_network_mapping(original.optimization["road_network"])
    variants = []
    for site in (original, transformed):
        generated = generate_parallel_ladder_skeletons(site)
        assert len(generated.candidates) <= config.max_skeletons
        assert generated.candidates[0].skeleton.source["topology_variant"] == SIDE_WING_LOOP_VERSION
        expanded, _ = expand_spacing_candidates(site, generated, config.spacing_search)
        loops = [c for c in expanded.candidates if c.skeleton.source.get("topology_variant") == SIDE_WING_LOOP_VERSION]
        assert len(loops) == config.spacing_search.max_variants
        for candidate in loops:
            assert not validate_skeleton(candidate.skeleton, site=site)
            assert all(segment.width == site.aisle_width for segment in candidate.skeleton.segments)
            assert sum(s.role == "parking_aisle" for s in candidate.skeleton.segments) == 2
            assert {"S-RETURN-0", "S-RETURN-1", "S-LOOP-0", "S-LOOP-1"} <= {s.id for s in candidate.skeleton.segments}
        variants.append(loops)
    for before, after in zip(*variants):
        expected = {s.id: LineString(s.centerline) for s in before.skeleton.segments}
        for segment in after.skeleton.segments:
            assert affine_transform(LineString(segment.centerline), inverse).hausdorff_distance(expected[segment.id]) < 1e-7


@pytest.mark.parametrize("name", ["narrow_strip", "gate_blocked"])
def test_loop_fallback_cannot_bypass_hard_geometry(name):
    assert not generate_parallel_ladder_skeletons(_site(name)).candidates


def test_loop_fallback_respects_parking_aisle_cap():
    assert not generate_parallel_ladder_skeletons(_site(), config={"max_parallel_aisles": 1}).candidates


@pytest.mark.parametrize("angle", [0, 23])
def test_deep_courtyard_official_search_requires_complete_retained_journeys(angle):
    site = _site()
    # This checks complete-journey semantics, including coverage instrumentation.
    # The frozen corpus independently checks unchanged 120/60-second product budgets.
    optimization = deepcopy(site.optimization)
    optimization["road_network"]["refinement_budget_seconds"] = 300
    optimization["road_network"]["repair"]["time_budget_seconds"] = 180
    site = replace(site, optimization=optimization)
    if angle:
        site, _ = _transform_site(site, angle)
    layout = apply_road_network_search(site, LayoutResult(site=site, stalls=[]))
    assert _layout_valid(layout)
    assert layout.stall_count >= 15
    assert layout.road_traversal_validation["stall_coverage"] == layout.stall_count
    assert layout.road_traversal_validation["pose_graph"]["entry_to_exit_reachable"]
    assert layout.site.vehicle == site.vehicle and layout.site.stall == site.stall
    rows = layout.layout_search["road_network_search"]["skeletons"]
    assert any(row.get("topology_variant") == SIDE_WING_LOOP_VERSION and row["valid"] for row in rows)
    assert all(row.get("topology_variant") == SIDE_WING_LOOP_VERSION for row in rows
               if row["skeleton_id"] == layout.site.metadata["skeleton_id"])
