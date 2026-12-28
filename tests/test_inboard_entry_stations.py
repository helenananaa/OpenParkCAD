"""A wide parking site behind a narrow neck needs a longer gate throat."""
from dataclasses import replace
import json
from pathlib import Path

import pytest
from shapely.affinity import affine_transform
from shapely.geometry import LineString

from openparkcad.models import site_from_dict
from openparkcad.road_network_config import SpacingSearchConfig
from openparkcad.road_network_search import _incomplete_skeleton_row
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons
from openparkcad.topology_generators import parallel_ladder
from tests.test_ladder_rotation import _transform_site

FIXTURE = Path(__file__).parent / 'fixtures/inboard_entry/entrance_neck.json'
assert Path(parallel_ladder.__file__).resolve().parents[2] == Path(__file__).resolve().parents[1]

def load_site():
    return site_from_dict(json.loads(FIXTURE.read_text(encoding='utf-8')))

def test_entry_cross_aisle_reaches_wide_site_and_spacing_preserves_throat():
    site = load_site()
    generated = generate_parallel_ladder_skeletons(site)
    assert generated.candidates
    assert generated.counts['entry_station_attempts'] > 0
    assert generated.counts['entry_station_retained'] == len(generated.candidates)
    assert generated.counts['generated'] == generated.counts['rejected_geometry'] + generated.counts['prefilter_passed']
    expanded, _ = expand_spacing_candidates(site, generated, SpacingSearchConfig(enabled=True))
    assert len(expanded.candidates) > len(generated.candidates)
    for candidate in expanded.candidates:
        skeleton = candidate.skeleton
        assert not validate_skeleton(skeleton, site=site)
        assert skeleton.source['entry_u'] >= 21.0
        assert skeleton.source['entry_station_version'] == 'boundary-inboard-entry-1'
        throat = next(s for s in skeleton.segments if s.id == 'S-THROAT')
        assert throat.centerline[0] == site.entrances[0].center
        assert throat.centerline[1][1] == pytest.approx(skeleton.source['entry_u'])
        assert all(s.width == site.aisle_width for s in skeleton.segments)
        assert _incomplete_skeleton_row(candidate)['entry_u'] == skeleton.source['entry_u']

@pytest.mark.parametrize('angle', [17, 37, 143, 217, 323])
def test_inward_entry_is_rigid_transform_consistent(angle):
    site = load_site()
    transformed, inverse = _transform_site(site, angle, offset=(1e6, -2e6))
    original = generate_parallel_ladder_skeletons(site).candidates
    rotated = generate_parallel_ladder_skeletons(transformed).candidates
    assert original and len(rotated) == len(original)
    before = {(c.aisle_count, c.policy): c for c in original}
    for candidate in rotated:
        expected = before[(candidate.aisle_count, candidate.policy)]
        roads = {s.id: LineString(s.centerline) for s in expected.skeleton.segments}
        assert candidate.skeleton.source['entry_u'] == pytest.approx(expected.skeleton.source['entry_u'], abs=1e-7)
        for segment in candidate.skeleton.segments:
            assert affine_transform(LineString(segment.centerline), inverse).hausdorff_distance(roads[segment.id]) < 1e-7

def test_inward_entry_honors_seed_and_aisle_caps():
    site = load_site()
    assert len(generate_parallel_ladder_skeletons(site, config={'max_skeletons': 1}).candidates) == 1
    assert not generate_parallel_ladder_skeletons(site, config={'max_parallel_aisles': 1}).candidates

def test_inward_entry_cannot_cross_a_blocked_neck():
    site = replace(load_site(), obstacles=[[(20.5, 10), (34.5, 10), (34.5, 12), (20.5, 12)]])
    assert not generate_parallel_ladder_skeletons(site).candidates
