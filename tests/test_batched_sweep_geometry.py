"""Batch GEOS construction must preserve the scalar conservative envelope."""
import math

import pytest
from shapely.geometry import GeometryCollection
from shapely.ops import unary_union

from openparkcad.swept_path import conservative_swept_envelope, vehicle_footprint
from openparkcad.vehicle_kinematics import VehiclePose
from tests.road_traversal_support import design_vehicle


def scalar_reference(vehicle, poses, **kwargs):
    if not poses:
        return GeometryCollection()
    footprints = [vehicle_footprint(vehicle,pose,**kwargs) for pose in poses]
    if len(footprints) == 1:
        return footprints[0]
    return unary_union([GeometryCollection((a,b)).convex_hull for a,b in zip(footprints,footprints[1:])])


@pytest.mark.parametrize("count", [0,1,2,12,121])
@pytest.mark.parametrize("origin", [0,1000000])
@pytest.mark.parametrize("angle", [0,37,137])
@pytest.mark.parametrize("direction", [-1,1])
def test_batch_envelope_bytes_match_scalar_reference(count, origin, angle, direction):
    vehicle = design_vehicle()
    poses = [VehiclePose(origin+direction*math.sin(i/10)*12,
                         -origin+direction*(1-math.cos(i/10))*12, angle+i*2) for i in range(count)]
    expected = scalar_reference(vehicle,poses)
    actual = conservative_swept_envelope(vehicle,poses)
    assert actual.wkb == expected.wkb
    assert actual.area == expected.area


def test_batch_preserves_invalid_pose_and_vehicle_errors():
    poses = [VehiclePose(0,0),VehiclePose(float("nan"),1)]
    for operation in (scalar_reference,conservative_swept_envelope):
        with pytest.raises(ValueError,match="finite"):
            operation(design_vehicle(),poses)
        with pytest.raises(ValueError,match="length"):
            operation(design_vehicle(length=-1),[VehiclePose(0,0),VehiclePose(1,0)])
