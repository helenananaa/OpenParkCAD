"""Unequal-wing admission preserves geometry and configured search bounds."""
from copy import deepcopy
import json
import math
from pathlib import Path

import pytest
from shapely.affinity import affine_transform
from shapely.geometry import LineString

from openparkcad.models import site_from_dict
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.topology_generators.parallel_ladder import ASYMMETRIC_WING_LOOP_VERSION, generate_parallel_ladder_skeletons

ROOT = Path(__file__).resolve().parents[1]
CASES = ("gate_inboard_16", "skinny_deep_wing_24", "clipped_corner", "interior_obstacle", "two_obstacles", "offset_neck")
PATHS = {
    name: ROOT / "tests/fixtures" / (
        "unequal_wing_admission" if name in CASES[:2]
        else "generation_shapes_v3" if name == "offset_neck"
        else "generation_quality"
    ) / (name + ".json")
    for name in CASES
}


def load(name):
    return json.loads(PATHS[name].read_text())


def rotated(data, angle):
    data = deepcopy(data)
    cosine, sine = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    x_offset, y_offset = 1000000, -2000000

    def point(p):
        return [x_offset + p[0] * cosine - p[1] * sine,
                y_offset + p[0] * sine + p[1] * cosine]

    def geometry(g):
        assert g["type"] == "polygon", "Fixture transform must cover all declared geometry"
        g["points"] = [point(p) for p in g["points"]]

    assert set(data["site"]) <= {"boundary", "obstacles", "reserved_areas"}
    geometry(data["site"]["boundary"])
    for kind in ("obstacles", "reserved_areas"):
        for item in data["site"].get(kind, []):
            geometry(item["geometry"])
    assert not data.get("site_features") and not data.get("pedestrian_and_emergency")
    for entrance in data["entrances"]:
        entrance["center"] = point(entrance["center"])
        entrance["heading_degrees"] = (entrance["heading_degrees"] + angle) % 360
    inverse = [cosine, sine, -sine, cosine,
               -x_offset * cosine - y_offset * sine, x_offset * sine - y_offset * cosine]
    return data, inverse


@pytest.mark.parametrize("name", CASES)
@pytest.mark.parametrize("angle", [0, 23, 137])
def test_unequal_admission_geometry_rotates_with_declared_obstacles(name, angle):
    original = site_from_dict(load(name))
    data, inverse = rotated(load(name), angle)
    shifted = site_from_dict(data)
    before = generate_parallel_ladder_skeletons(original).candidates
    after = generate_parallel_ladder_skeletons(shifted).candidates
    assert len(before) == len(after) == 2
    for site, candidates in ((original, before), (shifted, after)):
        assert candidates[1].skeleton.source["topology_variant"] == ASYMMETRIC_WING_LOOP_VERSION
        for candidate in candidates:
            assert not validate_skeleton(candidate.skeleton, site=site)
            assert candidate.aisle_count == sum(s.role == "parking_aisle" for s in candidate.skeleton.segments)
            assert candidate.aisle_count <= site.optimization["road_network"]["max_parallel_aisles"]
    for left, right in zip(before, after):
        expected = {s.id: LineString(s.centerline) for s in left.skeleton.segments}
        assert set(expected) == {s.id for s in right.skeleton.segments}
        for segment in right.skeleton.segments:
            restored = affine_transform(LineString(segment.centerline), inverse)
            assert restored.hausdorff_distance(expected[segment.id]) < 1e-6


@pytest.mark.parametrize("name", CASES)
def test_single_seed_cap_keeps_original_first_incumbent(name):
    site = site_from_dict(load(name))
    default = generate_parallel_ladder_skeletons(site).candidates
    single = generate_parallel_ladder_skeletons(site, config={"max_skeletons": 1}).candidates
    assert len(single) == 1 and single[0].skeleton.skeleton_id == default[0].skeleton.skeleton_id


@pytest.mark.parametrize("cap", [1, 2, 3, 4])
def test_parking_road_cap_counts_every_return_road(cap):
    site = site_from_dict(load("skinny_deep_wing_24"))
    candidates = generate_parallel_ladder_skeletons(site, config={"max_parallel_aisles": cap}).candidates
    assert len(candidates) <= site.optimization["road_network"]["max_skeletons"]
    for candidate in candidates:
        assert candidate.aisle_count == sum(s.role == "parking_aisle" for s in candidate.skeleton.segments) <= cap
