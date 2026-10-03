"""Concave sites need shorter roads with explicit, traversable gate connections."""
import json
from dataclasses import replace
from pathlib import Path

import pytest
from shapely.affinity import affine_transform
from shapely.geometry import LineString, Point

from openparkcad.generator import _layout_valid
from openparkcad.models import LayoutResult, site_from_dict
from openparkcad.road_network_config import SpacingSearchConfig
from openparkcad.road_network_search import apply_road_network_search
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.road_skeleton_geometry import derive_segment_polygon
from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import SIDE_WING_LOOP_VERSION, generate_parallel_ladder_skeletons
from tests.test_ladder_rotation import _transform_site

FIXTURES = Path(__file__).parent / 'fixtures/generation_quality'


def load_site(name='rear_notch'):
    return site_from_dict(json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8')))


def test_concave_terminal_survives_spacing_and_has_declared_gate_connection():
    site = load_site()
    generated = generate_parallel_ladder_skeletons(site)
    assert generated.candidates
    assert generated.counts['terminal_attempts'] > 0
    assert generated.counts['terminal_fallback_retained'] == len(generated.candidates)
    assert generated.counts['generated'] == (generated.counts['rejected_geometry']
                                            + generated.counts['prefilter_passed'])
    expanded, _ = expand_spacing_candidates(site, generated, SpacingSearchConfig(enabled=True))
    assert len(expanded.candidates) > len(generated.candidates)
    assert any(c.aisle_count == 3 for c in expanded.candidates)
    for candidate in expanded.candidates:
        skeleton = candidate.skeleton
        assert not validate_skeleton(skeleton, site=site)
        loop = skeleton.source.get('topology_variant') == SIDE_WING_LOOP_VERSION
        terminal = 54.0 if loop else 35.0
        assert skeleton.source['terminal_u'] == pytest.approx(terminal)
        parks = [s for s in skeleton.segments if s.role == 'parking_aisle']
        assert all(s.centerline[-1][1] == pytest.approx(terminal) for s in parks)
        assert all(s.width == site.aisle_width for s in skeleton.segments)
        if loop:
            assert candidate.aisle_count == 2
            assert {'S-LOOP-0', 'S-LOOP-1', 'S-RETURN-0', 'S-RETURN-1'} <= {s.id for s in skeleton.segments}
        if candidate.aisle_count == 3:
            middle = next(s for s in parks if s.id == 'S-PARK-1')
            throat = next(s for s in skeleton.segments if s.id == 'S-THROAT')
            assert middle.start_node_id == throat.end_node_id
            declared = {(m.from_segment_id, m.to_segment_id) for m in skeleton.movements if m.allowed}
            assert (throat.id, middle.id) in declared
            assert (middle.id, throat.id) in declared


@pytest.mark.parametrize('angle', [17, 37, 143, 217, 323])
def test_concave_terminal_search_is_rigid_transform_consistent(angle):
    site = load_site()
    transformed, inverse = _transform_site(site, angle)
    original = generate_parallel_ladder_skeletons(site).candidates
    rotated = generate_parallel_ladder_skeletons(transformed).candidates
    assert original and len(rotated) == len(original)
    expected = {(c.aisle_count, c.policy): c for c in original}
    for candidate in rotated:
        before = expected[(candidate.aisle_count, candidate.policy)]
        roads = {s.id: LineString(s.centerline) for s in before.skeleton.segments}
        for segment in candidate.skeleton.segments:
            restored = affine_transform(LineString(segment.centerline), inverse)
            assert restored.hausdorff_distance(roads[segment.id]) < 1e-7


@pytest.mark.parametrize('case', ['too_narrow', 'gate_barrier'])
def test_terminal_fallback_does_not_bypass_hard_geometry(case):
    assert not generate_parallel_ladder_skeletons(load_site(case)).candidates


def test_unfinished_candidate_report_keeps_terminal_provenance():
    from openparkcad.road_network_search import _incomplete_skeleton_row

    candidate = generate_parallel_ladder_skeletons(load_site()).candidates[0]
    report = _incomplete_skeleton_row(candidate)
    restored = json.loads(json.dumps(report))
    assert restored['terminal_u'] == pytest.approx(35.0)
    assert restored['incomplete'] and not restored['valid']


def test_shorter_fallbacks_do_not_crowd_out_existing_full_depth_solution():
    site = load_site('clipped_corner')
    all_candidates = generate_parallel_ladder_skeletons(site, config={'max_skeletons': 16}).candidates
    full = [c for c in all_candidates if 'terminal_u' not in c.skeleton.source]
    shorter = [c for c in all_candidates if 'terminal_u' in c.skeleton.source]
    assert full and shorter
    # Reproduce the misleading heuristic that previously displaced the 36-stall solution.
    assert max(c.prefilter_score for c in shorter) > max(c.prefilter_score for c in full)
    capped = generate_parallel_ladder_skeletons(site, config={'max_skeletons': 2}).candidates
    assert capped[0].skeleton.skeleton_id in {c.skeleton.skeleton_id for c in full}
    assert any('terminal_u' in c.skeleton.source for c in capped)


def test_offset_gate_overlap_has_explicit_merge_without_merging_distinct_nodes():
    site = load_site('fresh_taper113')
    candidates = generate_parallel_ladder_skeletons(site).candidates
    three = next(c for c in candidates if c.aisle_count == 3)
    assert not validate_skeleton(three.skeleton, site=site)
    nodes = {n.id: n for n in three.skeleton.nodes}
    assert nodes['N-GATE'].point != nodes['N-A1-NEAR'].point
    moves = {(m.from_segment_id, m.to_segment_id): m for m in three.skeleton.movements}
    assert moves[('S-THROAT', 'S-PARK-1')].movement_kind == 'merge'
    assert moves[('S-PARK-1', 'S-THROAT')].movement_kind == 'diverge'


@pytest.mark.parametrize('offset', [1.0, 3.0, 5.9, 6.1])
@pytest.mark.parametrize('angle', [0, 37])
def test_offset_connection_is_declared_only_inside_shared_pavement(offset, angle):
    path = FIXTURES.parent / 'spacing_search/deeper_rectangle.json'
    site = site_from_dict(json.loads(path.read_text(encoding='utf-8')))
    entrance = site.entrances[0]
    site = replace(site, entrances=[replace(entrance, center=(entrance.center[0] + offset, entrance.center[1]))])
    site, _ = _transform_site(site, angle)
    candidates = generate_parallel_ladder_skeletons(site, config={'max_parallel_aisles': 3, 'max_skeletons': 16})
    skeleton = next(c.skeleton for c in candidates.candidates if c.aisle_count == 3 and c.policy == 'both_ends')
    assert not validate_skeleton(skeleton, site=site)
    segments = {s.id: s for s in skeleton.segments}
    nodes = {n.id: n for n in skeleton.nodes}
    throat = derive_segment_polygon(segments['S-THROAT'])
    parking = derive_segment_polygon(segments['S-PARK-1'])
    links = [m for m in skeleton.movements if {m.from_segment_id, m.to_segment_id} == {'S-THROAT', 'S-PARK-1'}]
    assert bool(links) == (throat.intersection(parking).area > 1e-4)
    for movement in links:
        junction = Point(nodes[movement.via_node_id].point)
        assert throat.buffer(1e-7).covers(junction)
        assert parking.buffer(1e-7).covers(junction)


@pytest.mark.parametrize('case,minimum', [('rear_notch', 18), ('fresh_taper113', 28), ('clipped_corner', 36)])
def test_concave_site_official_search_retains_complete_verified_journeys(case, minimum):
    site = load_site(case)
    result = apply_road_network_search(site, LayoutResult(site=site, stalls=[]))
    assert _layout_valid(result)
    assert result.stall_count >= minimum
    assert result.road_traversal_validation['status'] == 'passed'
    assert result.road_traversal_validation['stall_coverage'] == result.stall_count
    assert result.site.vehicle == site.vehicle
    assert result.site.stall == site.stall
    search = result.layout_search['road_network_search']
    if case == 'rear_notch':
        assert search['counts']['terminal_attempts'] > 0
        assert search['counts']['terminal_fallback_retained'] > 0
        assert all(row['terminal_u'] == pytest.approx(54.0 if row.get('topology_variant') == SIDE_WING_LOOP_VERSION
                                                     else 35.0) for row in search['skeletons'])
