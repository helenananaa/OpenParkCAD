"""Access-edge choice must be stable at a touching corner under rigid transforms."""
import json
from pathlib import Path

import pytest
from shapely import affinity
from shapely.geometry import Polygon

from openparkcad.maneuver_validation import _front_edge, validate_maneuvers
from openparkcad.models import LayoutResult, ParkingAisle, ParkingStall, SiteSpec, StallSpec, site_from_dict
from openparkcad.topology_generators.ladder_layout import layout_from_skeleton
from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons


@pytest.mark.parametrize("degrees", [0, 17, 29, 47, 113, 217, 323])
@pytest.mark.parametrize("offset", [(0, 0), (187.3, -93.7)])
def test_rotated_stall_front_is_width_edge_and_access_stays_valid(degrees, offset):
    def polygon(points):
        geom = affinity.rotate(Polygon(points), degrees, origin=(0, 0))
        return affinity.translate(geom, xoff=offset[0], yoff=offset[1])

    road = polygon([(0, 0), (40, 0), (40, 6), (0, 6)])
    stall = polygon([(10, 6), (12.5, 6), (12.5, 11), (10, 11)])
    boundary = polygon([(-5, -5), (45, -5), (45, 20), (-5, 20)])
    edge = _front_edge(stall, road, 2.5)
    assert edge is not None and edge.length == pytest.approx(2.5)
    site = SiteSpec(name="rotation", boundary=list(boundary.exterior.coords)[:-1], margin=0,
                    aisle_width=6, stall=StallSpec(width=2.5, length=5, allowed_angles=(90,)))
    layout = LayoutResult(site=site,
        aisles=[ParkingAisle(id="road", polygon=list(road.exterior.coords)[:-1], angle_degrees=degrees)],
        stalls=[ParkingStall(id="stall", polygon=list(stall.exterior.coords)[:-1],
                             angle_degrees=90 + degrees, served_by_aisle_id="road")])
    assert validate_maneuvers(layout)["valid"]


def test_oblique_generated_stall_no_longer_uses_corner_touching_side():
    path = Path(__file__).parent / "fixtures/generation_quality/oblique_parcel.json"
    site = site_from_dict(json.loads(path.read_text(encoding="utf-8")))
    skeleton = generate_parallel_ladder_skeletons(site).candidates[0].skeleton
    catalog = build_and_select_ladder_modules(site, skeleton)
    layout = layout_from_skeleton(site, skeleton, catalog.selected_stalls)
    stall = next(s for s in layout.stalls if s.id == "S-PARK-2-P-014")
    aisle = next(a for a in layout.aisles if a.id == stall.served_by_aisle_id)
    edge = _front_edge(Polygon(stall.polygon), Polygon(aisle.polygon), site.stall.width)
    assert edge.length == pytest.approx(site.stall.width)
    assert stall.id not in {s["stall_id"] for s in validate_maneuvers(layout)["invalid_stalls"]}


def test_access_edge_does_not_bridge_a_real_gap():
    road = Polygon([(0, 0), (40, 0), (40, 6), (0, 6)])
    stall = Polygon([(10, 6.001), (12.5, 6.001), (12.5, 11.001), (10, 11.001)])
    assert _front_edge(stall, road, 2.5) is None
