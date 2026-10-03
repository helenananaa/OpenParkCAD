"""Flared turns must retain real narrow gate width and declared one-way flow."""
from dataclasses import replace
import json
from pathlib import Path
import pytest
from shapely.geometry import Polygon
from openparkcad.models import site_from_dict
from openparkcad.road_skeleton_geometry import derive_segment_polygon
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons
from tests.test_ladder_rotation import _transform_site

def site(width=4, *, shared=False):
    current=site_from_dict(json.loads((Path(__file__).parent/'fixtures/dedicated_exit/separate_entry_exit.json').read_text()))
    gates=[replace(g,width=width,mode='shared' if shared else 'exit_only',
                   allowed_movements=('enter','exit') if shared else ('exit',))
           if g.mode=='exit_only' else g for g in current.entrances]
    return replace(current,entrances=gates)

@pytest.mark.parametrize('angle',[0,37,134,323])
def test_flared_exit_has_wide_internal_turn_and_real_narrow_gate(angle):
    current, _=_transform_site(site(),angle,offset=(20,-30))
    generated=generate_parallel_ladder_skeletons(current)
    connected=[c.skeleton for c in generated.candidates if c.skeleton.source.get('connected_exit_ids')]
    assert connected
    for skeleton in connected:
        assert not validate_skeleton(skeleton,site=current)
        roads=[s for s in skeleton.segments if s.role=='exit']
        assert len(roads)==2 and all(s.directionality=='one_way' for s in roads)
        approach=next(s for s in roads if s.width==current.aisle_width)
        throat=next(s for s in roads if s.width==current.entrances[1].width)
        port=next(n for n in skeleton.nodes if n.source_id=='east-exit')
        assert port.point==pytest.approx(current.entrances[1].center,rel=0,abs=1e-9)
        assert throat.end_node_id==port.id and approach.end_node_id==throat.start_node_id
        assert approach.parking_sides==throat.parking_sides==('none',)
        assert Polygon(current.boundary).buffer(1e-8).covers(derive_segment_polygon(approach))
        assert any(m.from_segment_id==approach.id and m.to_segment_id==throat.id
                   and m.movement_kind=='straight' for m in skeleton.movements)
        assert any(m.to_segment_id==approach.id and m.from_segment_id!=approach.id for m in skeleton.movements)
        assert any(m.movement_kind=='exit' and m.via_node_id==port.id
                   and m.from_segment_id==throat.id for m in skeleton.movements)
        assert skeleton.source['exit_connection_version']=='dedicated-exit-flared-1'

@pytest.mark.parametrize('width',[2.4,1.0])
def test_exit_below_vehicle_envelope_width_is_not_connected(width):
    generated=generate_parallel_ladder_skeletons(site(width))
    assert all(not c.skeleton.source.get('connected_exit_ids') for c in generated.candidates)

def test_shared_narrow_gate_keeps_existing_two_way_width_rule():
    generated=generate_parallel_ladder_skeletons(site(shared=True))
    assert all(not c.skeleton.source.get('connected_shared_gate_ids') for c in generated.candidates)

def test_narrow_exit_without_declared_vehicle_is_not_inferred():
    generated=generate_parallel_ladder_skeletons(replace(site(),vehicle=None))
    assert all(not c.skeleton.source.get('connected_exit_ids') for c in generated.candidates)

def test_narrow_exit_with_articulated_vehicle_is_not_inferred():
    current=site()
    generated=generate_parallel_ladder_skeletons(replace(current,vehicle=replace(current.vehicle,configuration='articulated')))
    assert all(not c.skeleton.source.get('connected_exit_ids') for c in generated.candidates)


def test_narrow_exit_fallback_when_wide_gate_ray_cannot_connect():
    current=site_from_dict(json.loads((Path(__file__).parent/'fixtures/exit_admission/usable_exit_third.json').read_text()))
    current=replace(current,entrances=[replace(g,heading_degrees=0) if g.id=='z-east-open' else g
                                      for g in current.entrances])
    generated=generate_parallel_ladder_skeletons(current)
    assert generated.candidates
    for candidate in generated.candidates:
        skeleton=candidate.skeleton
        assert not validate_skeleton(skeleton,site=current)
        connected=skeleton.source.get('connected_exit_ids')
        assert connected and 'z-east-open' not in connected
        assert set(connected) <= {'a-west-narrow','b-north-narrow'}
        assert skeleton.source['exit_connection_version']=='dedicated-exit-flared-1'
