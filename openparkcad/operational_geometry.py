"""Operational geometry: clearance zones, passing bays, and aisle spacing.

Calculates geometric observations from explicit inputs; report modes and risk
policy remain in the operational-quality coordinator.
"""

from __future__ import annotations

from typing import Any

from shapely import affinity
from shapely.geometry import LineString, Point as ShapelyPoint, Polygon as ShapelyPolygon

from openparkcad.models import ParkingAisle, ParkingStall, SiteSpec


_PASSING_BAY_FEATURE_TYPES = {
    "passing_bay",
    "passing_bay_area",
}


def _junction_point(left: ShapelyPolygon, right: ShapelyPolygon) -> tuple[float, float] | None:
    if left.distance(right) > 1e-6:
        return None
    intersection = left.intersection(right)
    if intersection.is_empty:
        return None
    centroid = intersection.centroid
    return (float(centroid.x), float(centroid.y))


def _conflicting_stalls(
    stalls: list[ParkingStall],
    zone,
    point: tuple[float, float],
) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    junction_point = ShapelyPoint(point)
    for stall in stalls:
        polygon = ShapelyPolygon(stall.polygon)
        overlap_area = polygon.intersection(zone).area
        if overlap_area <= 1e-6:
            continue
        conflicts.append(
            {
                "stall_id": stall.id,
                "served_by_aisle_id": stall.served_by_aisle_id,
                "aisle_side": stall.aisle_side,
                "overlap_area": float(overlap_area),
                "distance_to_center": float(polygon.distance(junction_point)),
            }
        )
    return conflicts


def _passing_bay_markers(site: SiteSpec) -> list[dict[str, Any]]:
    markers: list[dict[str, Any]] = []
    for index, feature in enumerate(site.site_features, start=1):
        if not isinstance(feature, dict):
            continue
        raw_type = feature.get("type") or feature.get("feature_type") or feature.get("kind")
        feature_type = _normalized_feature_type(raw_type)
        if feature_type not in _PASSING_BAY_FEATURE_TYPES:
            continue
        marker: dict[str, Any] = {
            "id": str(feature.get("id") or f"passing-bay-{index:03d}"),
            "type": feature_type,
        }
        for key in ("aisle_id", "side", "center", "width", "length", "geometry"):
            if key in feature:
                marker[key] = feature[key]
        markers.append(marker)
    return markers


def _passing_bay_reports(
    markers: list[dict[str, Any]],
    aisles: list[ParkingAisle],
    touch_tolerance: float,
    min_area: float | None,
    issue_risk: float,
) -> list[dict[str, Any]]:
    aisle_polygons = [(aisle, ShapelyPolygon(aisle.polygon)) for aisle in aisles]
    reports: list[dict[str, Any]] = []
    for marker in markers:
        geometry, geometry_source = _passing_bay_geometry(marker)
        area = float(geometry.area) if geometry is not None else None
        center = _passing_bay_center(marker, geometry)
        associated_aisle, aisle_distance, aisle_overlap_area = _associated_passing_bay_aisle(
            marker,
            geometry,
            center,
            aisle_polygons,
            touch_tolerance,
        )
        issues: list[str] = []
        if geometry is None:
            issues.append("passing_bay_geometry_missing")
        if associated_aisle is None:
            issues.append("passing_bay_not_associated_with_narrow_two_way_aisle")
        elif aisle_distance is not None and aisle_distance > touch_tolerance + 1e-9:
            issues.append("passing_bay_not_adjacent_to_aisle")
        if min_area is not None and area is not None and area + 1e-9 < min_area:
            issues.append("passing_bay_area_below_minimum")
        usable = not issues
        reports.append(
            {
                **marker,
                "geometry_available": geometry is not None,
                "geometry_source": geometry_source,
                "area": area,
                "center": list(center) if center is not None else None,
                "associated_aisle_id": associated_aisle.id if associated_aisle else None,
                "distance_to_associated_aisle": aisle_distance,
                "aisle_overlap_area": aisle_overlap_area,
                "usable": usable,
                "issues": issues,
                "risk_score": float(issue_risk if issues else 0.0),
            }
        )
    return reports


def _passing_bay_spacing_reports(
    aisles: list[ParkingAisle],
    passing_bay_reports: list[dict[str, Any]],
    max_spacing: float | None,
    spacing_risk: float,
    site: SiteSpec,
    all_aisles: list[ParkingAisle],
) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    usable_by_aisle: dict[str, list[dict[str, Any]]] = {}
    for passing_bay in passing_bay_reports:
        if not passing_bay.get("usable"):
            continue
        aisle_id = passing_bay.get("associated_aisle_id")
        if aisle_id is None:
            continue
        usable_by_aisle.setdefault(str(aisle_id), []).append(passing_bay)

    for aisle in aisles:
        axis = _aisle_axis_line(aisle)
        if axis is None:
            issue = "passing_bay_spacing_axis_unavailable"
            reports.append(
                {
                    "aisle_id": aisle.id,
                    "centerline_length": None,
                    "usable_passing_bay_count": len(usable_by_aisle.get(aisle.id, [])),
                    "projected_passing_bays": [],
                    "projected_junctions": [],
                    "projected_junction_count": 0,
                    "gaps": [],
                    "gap_count": 0,
                    "exceeded_gap_count": 0,
                    "endpoint_gap_count": 0,
                    "junction_gap_count": 0,
                    "longest_unserved_gap": None,
                    "max_passing_bay_spacing": max_spacing,
                    "issue": issue,
                    "risk_score": float(spacing_risk if max_spacing is not None else 0.0),
                }
            )
            continue
        assigned = usable_by_aisle.get(aisle.id, [])
        projected = _project_passing_bays(axis, assigned)
        projected_junctions = _project_aisle_junctions(axis, aisle, all_aisles)
        anchors = _passing_bay_spacing_anchors(axis, aisle, projected, projected_junctions, site, all_aisles)
        gaps = _passing_bay_spacing_gaps(anchors, max_spacing)
        longest_gap = max((gap["length"] for gap in gaps), default=float(axis.length))
        exceeded_gap_count = sum(1 for gap in gaps if gap["exceeds_limit"])
        endpoint_gap_count = sum(1 for gap in gaps if gap["segment_type"] == "endpoint_to_passing_bay")
        junction_gap_count = sum(
            1
            for gap in gaps
            if gap["start_network_kind"] == "aisle_junction" or gap["end_network_kind"] == "aisle_junction"
        )
        issue = (
            "passing_bay_spacing_exceeds_limit"
            if max_spacing is not None and longest_gap > max_spacing + 1e-9
            else None
        )
        reports.append(
            {
                "aisle_id": aisle.id,
                "centerline_length": float(axis.length),
                "usable_passing_bay_count": len(projected),
                "projected_passing_bays": projected,
                "projected_junctions": projected_junctions,
                "projected_junction_count": len(projected_junctions),
                "gaps": gaps,
                "gap_count": len(gaps),
                "exceeded_gap_count": exceeded_gap_count,
                "endpoint_gap_count": endpoint_gap_count,
                "junction_gap_count": junction_gap_count,
                "longest_unserved_gap": float(longest_gap),
                "longest_unserved_gap_type": _longest_gap_type(gaps),
                "max_passing_bay_spacing": max_spacing,
                "issue": issue,
                "risk_score": float(spacing_risk if issue else 0.0),
            }
        )
    return reports


def _passing_bay_spacing_anchors(
    axis,
    aisle: ParkingAisle,
    projected: list[dict[str, Any]],
    projected_junctions: list[dict[str, Any]],
    site: SiteSpec,
    all_aisles: list[ParkingAisle],
) -> list[dict[str, Any]]:
    endpoint_context = _aisle_endpoint_context(axis, aisle, site, all_aisles)
    anchors = [
        {
            "kind": "aisle_endpoint",
            "id": "start",
            "position_along_aisle": 0.0,
            **endpoint_context["start"],
        },
        *[
            {
                "kind": "passing_bay",
                "id": item["passing_bay_id"],
                "position_along_aisle": float(item["position_along_aisle"]),
                "network_kind": "passing_bay_refuge",
                "network_id": item["passing_bay_id"],
            }
            for item in projected
        ],
        *[
            {
                "kind": "aisle_junction",
                "id": item["junction_aisle_id"],
                "position_along_aisle": float(item["position_along_aisle"]),
                "network_kind": "aisle_junction",
                "network_id": item["junction_aisle_id"],
            }
            for item in projected_junctions
        ],
        {
            "kind": "aisle_endpoint",
            "id": "end",
            "position_along_aisle": float(axis.length),
            **endpoint_context["end"],
        },
    ]
    deduped: dict[tuple[str, str], dict[str, Any]] = {}
    for anchor in anchors:
        deduped[(anchor["kind"], anchor["id"])] = anchor
    return sorted(deduped.values(), key=lambda item: item["position_along_aisle"])


def _project_aisle_junctions(
    axis,
    aisle: ParkingAisle,
    all_aisles: list[ParkingAisle],
) -> list[dict[str, Any]]:
    current_polygon = ShapelyPolygon(aisle.polygon)
    if current_polygon.is_empty or current_polygon.area <= 1e-9:
        return []
    projected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for other in all_aisles:
        if other.id == aisle.id or other.role == "turnaround":
            continue
        if other.parent_aisle_id != aisle.id and aisle.id not in other.connected_aisle_ids:
            continue
        other_polygon = ShapelyPolygon(other.polygon)
        if other_polygon.is_empty or other_polygon.area <= 1e-9:
            continue
        if current_polygon.distance(other_polygon) > 1e-6:
            continue
        intersection = current_polygon.intersection(other_polygon)
        if intersection.is_empty:
            continue
        position = float(axis.project(intersection.centroid))
        if position <= 1e-6 or position >= float(axis.length) - 1e-6:
            continue
        if other.id in seen:
            continue
        seen.add(other.id)
        projected.append(
            {
                "junction_aisle_id": other.id,
                "position_along_aisle": position,
                "source": "aisle_intersection_centroid",
            }
        )
    return sorted(projected, key=lambda item: item["position_along_aisle"])


def _aisle_endpoint_context(
    axis,
    aisle: ParkingAisle,
    site: SiteSpec,
    all_aisles: list[ParkingAisle],
) -> dict[str, dict[str, Any]]:
    context = {
        "start": {
            "network_kind": "aisle_terminal",
            "network_id": aisle.id,
        },
        "end": {
            "network_kind": "aisle_terminal",
            "network_id": aisle.id,
        },
    }
    if aisle.connected_to_entrance_id:
        entrance = next((item for item in site.entrances if item.id == aisle.connected_to_entrance_id), None)
        if entrance is not None:
            entrance_position = float(axis.project(ShapelyPoint(entrance.center)))
            endpoint_key = "start" if entrance_position <= axis.length / 2 else "end"
            context[endpoint_key] = {
                "network_kind": "entrance_throat",
                "network_id": entrance.id,
            }
    for key, point in (
        ("start", ShapelyPoint(axis.coords[0])),
        ("end", ShapelyPoint(axis.coords[-1])),
    ):
        if context[key]["network_kind"] == "entrance_throat":
            continue
        junction_ids = _endpoint_junction_aisle_ids(point, aisle, all_aisles)
        if junction_ids:
            context[key] = {
                "network_kind": "aisle_junction",
                "network_id": ",".join(junction_ids),
            }
    return context


def _endpoint_junction_aisle_ids(point: ShapelyPoint, aisle: ParkingAisle, all_aisles: list[ParkingAisle]) -> list[str]:
    junction_ids: list[str] = []
    for other in all_aisles:
        if other.id == aisle.id:
            continue
        if other.role == "turnaround":
            continue
        if point.distance(ShapelyPolygon(other.polygon)) <= 1e-6:
            junction_ids.append(other.id)
    return sorted(junction_ids)


def _passing_bay_spacing_gaps(
    anchors: list[dict[str, Any]],
    max_spacing: float | None,
) -> list[dict[str, Any]]:
    gaps: list[dict[str, Any]] = []
    for left, right in zip(anchors, anchors[1:], strict=False):
        length = float(right["position_along_aisle"] - left["position_along_aisle"])
        segment_type = _passing_bay_gap_type(left, right)
        exceeds_limit = max_spacing is not None and length > max_spacing + 1e-9
        gaps.append(
            {
                "start": float(left["position_along_aisle"]),
                "end": float(right["position_along_aisle"]),
                "length": length,
                "start_kind": left["kind"],
                "start_id": left["id"],
                "start_network_kind": left["network_kind"],
                "start_network_id": left["network_id"],
                "end_kind": right["kind"],
                "end_id": right["id"],
                "end_network_kind": right["network_kind"],
                "end_network_id": right["network_id"],
                "segment_type": segment_type,
                "network_segment_type": _passing_bay_gap_network_type(left, right),
                "exceeds_limit": exceeds_limit,
                "issue": "passing_bay_gap_exceeds_limit" if exceeds_limit else None,
            }
        )
    return gaps


def _passing_bay_gap_type(left: dict[str, Any], right: dict[str, Any]) -> str:
    kinds = {left["kind"], right["kind"]}
    if kinds == {"aisle_endpoint"}:
        return "no_passing_bay_full_aisle"
    if "aisle_endpoint" in kinds and "passing_bay" in kinds:
        return "endpoint_to_passing_bay"
    if "aisle_endpoint" in kinds and "aisle_junction" in kinds:
        return "endpoint_to_junction"
    if "aisle_junction" in kinds and "passing_bay" in kinds:
        return "junction_to_passing_bay"
    if kinds == {"aisle_junction"}:
        return "junction_to_junction"
    return "passing_bay_to_passing_bay"


def _passing_bay_gap_network_type(left: dict[str, Any], right: dict[str, Any]) -> str:
    kinds = {left["network_kind"], right["network_kind"]}
    if kinds == {"aisle_terminal"}:
        return "terminal_to_terminal"
    if kinds == {"aisle_junction"}:
        return "junction_to_junction"
    if "entrance_throat" in kinds and "passing_bay_refuge" in kinds:
        return "entrance_to_refuge"
    if "entrance_throat" in kinds and "aisle_junction" in kinds:
        return "entrance_to_junction"
    if "entrance_throat" in kinds and "aisle_terminal" in kinds:
        return "entrance_to_terminal"
    if "aisle_junction" in kinds and "passing_bay_refuge" in kinds:
        return "junction_to_refuge"
    if "aisle_junction" in kinds and "aisle_terminal" in kinds:
        return "junction_to_terminal"
    if "aisle_terminal" in kinds and "passing_bay_refuge" in kinds:
        return "terminal_to_refuge"
    return "refuge_to_refuge"


def _longest_gap_type(gaps: list[dict[str, Any]]) -> str | None:
    if not gaps:
        return None
    longest = max(gaps, key=lambda item: float(item["length"]))
    return str(longest["segment_type"])


def _project_passing_bays(axis, passing_bays: list[dict[str, Any]]) -> list[dict[str, Any]]:
    projected: list[dict[str, Any]] = []
    for passing_bay in passing_bays:
        center = _raw_point(passing_bay.get("center"))
        if center is None:
            continue
        projected.append(
            {
                "passing_bay_id": passing_bay["id"],
                "position_along_aisle": float(axis.project(ShapelyPoint(center))),
            }
        )
    return sorted(projected, key=lambda item: item["position_along_aisle"])


def _aisle_axis_line(aisle: ParkingAisle):
    polygon = ShapelyPolygon(aisle.polygon)
    if polygon.is_empty or polygon.area <= 1e-9:
        return None
    rectangle = polygon.minimum_rotated_rectangle
    coords = list(rectangle.exterior.coords[:-1])
    if len(coords) < 4:
        return None
    edges = []
    for start, end in zip(coords, coords[1:] + coords[:1], strict=False):
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        length = (dx * dx + dy * dy) ** 0.5
        edges.append((length, dx, dy))
    length, dx, dy = max(edges, key=lambda item: item[0])
    if length <= 1e-9:
        return None
    ux = dx / length
    uy = dy / length
    projections = [x * ux + y * uy for x, y in coords]
    centroid = rectangle.centroid
    centroid_projection = centroid.x * ux + centroid.y * uy
    start_offset = min(projections) - centroid_projection
    end_offset = max(projections) - centroid_projection
    return LineString(
        [
            (centroid.x + ux * start_offset, centroid.y + uy * start_offset),
            (centroid.x + ux * end_offset, centroid.y + uy * end_offset),
        ]
    )


def _passing_bay_geometry(marker: dict[str, Any]):
    geometry = marker.get("geometry")
    if isinstance(geometry, dict):
        parsed = _feature_geometry_polygon(geometry)
        if parsed is not None and parsed.area > 1e-9:
            return parsed, str(geometry.get("type", "geometry"))
    center = _raw_point(marker.get("center"))
    width = _optional_positive_float(marker.get("width"))
    length = _optional_positive_float(marker.get("length") if "length" in marker else marker.get("height"))
    if center is not None and width is not None and length is not None:
        cx, cy = center
        polygon = ShapelyPolygon(
            [
                (cx - width / 2, cy - length / 2),
                (cx + width / 2, cy - length / 2),
                (cx + width / 2, cy + length / 2),
                (cx - width / 2, cy + length / 2),
            ]
        )
        return polygon, "center_width_length"
    return None, None


def _feature_geometry_polygon(geometry: dict[str, Any]):
    geometry_type = _normalized_feature_type(geometry.get("type"))
    if geometry_type == "polygon":
        points = [_raw_point(item) for item in geometry.get("points", [])]
        clean_points = [item for item in points if item is not None]
        if len(clean_points) >= 3:
            return ShapelyPolygon(clean_points)
        return None
    if geometry_type == "rectangle":
        origin = _raw_point(geometry.get("origin"))
        width = _optional_positive_float(geometry.get("width"))
        height = _optional_positive_float(geometry.get("height") if "height" in geometry else geometry.get("length"))
        if origin is None or width is None or height is None:
            return None
        polygon = ShapelyPolygon([(0.0, 0.0), (width, 0.0), (width, height), (0.0, height)])
        polygon = affinity.rotate(
            polygon,
            float(geometry.get("rotation_degrees", 0.0)),
            origin=(0.0, 0.0),
            use_radians=False,
        )
        return affinity.translate(polygon, xoff=origin[0], yoff=origin[1])
    if geometry_type == "circle":
        center = _raw_point(geometry.get("center"))
        radius = _optional_positive_float(geometry.get("radius"))
        if center is None or radius is None:
            return None
        return ShapelyPoint(center).buffer(radius)
    if geometry_type == "polyline_buffer":
        points = [_raw_point(item) for item in geometry.get("points", [])]
        clean_points = [item for item in points if item is not None]
        width = _optional_positive_float(geometry.get("width"))
        if len(clean_points) < 2 or width is None:
            return None
        return LineString(clean_points).buffer(width / 2, cap_style="flat", join_style="mitre")
    return None


def _passing_bay_center(marker: dict[str, Any], geometry) -> tuple[float, float] | None:
    explicit = _raw_point(marker.get("center"))
    if explicit is not None:
        return explicit
    if geometry is not None:
        centroid = geometry.centroid
        return (float(centroid.x), float(centroid.y))
    return None


def _associated_passing_bay_aisle(
    marker: dict[str, Any],
    geometry,
    center: tuple[float, float] | None,
    aisle_polygons,
    touch_tolerance: float,
):
    if not aisle_polygons:
        return None, None, None
    marker_aisle_id = marker.get("aisle_id")
    candidates = [
        item
        for item in aisle_polygons
        if marker_aisle_id is not None and item[0].id == str(marker_aisle_id)
    ]
    if not candidates:
        candidates = aisle_polygons
    target = geometry if geometry is not None else ShapelyPoint(center) if center is not None else None
    if target is None:
        if marker_aisle_id is not None and candidates:
            return candidates[0][0], None, None
        return None, None, None
    measured = [
        (
            aisle,
            float(target.distance(polygon)),
            float(target.intersection(polygon).area) if geometry is not None else 0.0,
        )
        for aisle, polygon in candidates
    ]
    if not measured:
        return None, None, None
    aisle, distance, overlap_area = min(measured, key=lambda item: item[1])
    if marker_aisle_id is None and distance > touch_tolerance + 1e-9:
        return None, distance, overlap_area
    return aisle, distance, overlap_area


def _normalized_feature_type(raw: object) -> str:
    if raw is None:
        return ""
    return str(raw).strip().lower().replace("-", "_")


def _optional_positive_float(raw: object) -> float | None:
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _raw_point(raw: object) -> tuple[float, float] | None:
    if not isinstance(raw, list | tuple) or len(raw) != 2:
        return None
    try:
        return (float(raw[0]), float(raw[1]))
    except (TypeError, ValueError):
        return None
