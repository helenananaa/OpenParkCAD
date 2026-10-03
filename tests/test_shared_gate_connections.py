"""Shared secondary gates need real inbound and outbound road movements."""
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
from openparkcad.topology_generators import parallel_ladder
from openparkcad.topology_generators.ladder_layout import layout_from_skeleton
from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates
from tests.test_ladder_rotation import _transform_site

assert Path(parallel_ladder.__file__).resolve().parents[2] == Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent/'fixtures/shared_gate/shared_side_exit.json'

def site():
    return site_from_dict(json.loads(FIXTURE.read_text(encoding='utf-8')))

def check(current,candidates):
    assert candidates
    # The portfolio also retains unconnected incumbents; these contracts
    # inspect every shared-connected alternative, with incumbents tested separately.
    connected = [c for c in candidates if c.skeleton.source.get("connected_shared_gate_ids")]
    assert connected
    for candidate in connected:
        skeleton = candidate.skeleton
        assert not validate_skeleton(skeleton,site=current)
        assert tuple(skeleton.source['connected_shared_gate_ids']) == ('east-exit',)
        assert _incomplete_skeleton_row(candidate)['connected_shared_gate_ids'] == ['east-exit']
        road = next(s for s in skeleton.segments if s.source.get('generator') == 'shared-gate-ray-1')
        port = next(n for n in skeleton.nodes if n.source_id == 'east-exit')
        assert road.directionality == 'two_way' and road.role == 'main'
        assert road.width == current.aisle_width
        assert port.point == pytest.approx(current.entrances[1].center,rel=0,abs=1e-9)
        assert {m.movement_kind for m in skeleton.movements if m.via_node_id == port.id} == {'enter','exit'}
        assert any(m.from_segment_id == road.id and m.to_segment_id != road.id for m in skeleton.movements)
        assert any(m.to_segment_id == road.id and m.from_segment_id != road.id for m in skeleton.movements)
        layout = layout_from_skeleton(current,skeleton)
        aisle = next(a for a in layout.aisles if a.id == road.id)
        assert aisle.connected_to_entrance_id == 'east-exit' and aisle.directionality == 'two_way'
        assert aisle.angle_degrees % 360 == pytest.approx((current.entrances[1].heading_degrees+180)%360,abs=1e-7)

def test_shared_gate_has_two_way_road_and_both_real_port_movements():
    current = site()
    check(current,parallel_ladder.generate_parallel_ladder_skeletons(current).candidates)

def test_spacing_variants_preserve_shared_gate_and_both_directions():
    current = site()
    generated = parallel_ladder.generate_parallel_ladder_skeletons(current)
    expanded,_ = expand_spacing_candidates(current,generated,SpacingSearchConfig(enabled=True))
    assert len(expanded.candidates) > len(generated.candidates)
    check(current,expanded.candidates)

@pytest.mark.parametrize('mode',['shared','entry_only'])
def test_secondary_gate_without_exit_permission_is_not_fabricated_as_exit(mode):
    current = site()
    current = replace(current,entrances=[current.entrances[0],replace(current.entrances[1],mode=mode,allowed_movements=('enter',))])
    generated = parallel_ladder.generate_parallel_ladder_skeletons(current)
    assert generated.candidates
    assert all('east-exit' not in candidate.skeleton.entrance_ids for candidate in generated.candidates)

@pytest.mark.parametrize('angle',[17,37,143,217])
def test_shared_throat_geometry_and_heading_survive_rigid_transform(angle):
    current = site()
    moved,inverse = _transform_site(current,angle,offset=(1e6,-2e6))
    before = {(c.aisle_count,c.policy,bool(c.skeleton.source.get("connected_shared_gate_ids"))):c.skeleton for c in parallel_ladder.generate_parallel_ladder_skeletons(current).candidates}
    after = parallel_ladder.generate_parallel_ladder_skeletons(moved).candidates
    check(moved,after)
    assert len(before) == len(after)
    for candidate in after:
        expected = {s.id:LineString(s.centerline) for s in before[(candidate.aisle_count,candidate.policy,bool(candidate.skeleton.source.get("connected_shared_gate_ids")))].segments}
        assert all(affine_transform(LineString(s.centerline),inverse).hausdorff_distance(expected[s.id]) < 1e-7
                   for s in candidate.skeleton.segments)
