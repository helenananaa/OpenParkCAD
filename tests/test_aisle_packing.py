"""Capacity objectives never substitute for complete site-interior journeys."""
from dataclasses import replace
from itertools import combinations
import json
from pathlib import Path

import pytest
from shapely import Polygon, box

from openparkcad.cli import main
from openparkcad.generator import generate_capacity_layout
from openparkcad.models import site_from_dict
from openparkcad.publication import official_layout_valid
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.road_network_search import _complete_journeys
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.topology_generators.aisle_packing import (
    _best_rows, _corridors, prioritize_clearance, refine_placements,
)
from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules
from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons
from tests.test_ladder_rotation import _transform_site

ROOT = Path(__file__).resolve().parents[1]


def site_for(name="clipped_corner"):
    raw = json.loads((ROOT / f"tests/fixtures/generation_quality/{name}.json").read_text(encoding="utf-8"))
    return site_from_dict(raw)


def test_weighted_packing_matches_exhaustive_search_for_every_lane_count():
    positions = [-13, -7, -4, 0, 2, 4, 11, 16, 19]
    weights = [(w, i) for i, w in enumerate([5, 10, 9, 6, 12, 3, 9, 14, 8])]
    pitch = 8
    expected = []
    for k in range(2, 6):
        choices = [seq for seq in combinations(range(len(positions)), k)
                   if all(positions[b] - positions[a] >= pitch for a, b in zip(seq, seq[1:]))]
        if choices:
            expected.append(max(tuple(sum(weights[i][col] for i in seq) for col in (0, 1)) for seq in choices))
    plans = list(_best_rows(positions, weights, pitch, 5))
    assert [plan[:2] for plan in plans] == expected
    for _, _, centers in plans:
        assert all(b - a >= pitch for a, b in zip(centers, centers[1:]))


def test_project_all_obstacles_not_just_the_two_end_sections():
    space = box(0, -40, 70, 40).difference(box(15, -25, 17, -9)).difference(box(44, 2, 45, 12))
    assert list(_corridors(space, 9, 64)) == [(-40, -25), (-9, 2), (12, 40)]
    assert list(_corridors(space, 18, 64)) == [(-40, 2), (12, 40)]


def shortlist(site):
    config = parse_road_network_mapping(site.optimization["road_network"])
    old = generate_parallel_ladder_skeletons(site)
    new, report = refine_placements(site, old, config, None)
    assert report["retained"] > 0 and len(new.candidates) <= config.max_skeletons
    assert new.candidates[0] is old.candidates[0]
    expanded, _ = expand_spacing_candidates(site, new, config.spacing_search,
                                             evaluation_limit=config.max_full_evaluations)
    ordered = prioritize_clearance(expanded.candidates)
    assert {id(c) for c in ordered} == {id(c) for c in expanded.candidates}
    assert len(ordered) == len(expanded.candidates)
    return next(c for c in ordered if "lane_centers_m" in c.skeleton.source)


@pytest.mark.parametrize("degrees", [17, 143])
def test_rotation_preserves_variable_lane_centers_and_outermost_stalls(degrees):
    site = site_for()
    rotated, _ = _transform_site(site, degrees, offset=(351.4, -510.2))
    before, after = shortlist(site), shortlist(rotated)
    assert not validate_skeleton(after.skeleton, site=rotated)
    assert before.skeleton.source["lane_centers_m"] == pytest.approx(after.skeleton.source["lane_centers_m"])
    original = build_and_select_ladder_modules(site, before.skeleton).selected_stalls
    moved = build_and_select_ladder_modules(rotated, after.skeleton).selected_stalls
    assert len(original) == len(moved) > 0


def test_expired_proposal_search_keeps_all_original_seeds():
    site = site_for()
    old = generate_parallel_ladder_skeletons(site)
    result, report = refine_placements(site, old, parse_road_network_mapping(site.optimization["road_network"]), 0)
    assert result is old and report["status"] == "incomplete"


def test_independent_rows_allow_nonuniform_road_gaps():
    site = site_for("interior_obstacle")
    candidate = shortlist(site)
    centers = candidate.skeleton.source["lane_centers_m"]
    gaps = [b - a for a, b in zip(centers, centers[1:])]
    assert min(gaps) >= site.aisle_width + 2 * site.stall.length
    assert max(gaps) - min(gaps) > 1e-4


def test_verified_capacity_retains_dimensions_rechecks_and_reports_pruned_bays():
    site = site_for("interior_obstacle")
    network = {**site.optimization["road_network"], "max_full_evaluations": 2}
    site = replace(site, optimization={**site.optimization, "road_network": network})
    result = generate_capacity_layout(site)
    assert official_layout_valid(result)
    assert result.site.vehicle == site.vehicle and result.site.stall == site.stall
    assert result.site.obstacle_specs == site.obstacle_specs
    checks = result.road_traversal_validation
    assert checks["status"] == "passed" and checks["stall_coverage"] == result.stall_count
    assert {j["stall_id"] for j in checks["journeys"] if j["valid"]} == {s.id for s in result.stalls}
    assert all(Polygon(s.polygon).area == pytest.approx(site.stall.width * site.stall.length)
               for s in result.stalls)
    report = result.layout_search["road_network_search"]
    assert report["counts"]["attempted_evaluations"] == 2
    assert report["objective"] == "verified_stalls_then_score"
    assert any(item["reason"] == "blocked_by_static_obstacle" for row in report["skeletons"]
               for item in row.get("repair", {}).get("removed_stalls", []))
    assert result.stall_count > 48
    for journeys in [checks["journeys"][:-1], [checks["journeys"][0]] * result.stall_count]:
        assert not _complete_journeys(replace(result, road_traversal_validation={**checks, "journeys": journeys}))


def test_outer_rows_are_distinct_variants_with_a_plain_road_fallback():
    site = site_for()
    cfg = parse_road_network_mapping(site.optimization["road_network"])
    new, _ = refine_placements(site, generate_parallel_ladder_skeletons(site), cfg, None)
    expanded, _ = expand_spacing_candidates(site, new, cfg.spacing_search, outer_rows=True)
    outer, plain = set(), set()
    for candidate in expanded.candidates:
        skeleton = candidate.skeleton
        if not skeleton.source.get("outer_rows"):
            plain.add(skeleton.skeleton_id)
            continue
        assert not validate_skeleton(skeleton, site=site)
        stalls = build_and_select_ladder_modules(site, skeleton).selected_stalls
        for stall in stalls:
            if stall.served_by_aisle_id in ("S-CROSS-ENTRY", "S-CROSS-FAR"):
                outer.add(skeleton.skeleton_id)
                assert stall.aisle_side == ("left" if stall.served_by_aisle_id == "S-CROSS-ENTRY" else "right")
    assert outer and plain and outer.isdisjoint(plain)


def test_no_vehicle_or_blocked_gate_cannot_fall_back_to_unverified_layout():
    site = site_for("gate_barrier")
    assert not official_layout_valid(generate_capacity_layout(site))
    with pytest.raises(ValueError, match="design vehicle"):
        generate_capacity_layout(replace(site, vehicle=None))


def test_cli_enables_journeys_and_exports_only_verified_geometry(tmp_path):
    raw = json.loads((ROOT / "examples/parallel_ladder_rect_site.json").read_text())
    raw["optimization"]["road_network"].update(max_skeletons=2, max_full_evaluations=1,
                                               refinement_budget_seconds=90)
    source = tmp_path / "site.json"
    original = json.dumps(raw)
    source.write_text(original)
    report = tmp_path / "report.json"
    assert main(["solve", str(source), "--maximize-parking", "--compact-report", "--report", str(report),
                 "--out", str(tmp_path / "plan.dxf"), "--preview", str(tmp_path / "plan.svg")]) == 0
    assert original == source.read_text()
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["road_traversal_validation"]["status"] == "passed"
    assert data["road_traversal_validation"]["stall_coverage"] == data["stall_count"] > 0
