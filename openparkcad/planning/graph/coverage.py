"""Disjoint accounting for a verified plan. Area alone does not prove buildability."""
from __future__ import annotations

from shapely import Polygon, union_all

from openparkcad.models import LayoutResult
from openparkcad.site_constraints import site_usable_area


def _polygons(shape):
    if shape.geom_type == "Polygon":
        if shape.area > 1e-6:
            yield shape
    else:
        for part in getattr(shape, "geoms", ()):
            yield from _polygons(part)


def space_use(layout: LayoutResult) -> dict:
    """Road and stall exclusions can differ, so report the accounting scope.

    Count each junction once. Classify excluded ground first, then pavement
    inside the stall-permitted region, bays, and finally residual geometry.
    Use exact world coordinates for areas, rounding only display rings.
    """
    site = Polygon(layout.site.boundary)
    permitted = site_usable_area(layout.site, "stall").intersection(site)
    roads = union_all([Polygon(a.polygon) for a in layout.aisles])
    bays = union_all([Polygon(s.polygon) for s in layout.stalls])
    outside_paving = permitted.difference(roads)
    remainder = outside_paving.difference(bays)
    parts = sorted(_polygons(remainder), key=lambda p: (-p.area, p.bounds))

    def ring(points):
        return [[round(x, 5), round(y, 5)] for x, y in points.coords[:-1]]

    stall_area = outside_paving.area - remainder.area
    return {
        "version": "graph-space-use-1",
        "scope": "parcel_split_by_stall_exclusions_then_road_union_then_stalls",
        "parcel_m2": site.area,
        "excluded_from_parking_m2": site.area - permitted.area,
        "permitted_for_parking_m2": permitted.area,
        "pavement_in_permitted_area_m2": permitted.area - outside_paving.area,
        "all_pavement_m2": roads.area,
        "stalls_m2": stall_area,
        "stall_fraction_of_permitted_area": stall_area / permitted.area if permitted.area else None,
        "gross_m2_per_stall": site.area / layout.stall_count if layout.stall_count else None,
        "unassigned_m2": remainder.area,
        "largest_unassigned_m2": parts[0].area if parts else 0.0,
        "unassigned_is_additional_capacity": False,
        "unassigned": [{"area_m2": p.area, "rings": [ring(p.exterior), *(ring(h) for h in p.interiors)]}
                       for p in parts],
    }
