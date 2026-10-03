"""Dedicated exit gates require actual pavement and explicit port movements."""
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
FIXTURE = Path(__file__).parent/'fixtures/dedicated_exit/separate_entry_exit.json'

def site():
    return site_from_dict(json.loads(FIXTURE.read_text(encoding='utf-8')))

def test_exit_has_real_port_pavement_and_declared_outbound_movement():
    current = site()
    generated = parallel_ladder.generate_parallel_ladder_skeletons(current)
    assert generated.candidates
    expanded, _ = expand_spacing_candidates(current,generated,SpacingSearchConfig(enabled=True))
    assert len(expanded.candidates) > len(generated.candidates)
    for candidate in expanded.candidates:
        skeleton = candidate.skeleton
        assert not validate_skeleton(skeleton,site=current)
        assert 'east-exit' in skeleton.entrance_ids
        assert tuple(skeleton.source['connected_exit_ids']) == ('east-exit',)
        assert _incomplete_skeleton_row(candidate)['connected_exit_ids'] == ['east-exit']
        port = next(n for n in skeleton.nodes if n.source_id == 'east-exit')
        assert port.point == current.entrances[1].center
        exits = [s for s in skeleton.segments if s.role == 'exit']
        assert len(exits) == 1 and exits[0].end_node_id == port.id
        assert exits[0].directionality == 'one_way'
        assert exits[0].width == current.aisle_width
        assert any(m.to_segment_id == exits[0].id and m.from_segment_id != exits[0].id for m in skeleton.movements)
        assert any(m.movement_kind == 'exit' and m.via_node_id == port.id for m in skeleton.movements)
        layout = layout_from_skeleton(current,skeleton)
        aisle = next(a for a in layout.aisles if a.id == exits[0].id)
        assert aisle.connected_to_entrance_id == 'east-exit'
        assert aisle.angle_degrees % 360 == pytest.approx((current.entrances[1].heading_degrees+180) % 360)

def test_gate_input_order_preserves_the_same_physical_skeleton():
    current = site()
    before = parallel_ladder.generate_parallel_ladder_skeletons(current).candidates
    after = parallel_ladder.generate_parallel_ladder_skeletons(replace(current,entrances=list(reversed(current.entrances)))).candidates
    assert before and [c.skeleton.skeleton_id for c in before] == [c.skeleton.skeleton_id for c in after]

@pytest.mark.parametrize('angle',[17,37,143,217,323])
def test_exit_connection_is_rigid_transform_consistent(angle):
    current = site()
    moved,inverse = _transform_site(current,angle,offset=(1e6,-2e6))
    before = parallel_ladder.generate_parallel_ladder_skeletons(current).candidates
    after = parallel_ladder.generate_parallel_ladder_skeletons(moved).candidates
    assert before and len(before) == len(after)
    expected = {(c.aisle_count,c.policy):c for c in before}
    for candidate in after:
        roads = {s.id:LineString(s.centerline) for s in expected[(candidate.aisle_count,candidate.policy)].skeleton.segments}
        for segment in candidate.skeleton.segments:
            assert affine_transform(LineString(segment.centerline),inverse).hausdorff_distance(roads[segment.id]) < 1e-7
        exit_aisle = next(a for a in layout_from_skeleton(moved,candidate.skeleton).aisles if a.role == 'exit')
        expected_heading = (moved.entrances[1].heading_degrees+180) % 360
        assert exit_aisle.angle_degrees % 360 == pytest.approx(expected_heading,abs=1e-7)

def test_blocked_exit_does_not_get_a_fictional_connection():
    current = replace(site(),obstacles=[[(48,0),(50,0),(50,70),(48,70)]])
    generated = parallel_ladder.generate_parallel_ladder_skeletons(current)
    assert all('east-exit' not in c.skeleton.entrance_ids for c in generated.candidates)
