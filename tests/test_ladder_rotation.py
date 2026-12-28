"""Rigid transforms must preserve supported ladder geometry and usable capacity."""
from dataclasses import replace
import json
import math
from pathlib import Path

import pytest
from shapely.affinity import affine_transform
from shapely.geometry import LineString, Polygon

from openparkcad.generator import _layout_valid
from openparkcad.models import LayoutResult, site_from_dict
from openparkcad.road_network_config import SpacingSearchConfig
from openparkcad.road_network_search import apply_road_network_search
from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules
from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons


FIXTURES = Path(__file__).parent / "fixtures" / "spacing_search"


def _transform_site(site, degrees, offset=(100.0, 200.0)):
    angle = math.radians(degrees)
    cosine, sine = math.cos(angle), math.sin(angle)

    def point(p):
        return (offset[0] + p[0] * cosine - p[1] * sine,
                offset[1] + p[0] * sine + p[1] * cosine)

    transformed = replace(
        site, boundary=[point(p) for p in site.boundary],
        obstacles=[[point(p) for p in polygon] for polygon in site.obstacles],
        entrances=[replace(e, center=point(e.center), heading_degrees=(e.heading_degrees + degrees) % 360)
                   for e in site.entrances],
    )
    inverse = [cosine, sine, -sine, cosine,
               -offset[0] * cosine - offset[1] * sine, offset[0] * sine - offset[1] * cosine]
    return transformed, inverse


@pytest.mark.parametrize("case", ["rectangle", "deeper_rectangle", "l_shape"])
@pytest.mark.parametrize("degrees", [17, 37, 143, 217, 323])
def test_arbitrary_rotation_preserves_roads_and_packed_stalls(case, degrees):
    site = site_from_dict(json.loads((FIXTURES / f"{case}.json").read_text(encoding="utf-8")))
    shifted, inverse = _transform_site(site, degrees)
    variants = []
    for current in (site, shifted):
        generated = generate_parallel_ladder_skeletons(current)
        expanded, _ = expand_spacing_candidates(current, generated, SpacingSearchConfig(enabled=True))
        variants.append(expanded.candidates)
    original, rotated = variants
    assert original and len(rotated) == len(original)
    for before, after in zip(original, rotated):
        expected_roads = {segment.id: segment for segment in before.skeleton.segments}
        assert set(expected_roads) == {segment.id for segment in after.skeleton.segments}
        for segment in after.skeleton.segments:
            expected = expected_roads[segment.id]
            restored = affine_transform(LineString(segment.centerline), inverse)
            assert restored.hausdorff_distance(LineString(expected.centerline)) < 1e-7
            assert segment.width == expected.width == site.aisle_width
        before_stalls = build_and_select_ladder_modules(site, before.skeleton).selected_stalls
        after_stalls = build_and_select_ladder_modules(shifted, after.skeleton).selected_stalls
        assert len(after_stalls) == len(before_stalls)
        expected_stalls = {stall.id: stall for stall in before_stalls}
        assert set(expected_stalls) == {stall.id for stall in after_stalls}
        for stall in after_stalls:
            restored = affine_transform(Polygon(stall.polygon), inverse)
            assert restored.hausdorff_distance(Polygon(expected_stalls[stall.id].polygon)) < 1e-7


def test_oblique_rectangle_retains_complete_verified_journeys():
    site = site_from_dict(json.loads((FIXTURES / "rectangle.json").read_text(encoding="utf-8")))
    shifted, _ = _transform_site(site, 37)
    result = apply_road_network_search(shifted, LayoutResult(site=shifted, stalls=[]))
    assert _layout_valid(result)
    assert result.stall_count == 24
    assert result.road_traversal_validation["status"] == "passed"
    assert result.road_traversal_validation["stall_coverage"] == 24
    assert result.site.vehicle == site.vehicle
    assert result.site.stall == site.stall
