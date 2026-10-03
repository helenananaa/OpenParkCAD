"""Unavailable exits must not consume the successful connection allowance."""
from dataclasses import replace
import json
from pathlib import Path

import pytest
from shapely.affinity import affine_transform
from shapely.geometry import LineString

from openparkcad.models import site_from_dict
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.topology_generators import parallel_ladder
from tests.test_ladder_rotation import _transform_site

assert Path(parallel_ladder.__file__).resolve().parents[2] == Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent/'fixtures/exit_admission'

def site(name='usable_exit_third'):
    return site_from_dict(json.loads((FIXTURES/(name+'.json')).read_text(encoding='utf-8')))

def candidates(current):
    result = parallel_ladder.generate_parallel_ladder_skeletons(current)
    assert result.candidates
    assert all(not validate_skeleton(c.skeleton,site=current) for c in result.candidates)
    return result.candidates

def key(candidate):
    return candidate.aisle_count,candidate.policy,candidate.axis_degrees

def test_narrow_exits_before_usable_gate_preserve_the_same_road_geometry():
    before = {key(c):c.skeleton for c in candidates(site('usable_exit_first'))}
    after = candidates(site())
    assert set(before) == {key(c) for c in after}
    for candidate in after:
        skeleton = candidate.skeleton
        assert tuple(skeleton.source['connected_exit_ids']) == ('z-east-open',)
        assert skeleton.source['exit_connection_version'] == 'dedicated-exit-ray-2'
        expected = {s.id:LineString(s.centerline) for s in before[key(candidate)].segments}
        assert set(expected) == {s.id for s in skeleton.segments}
        assert all(LineString(s.centerline).hausdorff_distance(expected[s.id]) < 1e-9 for s in skeleton.segments)

def test_unconnectable_rays_do_not_exhaust_the_connection_allowance():
    current = site()
    gates = [replace(g,width=10,heading_degrees=(180 if g.id.startswith('a-') else 90))
             if g.id.startswith(('a-','b-')) else g for g in current.entrances]
    current = replace(current,entrances=gates)
    for candidate in candidates(current):
        assert tuple(candidate.skeleton.source['connected_exit_ids']) == ('z-east-open',)
        assert {n.source_id for n in candidate.skeleton.nodes if n.kind == 'entrance_port'} == {'south-gate','z-east-open'}

def test_successful_exit_connections_remain_capped_at_two():
    current = site()
    gates = [replace(g,width=10) if g.id.startswith('a-') else
             replace(g,width=10,center=(56,45.5),heading_degrees=180) if g.id.startswith('b-') else g
             for g in current.entrances]
    current = replace(current,entrances=gates)
    for candidate in candidates(current):
        skeleton = candidate.skeleton
        assert len([s for s in skeleton.segments if s.role == 'exit']) == 2
        assert tuple(skeleton.source['connected_exit_ids']) == ('a-west-narrow','b-north-narrow')

@pytest.mark.parametrize('angle',[37,113,217,323])
def test_third_usable_exit_remains_consistent_under_rigid_transform(angle):
    current = site()
    moved,inverse = _transform_site(current,angle,offset=(1e6,-2e6))
    before = { (c.aisle_count,c.policy):c.skeleton for c in candidates(current) }
    after = candidates(moved)
    assert len(before) == len(after)
    for candidate in after:
        skeleton = candidate.skeleton
        assert tuple(skeleton.source['connected_exit_ids']) == ('z-east-open',)
        expected = {s.id:LineString(s.centerline) for s in before[(candidate.aisle_count,candidate.policy)].segments}
        assert all(affine_transform(LineString(s.centerline),inverse).hausdorff_distance(expected[s.id]) < 1e-7
                   for s in skeleton.segments)
