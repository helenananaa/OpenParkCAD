"""Compact keys preserve exact scalar identities and bounded capacity."""
from dataclasses import replace
import math

import pytest
import openparkcad.swept_path as swept
from openparkcad.vehicle_kinematics import VehiclePose
from tests.road_traversal_support import design_vehicle

BODY = (4.8, 1.9, 2.8, 1.0, 1.0, .3, None)

@pytest.mark.parametrize('value', [0, 1, -1, 2**53, 2**53+1])
def test_integer_and_float_pose_representations_do_not_alias(value):
    a = swept._exact_shape_key(BODY, [VehiclePose(value, 0., 37.)], False)
    b = swept._exact_shape_key(BODY, [VehiclePose(float(value), 0., 37.)], False)
    assert a != b

@pytest.mark.parametrize('a,b', [(0., -0.), (0., math.nextafter(0., 1.)),
                              (37., math.nextafter(37., math.inf))])
def test_adjacent_float_bits_and_signed_zero_do_not_alias(a,b):
    assert swept._exact_shape_key(BODY, [VehiclePose(a, 0., 0.)], False) != \
           swept._exact_shape_key(BODY, [VehiclePose(b, 0., 0.)], False)

def test_large_integer_coordinates_preserve_every_bit():
    assert swept._exact_shape_key(BODY, [VehiclePose(2**53, 0., 0.)], False) != \
           swept._exact_shape_key(BODY, [VehiclePose(2**53+1, 0., 0.)], False)

def test_body_type_bits_pose_order_length_and_mode_are_distinct():
    poses = [VehiclePose(0.,0.,0.), VehiclePose(3.,0.,0.)]
    key = swept._exact_shape_key(BODY, poses, False)
    assert key != swept._exact_shape_key((4, *BODY[1:]), poses, False)
    assert key != swept._exact_shape_key((4., *BODY[1:]), poses, False)
    assert key != swept._exact_shape_key((math.nextafter(4.8, math.inf), *BODY[1:]), poses, False)
    assert key != swept._exact_shape_key(BODY, list(reversed(poses)), False)
    assert key != swept._exact_shape_key(BODY, poses[:1], False)
    assert key != swept._exact_shape_key(BODY, poses, True)

def test_float_trajectory_key_uses_24_bytes_per_pose():
    poses = [VehiclePose(float(i),0.,37.) for i in range(2000)]
    body, trajectory, mode = swept._exact_shape_key(BODY, poses, False)
    assert type(body) is bytes and type(trajectory) is bytes
    assert len(trajectory) == 1 + 24*len(poses) and mode is False

def test_changed_scalar_type_does_not_reuse_cached_acceptance_shape():
    vehicle = design_vehicle()
    poses = [VehiclePose(0.,0.,0.), VehiclePose(3.,0.,0.)]
    changed = replace(vehicle, length=4)
    # Invalid explicit overhangs still raise after a populated cache.
    with swept._swept_envelope_scope() as memo:
        swept.conservative_swept_envelope(vehicle, poses)
        with pytest.raises(ValueError):
            swept.conservative_swept_envelope(changed, poses)
        assert len(memo.entries) == 1

def test_larger_capacity_remains_invocation_local_and_finite():
    with swept._swept_envelope_scope() as memo:
        assert memo.max_entries == 8192
        for value in range(8196):
            memo.resolve(value, lambda: None)
        assert len(memo.entries) == 8192 and memo.evictions == 4
    assert swept._swept_envelope_memo.get() is None
