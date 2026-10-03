"""Straight simplification keeps sampled footprint coverage and collision decisions."""
from dataclasses import replace

import pytest
from shapely.affinity import rotate, translate
from shapely.geometry import Polygon, box

import openparkcad.swept_path as swept
from openparkcad.vehicle_kinematics import VehiclePose, arc_motion, simulate_bicycle_path, straight_motion
from tests.road_traversal_support import design_vehicle

@pytest.mark.parametrize('heading',[0,37,61,90,179,271])
@pytest.mark.parametrize('distances',[(0,), (12,), (6,-9,4)])
@pytest.mark.parametrize('margin',[0,.3])
def test_straight_union_geometry_covers_all_intermediate_extrema(heading,distances,margin):
    vehicle=replace(design_vehicle(),swept_path_margin=margin)
    result=simulate_bicycle_path(vehicle,VehiclePose(211,-81,heading),
                                 tuple(straight_motion(d) for d in distances))
    assert result.valid
    old=swept.conservative_swept_envelope(vehicle,result.poses)
    new=swept.conservative_swept_envelope(vehicle,result.poses,_straight_motion=True)
    assert new.symmetric_difference(old).area < 1e-6
    for pose in result.poses:
        assert swept.vehicle_footprint(vehicle,pose).difference(new).area < 1e-7
    assert old.difference(new).area < 1e-7

@pytest.mark.parametrize('heading',[0,37,61,90,179,271])
@pytest.mark.parametrize('scenario',['clear','collision','outside','hole'])
def test_fast_validation_matches_original_union_collision_decisions(monkeypatch,heading,scenario):
    vehicle=design_vehicle()
    boundary=box(-20,-20,30,20)
    obstacles=[box(25,15,26,16)]
    if scenario=='collision':
        obstacles += [box(4,-1,5,1)]
    elif scenario=='outside':
        boundary=box(-20,-20,4,20)
    elif scenario=='hole':
        boundary=Polygon(boundary.exterior.coords,[box(4,-1,5,1).exterior.coords])
    def transform(geometry):
        return translate(rotate(geometry,heading,origin=(0,0)),xoff=211,yoff=-81)
    kwargs={'boundary':transform(boundary),'obstacles':[transform(g) for g in obstacles]}
    args=(vehicle,VehiclePose(211,-81,heading),(straight_motion(6),straight_motion(-2)))
    new=swept.validate_swept_path(*args,**kwargs)
    original=swept.conservative_swept_envelope
    def reference(*args,**kwargs):
        kwargs.pop('_straight_motion',None)
        return original(*args,**kwargs)
    monkeypatch.setattr(swept,'conservative_swept_envelope',reference)
    old=swept.validate_swept_path(*args,**kwargs)
    assert (new.valid,new.reason,new.colliding_obstacle_indices)==(old.valid,old.reason,old.colliding_obstacle_indices)
    assert new.kinematics==old.kinematics
    assert new.envelope.symmetric_difference(old.envelope).area < 1e-6

def test_curved_motion_keeps_pairwise_union_and_straight_skips_it(monkeypatch):
    original=swept.unary_union
    unions=[]
    def union(slabs):
        unions.append(len(slabs))
        return original(slabs)
    monkeypatch.setattr(swept,'unary_union',union)
    vehicle=design_vehicle()
    start=VehiclePose(0,0,0)
    straight=swept.validate_swept_path(vehicle,start,(straight_motion(8),))
    assert straight.valid and not unions
    curved=swept.validate_swept_path(vehicle,start,(arc_motion(vehicle,45,radius=8),))
    assert curved.valid and len(unions)==1
