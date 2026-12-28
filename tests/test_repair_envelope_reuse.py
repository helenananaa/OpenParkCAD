"""Exact shape reuse must never reuse collision acceptance or leak between invocations."""
from dataclasses import replace

import pytest
from shapely.geometry import Polygon, box

import openparkcad.swept_path as swept
from openparkcad.vehicle_kinematics import VehiclePose, arc_motion, simulate_bicycle_path, straight_motion
from tests.road_traversal_support import design_vehicle

@pytest.mark.parametrize('heading',[0,37,90,271])
def test_repeated_shapes_are_byte_identical_and_scope_isolated(heading):
    vehicle=design_vehicle()
    motion=simulate_bicycle_path(vehicle,VehiclePose(20,-10,heading),(arc_motion(vehicle,45,radius=8),))
    assert motion.valid
    original=swept.conservative_swept_envelope(vehicle,motion.poses)
    with swept._swept_envelope_scope() as memo:
        first=swept.conservative_swept_envelope(vehicle,motion.poses)
        second=swept.conservative_swept_envelope(vehicle,motion.poses)
        assert first is second and first.wkb==original.wkb
        assert memo.hits==1 and memo.misses==1
    assert swept._swept_envelope_memo.get() is None
    with swept._swept_envelope_scope() as fresh:
        assert swept.conservative_swept_envelope(vehicle,motion.poses).wkb==original.wkb
        assert fresh.hits==0 and fresh.misses==1

def test_cached_shape_still_simulates_and_rechecks_changed_boundary_obstacles(monkeypatch):
    vehicle=design_vehicle()
    args=(vehicle,VehiclePose(0,0,0),(straight_motion(6),))
    scenarios=[(box(-20,-20,30,20),[]),
               (box(-20,-20,30,20),[box(4,-1,5,1)]),
               (box(-20,-20,4,20),[]),
               (Polygon(box(-20,-20,30,20).exterior.coords,[box(4,-1,5,1).exterior.coords]),[])]
    references=[swept.validate_swept_path(*args,boundary=b,obstacles=o) for b,o in scenarios]
    simulate=swept.simulate_bicycle_path
    calls=[]
    def simulation(*args,**kwargs):
        calls.append(1)
        return simulate(*args,**kwargs)
    monkeypatch.setattr(swept,'simulate_bicycle_path',simulation)
    with swept._swept_envelope_scope() as memo:
        for (boundary,obstacles),old in zip(scenarios,references,strict=True):
            new=swept.validate_swept_path(*args,boundary=boundary,obstacles=obstacles)
            assert (new.valid,new.reason,new.colliding_obstacle_indices)==(old.valid,old.reason,old.colliding_obstacle_indices)
            assert new.envelope.wkb==old.envelope.wkb and new.kinematics==old.kinematics
        assert len(calls)==4 and memo.hits==3

@pytest.mark.parametrize('field,value',[('width',2.1),('length',5.0),('swept_path_margin',.5),
                                       ('wheelbase',2.7)])
def test_vehicle_shape_changes_invalidate_exact_cache(field,value):
    vehicle=design_vehicle(front_overhang=None,rear_overhang=None)
    poses=(VehiclePose(0,0,0),VehiclePose(3,0,0))
    changed=replace(vehicle,**{field:value})
    expected=swept.conservative_swept_envelope(changed,poses)
    with swept._swept_envelope_scope() as memo:
        swept.conservative_swept_envelope(vehicle,poses)
        actual=swept.conservative_swept_envelope(changed,poses)
        assert actual.wkb==expected.wkb and memo.hits==0 and memo.misses==2

def test_trajectory_mutation_signed_zero_and_builder_mode_do_not_alias():
    vehicle=design_vehicle()
    poses=[VehiclePose(0.,0.,0.),VehiclePose(3.,0.,0.)]
    with swept._swept_envelope_scope() as memo:
        first=swept.conservative_swept_envelope(vehicle,poses)
        poses[1]=VehiclePose(4.,0.,0.)
        second=swept.conservative_swept_envelope(vehicle,poses)
        assert first.area!=second.area
        poses[0]=VehiclePose(-0.,0.,0.)
        swept.conservative_swept_envelope(vehicle,poses)
        swept.conservative_swept_envelope(vehicle,poses,_straight_motion=True)
        assert memo.hits==0 and memo.misses==4

def test_lru_bound_nested_scope_and_exception_restore_context():
    vehicle=design_vehicle()
    with swept._swept_envelope_scope(max_entries=2) as outer:
        for distance in [1,2,3]:
            swept.conservative_swept_envelope(vehicle,(VehiclePose(0,0,0),VehiclePose(distance,0,0)))
        assert len(outer.entries)==2 and outer.evictions==1
        with pytest.raises(ValueError):
            with swept._swept_envelope_scope() as inner:
                swept.conservative_swept_envelope(replace(vehicle,width=-1),(VehiclePose(0,0,0),))
        assert not inner.entries and swept._swept_envelope_memo.get() is outer
    assert swept._swept_envelope_memo.get() is None

def test_repair_entry_point_owns_and_resets_scope(monkeypatch):
    import openparkcad.ladder_repair as repair
    from openparkcad.models import LayoutResult
    from openparkcad.road_network_config import RepairConfig
    from tests.road_traversal_support import through_layout
    original=repair.parse_traversal_policy
    seen=[]
    def policy(site):
        seen.append(swept._swept_envelope_memo.get())
        return original(site)
    monkeypatch.setattr(repair,'parse_traversal_policy',policy)
    layout=through_layout()
    repair.repair_ladder_layout(LayoutResult(site=layout.site,stalls=[]),RepairConfig(enabled=False))
    assert seen[0] is not None and swept._swept_envelope_memo.get() is None
