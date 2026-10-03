"""Boundary entrance arithmetic must preserve shortened-corridor choices."""
import json
from pathlib import Path

import pytest
from shapely.affinity import rotate, translate

from openparkcad.models import site_from_dict
from openparkcad.road_skeleton_geometry import derive_segment_polygon
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.site_constraints import site_usable_area
from openparkcad.topology_generators.parallel_ladder import (
    _build_one, generate_parallel_ladder_skeletons,
)

FIXTURES = Path(__file__).parent/'fixtures/rotation_obstacle'

def load(rotated=False):
    name = 'unseen_narrow_wing_obstacle' + ('_rotated61' if rotated else '')
    return site_from_dict(json.loads((FIXTURES/(name+'.json')).read_text(encoding='utf-8')))

@pytest.mark.parametrize('rotated',[False,True])
def test_entrance_on_offset_band_boundary_does_not_shift_whole_pack(rotated):
    site = load(rotated)
    built = _build_one(site,site_usable_area(site,'aisle'),151 if rotated else 90,
                       3,'both_ends',6,5,16,8,terminal_u=31,
                       include_shared_connections=False)
    assert built is not None
    assert not validate_skeleton(built[0],site=site)

@pytest.mark.parametrize('rotated',[False,True])
def test_shortened_seed_cap_prefers_more_raw_stalls_without_dropping_wing_seed(rotated):
    candidates = generate_parallel_ladder_skeletons(load(rotated)).candidates
    assert len(candidates) == 2
    assert candidates[0].aisle_count == 2
    assert candidates[0].skeleton.source['terminal_u'] == pytest.approx(42)
    assert tuple(candidates[1].skeleton.source['wing_terminal_us']) == (28,39)

def test_both_retained_seed_pavements_covary_under_rigid_transform():
    originals = generate_parallel_ladder_skeletons(load()).candidates
    transformed = generate_parallel_ladder_skeletons(load(True)).candidates
    for original, rotated in zip(originals,transformed,strict=True):
        assert [s.id for s in original.skeleton.segments] == [s.id for s in rotated.skeleton.segments]
        for a,b in zip(original.skeleton.segments,rotated.skeleton.segments,strict=True):
            restored = rotate(translate(derive_segment_polygon(b),xoff=-145,yoff=325),
                              -61,origin=(0,0))
            assert derive_segment_polygon(a).symmetric_difference(restored).area < 1e-6
