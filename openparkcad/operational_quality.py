from __future__ import annotations

from heapq import heappop as heappop, heappush as heappush
from itertools import combinations
from typing import Any

from shapely import affinity as affinity
from shapely.geometry import LineString as LineString, Point as ShapelyPoint, Polygon as ShapelyPolygon

from openparkcad.models import LayoutResult, ParkingAisle as ParkingAisle, ParkingStall as ParkingStall, SiteSpec
from openparkcad.site_constraints import declared_constraint_geometries
from openparkcad.traffic_graph import build_traffic_graph

# Preserve the original helper import paths as the report coordinator shrinks.
from openparkcad.operational_geometry import (
    _PASSING_BAY_FEATURE_TYPES as _PASSING_BAY_FEATURE_TYPES,
    _junction_point as _junction_point,
    _conflicting_stalls as _conflicting_stalls,
    _passing_bay_markers as _passing_bay_markers,
    _passing_bay_reports as _passing_bay_reports,
    _passing_bay_spacing_reports as _passing_bay_spacing_reports,
    _passing_bay_spacing_anchors as _passing_bay_spacing_anchors,
    _project_aisle_junctions as _project_aisle_junctions,
    _aisle_endpoint_context as _aisle_endpoint_context,
    _endpoint_junction_aisle_ids as _endpoint_junction_aisle_ids,
    _passing_bay_spacing_gaps as _passing_bay_spacing_gaps,
    _passing_bay_gap_type as _passing_bay_gap_type,
    _passing_bay_gap_network_type as _passing_bay_gap_network_type,
    _longest_gap_type as _longest_gap_type,
    _project_passing_bays as _project_passing_bays,
    _aisle_axis_line as _aisle_axis_line,
    _passing_bay_geometry as _passing_bay_geometry,
    _feature_geometry_polygon as _feature_geometry_polygon,
    _passing_bay_center as _passing_bay_center,
    _associated_passing_bay_aisle as _associated_passing_bay_aisle,
    _normalized_feature_type as _normalized_feature_type,
    _optional_positive_float as _optional_positive_float,
    _raw_point as _raw_point,
)
from openparkcad.operational_metrics import (
    _narrow_two_way_summary as _narrow_two_way_summary,
    _directionality_node_issues as _directionality_node_issues,
    _directionality_stall_issues as _directionality_stall_issues,
    _directionality_summary as _directionality_summary,
    _issue_counts as _issue_counts,
    _junction_merge_issue_counts as _junction_merge_issue_counts,
    _selected_aisle_class as _selected_aisle_class,
    _is_narrow_two_way_class as _is_narrow_two_way_class,
    _aisle_class_report as _aisle_class_report,
    _route_summary as _route_summary,
    _weighted_adjacency as _weighted_adjacency,
    _reachable_node_ids as _reachable_node_ids,
    _shortest_distances as _shortest_distances,
    _edge_weight as _edge_weight,
    _add_weighted_arc as _add_weighted_arc,
    _add_arc as _add_arc,
    _finite_distance as _finite_distance,
    _average_route_length as _average_route_length,
    _max_route_length as _max_route_length,
    _max_path_length as _max_path_length,
    _longest_route_stall_id as _longest_route_stall_id,
    _max_report_value as _max_report_value,
    _longest_spacing_gap_type as _longest_spacing_gap_type,
    _endpoint_meeting_risk_count as _endpoint_meeting_risk_count,
    _entrance_meeting_risk_count as _entrance_meeting_risk_count,
    _junction_meeting_risk_count as _junction_meeting_risk_count,
)


def operational_quality_report(layout: LayoutResult) -> dict[str, Any]:
    junctions = _junction_reports(layout)
    entrance_throats = _entrance_throat_reports(layout)
    route_risks = _route_risk_reports(layout)
    directionality_risks = _directionality_risk_reports(layout)
    narrow_two_way_risks = _narrow_two_way_risk_reports(layout)
    pedestrian_conflicts = _pedestrian_conflict_reports(layout)
    junction_conflicts = sum(len(item["conflicting_stalls"]) for item in junctions)
    entrance_conflicts = sum(len(item["conflicting_stalls"]) for item in entrance_throats)
    route_risk_score = float(route_risks["risk_score"])
    directionality_risk_score = float(directionality_risks["risk_score"])
    narrow_two_way_risk_score = float(narrow_two_way_risks["risk_score"])
    pedestrian_conflict_risk_score = float(pedestrian_conflicts["risk_score"])
    risk_score = float(
        junction_conflicts
        + entrance_conflicts
        + route_risk_score
        + directionality_risk_score
        + narrow_two_way_risk_score
        + pedestrian_conflict_risk_score
    )
    mode = _operational_quality_mode(layout.site)
    max_allowed_risk_score = _max_allowed_risk_score(layout.site)
    risk_exceeds_limit = (
        max_allowed_risk_score is not None
        and risk_score > max_allowed_risk_score + 1e-9
    )
    blocking_conflicts = (
        _blocking_conflicts(
            junctions,
            entrance_throats,
            route_risks,
            directionality_risks,
            narrow_two_way_risks,
            pedestrian_conflicts,
        )
        if mode in {"promotion_gate", "hard_reject"} and risk_exceeds_limit
        else []
    )
    promotion_blockers = (
        ["operational_quality_risk_exceeds_limit"]
        if mode in {"promotion_gate", "hard_reject"} and risk_exceeds_limit
        else []
    )
    valid = not (mode == "hard_reject" and risk_exceeds_limit)
    warnings: list[str] = []
    if junction_conflicts:
        warnings.append(f"{junction_conflicts} stall-junction clearance conflicts are reported as soft risks")
    if entrance_conflicts:
        warnings.append(f"{entrance_conflicts} stall-entrance throat conflicts are reported as soft risks")
    if risk_exceeds_limit:
        warnings.append(
            f"operational risk score {risk_score:g} exceeds configured limit {max_allowed_risk_score:g}"
        )
    if route_risk_score:
        warnings.append(f"{route_risk_score:g} route-level operational risk score is reported")
    if directionality_risk_score:
        warnings.append(f"{directionality_risk_score:g} directionality operational risk score is reported")
    if narrow_two_way_risk_score:
        warnings.append(f"{narrow_two_way_risk_score:g} narrow two-way operational risk score is reported")
    if pedestrian_conflict_risk_score:
        warnings.append(f"{pedestrian_conflict_risk_score:g} pedestrian-conflict operational risk score is reported")
    return {
        "version": "phase5r-1",
        "status": "active_failed" if not valid else "report_only",
        "mode": mode,
        "valid": valid,
        "risk_score": risk_score,
        "max_allowed_risk_score": max_allowed_risk_score,
        "risk_exceeds_limit": risk_exceeds_limit,
        "promotion_blockers": promotion_blockers,
        "blocking_conflicts": blocking_conflicts,
        "junction_count": len(junctions),
        "junction_conflict_count": junction_conflicts,
        "entrance_throat_count": len(entrance_throats),
        "entrance_throat_conflict_count": entrance_conflicts,
        "route_risk_score": route_risk_score,
        "route_risk_count": route_risks["risk_count"],
        "route_summary": route_risks["summary"],
        "route_summary_risks": route_risks["summary_risks"],
        "directionality_risk_score": directionality_risk_score,
        "directionality_risk_count": directionality_risks["risk_count"],
        "directionality_summary": directionality_risks["summary"],
        "directionality_summary_risks": directionality_risks["summary_risks"],
        "narrow_two_way_risk_score": narrow_two_way_risk_score,
        "narrow_two_way_risk_count": narrow_two_way_risks["risk_count"],
        "narrow_two_way_summary": narrow_two_way_risks["summary"],
        "narrow_two_way_summary_risks": narrow_two_way_risks["summary_risks"],
        "pedestrian_conflict_risk_score": pedestrian_conflict_risk_score,
        "pedestrian_conflict_risk_count": pedestrian_conflicts["risk_count"],
        "pedestrian_conflict_summary": pedestrian_conflicts["summary"],
        "warnings": warnings,
        "junctions": junctions,
        "entrance_throats": entrance_throats,
        "route_risks": route_risks,
        "directionality_risks": directionality_risks,
        "narrow_two_way_risks": narrow_two_way_risks,
        "pedestrian_conflict_risks": pedestrian_conflicts,
    }


def operational_risk_score(layout: LayoutResult) -> float:
    existing = layout.operational_quality.get("risk_score") if layout.operational_quality else None
    if isinstance(existing, int | float):
        return float(existing)
    return float(operational_quality_report(layout)["risk_score"])


def _junction_reports(layout: LayoutResult) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    aisle_polygons = [(aisle, ShapelyPolygon(aisle.polygon)) for aisle in layout.aisles]
    radius = _junction_clearance_radius(layout.site)
    for index, ((left, left_polygon), (right, right_polygon)) in enumerate(combinations(aisle_polygons, 2), start=1):
        point = _junction_point(left_polygon, right_polygon)
        if point is None:
            continue
        zone = ShapelyPoint(point).buffer(radius)
        conflicting = _conflicting_stalls(layout.stalls, zone, point)
        reports.append(
            {
                "id": f"OQ-JUNCTION-{index:03d}",
                "aisle_ids": [left.id, right.id],
                "aisle_roles": [left.role, right.role],
                "point": [float(point[0]), float(point[1])],
                "clearance_radius": radius,
                "conflicting_stall_count": len(conflicting),
                "risk_score": float(len(conflicting)),
                "conflicting_stalls": conflicting,
            }
        )
    return reports


def _entrance_throat_reports(layout: LayoutResult) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for entrance in layout.site.entrances:
        radius = _entrance_clearance_radius(layout.site, entrance.width)
        point = entrance.center
        zone = ShapelyPoint(point).buffer(radius)
        conflicting = _conflicting_stalls(layout.stalls, zone, point)
        reports.append(
            {
                "id": f"OQ-ENTRANCE-{entrance.id}",
                "entrance_id": entrance.id,
                "point": [float(point[0]), float(point[1])],
                "clearance_radius": radius,
                "conflicting_stall_count": len(conflicting),
                "risk_score": float(len(conflicting)),
                "conflicting_stalls": conflicting,
            }
        )
    return reports


def _junction_clearance_radius(site: SiteSpec) -> float:
    raw = site.optimization.get("operational_junction_clearance_radius", site.aisle_width / 2)
    return _nonnegative_float(raw, site.aisle_width / 2)


def _entrance_clearance_radius(site: SiteSpec, entrance_width: float) -> float:
    default = max(site.aisle_width / 2, entrance_width / 2)
    raw = site.optimization.get("operational_entrance_clearance_radius", default)
    return _nonnegative_float(raw, default)


def _route_risk_reports(layout: LayoutResult) -> dict[str, Any]:
    graph = build_traffic_graph(layout)
    node_points = {node.id: node.point for node in graph.nodes if node.point is not None}
    entry_nodes = {_entrance_node_id(entrance.id) for entrance in layout.site.entrances if _allows_entry(entrance)}
    exit_nodes = {_entrance_node_id(entrance.id) for entrance in layout.site.entrances if _allows_exit(entrance)}
    max_route_length = _optional_nonnegative_float(layout.site.optimization.get("operational_max_route_length"))
    max_turnaround_dependency_ratio = _optional_ratio(
        layout.site.optimization.get("operational_max_turnaround_dependency_ratio")
    )
    max_average_route_length = _optional_nonnegative_float(
        layout.site.optimization.get("operational_max_average_route_length")
    )
    max_long_route_ratio = _optional_ratio(
        layout.site.optimization.get("operational_max_long_route_ratio")
    )
    turnaround_dependency_risk = _nonnegative_float(
        layout.site.optimization.get("operational_turnaround_dependency_risk", 0.0),
        0.0,
    )
    turnaround_dependency_ratio_risk = _nonnegative_float(
        layout.site.optimization.get("operational_turnaround_dependency_ratio_risk", 1.0),
        1.0,
    )
    average_route_length_risk = _nonnegative_float(
        layout.site.optimization.get("operational_average_route_length_risk", 1.0),
        1.0,
    )
    long_route_ratio_risk = _nonnegative_float(
        layout.site.optimization.get("operational_long_route_ratio_risk", 1.0),
        1.0,
    )
    missing_route_risk = _nonnegative_float(
        layout.site.optimization.get("operational_missing_route_risk", 1.0),
        1.0,
    )
    if not entry_nodes or not exit_nodes:
        return {
            "version": "phase5f-1",
            "status": "not_checked_no_entrance_or_exit",
            "route_length_model": "aisle_node_centroid_graph",
            "checked_stall_count": 0,
            "risk_count": 0,
            "risk_score": 0.0,
            "stall_route_risk_score": 0.0,
            "summary_risk_score": 0.0,
            "max_route_length": max_route_length,
            "max_turnaround_dependency_ratio": max_turnaround_dependency_ratio,
            "max_average_route_length": max_average_route_length,
            "max_long_route_ratio": max_long_route_ratio,
            "turnaround_dependency_risk": turnaround_dependency_risk,
            "turnaround_dependency_ratio_risk": turnaround_dependency_ratio_risk,
            "average_route_length_risk": average_route_length_risk,
            "long_route_ratio_risk": long_route_ratio_risk,
            "summary": _route_summary([]),
            "summary_risks": [],
            "routes": [],
        }

    forward = _weighted_adjacency(graph.edges, node_points, reverse=False)
    reverse = _weighted_adjacency(graph.edges, node_points, reverse=True)
    entry_distances = _shortest_distances(forward, entry_nodes)
    exit_distances = _shortest_distances(reverse, exit_nodes)
    turnaround_parent_ids = {
        aisle.parent_aisle_id
        for aisle in layout.aisles
        if aisle.role == "turnaround" and aisle.parent_aisle_id
    }

    routes = []
    risk_count = 0
    risk_score = 0.0
    for access in graph.stall_access:
        issues: list[str] = []
        aisle_node_id = access.aisle_node_id
        entry_length = _finite_distance(entry_distances.get(aisle_node_id)) if aisle_node_id else None
        exit_length = _finite_distance(exit_distances.get(aisle_node_id)) if aisle_node_id else None
        route_length = entry_length + exit_length if entry_length is not None and exit_length is not None else None
        depends_on_turnaround = bool(access.aisle_id and access.aisle_id in turnaround_parent_ids)
        stall_risk = 0.0
        if entry_length is None:
            issues.append("missing_entry_path")
            stall_risk += missing_route_risk
        if exit_length is None:
            issues.append("missing_exit_path")
            stall_risk += missing_route_risk
        if max_route_length is not None and route_length is not None and route_length > max_route_length + 1e-9:
            issues.append("route_length_exceeds_limit")
            stall_risk += 1.0
        if depends_on_turnaround and turnaround_dependency_risk > 0:
            issues.append("depends_on_dead_end_turnaround")
            stall_risk += turnaround_dependency_risk
        if stall_risk:
            risk_count += 1
            risk_score += stall_risk
        routes.append(
            {
                "stall_id": access.stall_id,
                "aisle_id": access.aisle_id,
                "aisle_node_id": aisle_node_id,
                "entry_path_length": entry_length,
                "exit_path_length": exit_length,
                "route_length": route_length,
                "depends_on_dead_end_turnaround": depends_on_turnaround,
                "issues": issues,
                "risk_score": float(stall_risk),
            }
        )

    summary = _route_summary(routes)
    summary_risks = _route_summary_risks(
        summary,
        max_turnaround_dependency_ratio,
        turnaround_dependency_ratio_risk,
        max_average_route_length,
        average_route_length_risk,
        max_long_route_ratio,
        long_route_ratio_risk,
    )
    summary_risk_score = sum(float(item["risk_score"]) for item in summary_risks)
    return {
        "version": "phase5f-1",
        "status": "active",
        "route_length_model": "aisle_node_centroid_graph",
        "checked_stall_count": len(routes),
        "risk_count": risk_count + len(summary_risks),
        "risk_score": float(risk_score + summary_risk_score),
        "stall_route_risk_score": float(risk_score),
        "summary_risk_score": float(summary_risk_score),
        "max_route_length": max_route_length,
        "max_turnaround_dependency_ratio": max_turnaround_dependency_ratio,
        "max_average_route_length": max_average_route_length,
        "max_long_route_ratio": max_long_route_ratio,
        "turnaround_dependency_risk": turnaround_dependency_risk,
        "turnaround_dependency_ratio_risk": turnaround_dependency_ratio_risk,
        "average_route_length_risk": average_route_length_risk,
        "long_route_ratio_risk": long_route_ratio_risk,
        "summary": summary,
        "summary_risks": summary_risks,
        "routes": routes,
    }


def _directionality_risk_reports(layout: LayoutResult) -> dict[str, Any]:
    graph = build_traffic_graph(layout)
    entry_nodes = {_entrance_node_id(entrance.id) for entrance in layout.site.entrances if _allows_entry(entrance)}
    exit_nodes = {_entrance_node_id(entrance.id) for entrance in layout.site.entrances if _allows_exit(entrance)}
    issue_risk = _nonnegative_float(
        layout.site.optimization.get("operational_directionality_issue_risk", 0.0),
        0.0,
    )
    max_issue_ratio = _optional_ratio(layout.site.optimization.get("operational_max_directionality_issue_ratio"))
    issue_ratio_risk = _nonnegative_float(
        layout.site.optimization.get("operational_directionality_issue_ratio_risk", 1.0),
        1.0,
    )
    if not entry_nodes or not exit_nodes:
        summary = _directionality_summary([], [], len(graph.stall_access))
        return {
            "version": "phase5g-1",
            "status": "not_checked_no_entrance_or_exit",
            "risk_count": 0,
            "risk_score": 0.0,
            "stall_issue_risk_score": 0.0,
            "summary_risk_score": 0.0,
            "directionality_issue_risk": issue_risk,
            "max_directionality_issue_ratio": max_issue_ratio,
            "directionality_issue_ratio_risk": issue_ratio_risk,
            "summary": summary,
            "summary_risks": [],
            "node_issues": [],
            "stall_issues": [],
        }

    reachable_from_entries = _reachable_node_ids(graph.edges, entry_nodes, reverse=False)
    can_reach_exits = _reachable_node_ids(graph.edges, exit_nodes, reverse=True)
    node_issues = _directionality_node_issues(graph, reachable_from_entries, can_reach_exits)
    node_issue_by_id = {item["node_id"]: item for item in node_issues}
    stall_issues = _directionality_stall_issues(graph.stall_access, node_issue_by_id, issue_risk)
    stall_issue_risk_score = sum(float(item["risk_score"]) for item in stall_issues)
    summary = _directionality_summary(node_issues, stall_issues, len(graph.stall_access))
    summary_risks = _directionality_summary_risks(summary, max_issue_ratio, issue_ratio_risk)
    summary_risk_score = sum(float(item["risk_score"]) for item in summary_risks)
    return {
        "version": "phase5g-1",
        "status": "active",
        "risk_count": len([item for item in stall_issues if float(item["risk_score"]) > 0]) + len(summary_risks),
        "risk_score": float(stall_issue_risk_score + summary_risk_score),
        "stall_issue_risk_score": float(stall_issue_risk_score),
        "summary_risk_score": float(summary_risk_score),
        "directionality_issue_risk": issue_risk,
        "max_directionality_issue_ratio": max_issue_ratio,
        "directionality_issue_ratio_risk": issue_ratio_risk,
        "summary": summary,
        "summary_risks": summary_risks,
        "node_issues": node_issues,
        "stall_issues": stall_issues,
    }


_PEDESTRIAN_WATCH_SOURCES = frozenset({"pedestrian_route", "accessible_route"})
_AREA_EPSILON = 1e-6


def _pedestrian_conflict_reports(layout: LayoutResult) -> dict[str, Any]:
    """Soft proximity/crossing proxy between vehicles and pedestrian/accessible routes.

    Default risk is 0. Not a crossing simulation or pedestrian-capacity proof.
    """
    clearance = _nonnegative_float(
        layout.site.optimization.get("operational_pedestrian_conflict_clearance", 0.0),
        0.0,
    )
    per_issue = _nonnegative_float(
        layout.site.optimization.get("operational_pedestrian_conflict_risk", 0.0),
        0.0,
    )
    routes = _pedestrian_watch_routes(layout.site)
    empty = {
        "version": "phase5r-1",
        "status": "not_applicable",
        "risk_count": 0,
        "risk_score": 0.0,
        "clearance": clearance,
        "per_issue_risk": per_issue,
        "issues": [],
        "summary": {
            "route_count": 0,
            "stall_near_count": 0,
            "aisle_cross_count": 0,
            "aisle_near_count": 0,
        },
    }
    if not routes:
        return empty
    issues: list[dict[str, Any]] = []
    for stall in layout.stalls:
        polygon = ShapelyPolygon(stall.polygon)
        for route_id, source, geometry in routes:
            distance = float(polygon.distance(geometry))
            if distance > clearance + 1e-9:
                continue
            issues.append(
                {
                    "kind": "stall_touches_pedestrian_route" if distance <= 1e-9 else "stall_near_pedestrian_route",
                    "stall_id": stall.id,
                    "served_by_aisle_id": stall.served_by_aisle_id,
                    "route_id": route_id,
                    "route_source": source,
                    "distance": distance,
                    "risk_score": per_issue,
                }
            )
    for aisle in layout.aisles:
        polygon = ShapelyPolygon(aisle.polygon)
        for route_id, source, geometry in routes:
            overlap = polygon.intersection(geometry).area if not polygon.is_empty and not geometry.is_empty else 0.0
            distance = float(polygon.distance(geometry))
            if overlap > _AREA_EPSILON or (polygon.intersects(geometry) and distance <= 1e-9):
                issues.append(
                    {
                        "kind": "aisle_crosses_pedestrian_route",
                        "aisle_id": aisle.id,
                        "aisle_role": aisle.role,
                        "route_id": route_id,
                        "route_source": source,
                        "overlap_area": float(overlap),
                        "distance": distance,
                        "risk_score": per_issue,
                    }
                )
            elif 0.0 < distance <= clearance + 1e-9:
                issues.append(
                    {
                        "kind": "aisle_near_pedestrian_route",
                        "aisle_id": aisle.id,
                        "aisle_role": aisle.role,
                        "route_id": route_id,
                        "route_source": source,
                        "distance": distance,
                        "risk_score": per_issue,
                    }
                )
    stall_near = sum(1 for item in issues if str(item["kind"]).startswith("stall_"))
    aisle_cross = sum(1 for item in issues if item["kind"] == "aisle_crosses_pedestrian_route")
    aisle_near = sum(1 for item in issues if item["kind"] == "aisle_near_pedestrian_route")
    return {
        "version": "phase5r-1",
        "status": "report_only",
        "risk_count": len(issues),
        "risk_score": float(len(issues) * per_issue),
        "clearance": clearance,
        "per_issue_risk": per_issue,
        "issues": issues,
        "summary": {
            "route_count": len(routes),
            "stall_near_count": stall_near,
            "aisle_cross_count": aisle_cross,
            "aisle_near_count": aisle_near,
        },
    }


def _pedestrian_watch_routes(site: SiteSpec) -> list[tuple[str, str, Any]]:
    try:
        declared = declared_constraint_geometries(site, include_advisory=True)
    except ValueError:
        return []
    routes: list[tuple[str, str, Any]] = []
    for item in declared:
        if item.source not in _PEDESTRIAN_WATCH_SOURCES:
            continue
        if item.base_geometry is None or item.base_geometry.is_empty:
            continue
        routes.append((item.id, item.source, item.base_geometry))
    return routes


def _narrow_two_way_risk_reports(layout: LayoutResult) -> dict[str, Any]:
    aisle_class = _selected_aisle_class(layout.site)
    passing_bays = _passing_bay_markers(layout.site)
    min_passing_bays = _optional_nonnegative_int(
        layout.site.optimization.get("operational_min_passing_bays")
    )
    issue_risk = _nonnegative_float(
        layout.site.optimization.get("operational_narrow_two_way_issue_risk", 0.0),
        0.0,
    )
    max_stall_ratio = _optional_ratio(layout.site.optimization.get("operational_max_narrow_two_way_stall_ratio"))
    stall_ratio_risk = _nonnegative_float(
        layout.site.optimization.get("operational_narrow_two_way_stall_ratio_risk", 1.0),
        1.0,
    )
    passing_bay_touch_tolerance = _nonnegative_float(
        layout.site.optimization.get("operational_passing_bay_touch_tolerance", 0.25),
        0.25,
    )
    min_passing_bay_area = _optional_nonnegative_float(
        layout.site.optimization.get("operational_min_passing_bay_area")
    )
    passing_bay_geometry_issue_risk = _nonnegative_float(
        layout.site.optimization.get("operational_passing_bay_geometry_issue_risk", 0.0),
        0.0,
    )
    max_passing_bay_spacing = _optional_nonnegative_float(
        layout.site.optimization.get("operational_max_passing_bay_spacing")
    )
    passing_bay_spacing_risk = _nonnegative_float(
        layout.site.optimization.get("operational_passing_bay_spacing_risk", 1.0),
        1.0,
    )
    meeting_gap_risk = _nonnegative_float(
        layout.site.optimization.get("operational_narrow_two_way_meeting_gap_risk", 0.0),
        0.0,
    )
    junction_merge_risk = _nonnegative_float(
        layout.site.optimization.get("operational_narrow_two_way_junction_merge_risk", 0.0),
        0.0,
    )
    passing_bay_shortage_risk = _nonnegative_float(
        layout.site.optimization.get("operational_passing_bay_shortage_risk", 1.0),
        1.0,
    )
    if not _is_narrow_two_way_class(aisle_class):
        summary = _narrow_two_way_summary(
            [],
            [],
            len(layout.stalls),
            aisle_class,
            passing_bays,
            [],
            [],
            [],
            [],
            min_passing_bays,
        )
        return {
            "version": "phase5q-1",
            "status": "not_applicable",
            "risk_count": 0,
            "risk_score": 0.0,
            "stall_issue_risk_score": 0.0,
            "passing_bay_issue_risk_score": 0.0,
            "passing_bay_spacing_risk_score": 0.0,
            "meeting_risk_score": 0.0,
            "junction_merge_risk_score": 0.0,
            "summary_risk_score": 0.0,
            "narrow_two_way_issue_risk": issue_risk,
            "max_narrow_two_way_stall_ratio": max_stall_ratio,
            "narrow_two_way_stall_ratio_risk": stall_ratio_risk,
            "passing_bay_touch_tolerance": passing_bay_touch_tolerance,
            "min_passing_bay_area": min_passing_bay_area,
            "passing_bay_geometry_issue_risk": passing_bay_geometry_issue_risk,
            "max_passing_bay_spacing": max_passing_bay_spacing,
            "passing_bay_spacing_risk": passing_bay_spacing_risk,
            "meeting_gap_risk": meeting_gap_risk,
            "junction_merge_risk": junction_merge_risk,
            "min_passing_bays": min_passing_bays,
            "passing_bay_shortage_risk": passing_bay_shortage_risk,
            "selected_aisle_class": _aisle_class_report(aisle_class),
            "passing_bay_model_available": summary["passing_bay_model_available"],
            "passing_bays": passing_bays,
            "passing_bay_spacing": [],
            "meeting_risks": [],
            "junction_merge_risks": [],
            "summary": summary,
            "summary_risks": [],
            "aisle_issues": [],
            "stall_issues": [],
        }

    narrow_aisles = [aisle for aisle in layout.aisles if aisle.role != "turnaround"]
    passing_bay_reports = _passing_bay_reports(
        passing_bays,
        narrow_aisles,
        passing_bay_touch_tolerance,
        min_passing_bay_area,
        passing_bay_geometry_issue_risk,
    )
    passing_bay_spacing_reports = _passing_bay_spacing_reports(
        narrow_aisles,
        passing_bay_reports,
        max_passing_bay_spacing,
        passing_bay_spacing_risk,
        layout.site,
        layout.aisles,
    )
    meeting_risks = _narrow_two_way_meeting_risks(
        passing_bay_spacing_reports,
        meeting_gap_risk,
    )
    junction_merge_risks = _narrow_two_way_junction_merge_risks(
        passing_bay_spacing_reports,
        junction_merge_risk,
    )
    usable_passing_bay_count = sum(1 for item in passing_bay_reports if item["usable"])
    passing_bay_model_available = bool(passing_bay_reports)
    aisle_issue = (
        "narrow_two_way_passing_bay_spacing_checked"
        if usable_passing_bay_count
        else "narrow_two_way_without_usable_passing_bay"
        if passing_bay_model_available
        else "narrow_two_way_without_passing_bay_model"
    )
    stall_issue = (
        "stall_served_by_narrow_two_way_aisle_pending_passing_bay_spacing_check"
        if usable_passing_bay_count
        else "stall_served_by_narrow_two_way_aisle_without_usable_passing_bay"
        if passing_bay_model_available
        else "stall_served_by_narrow_two_way_aisle_without_passing_bay_model"
    )
    aisle_issues = [
        {
            "aisle_id": aisle.id,
            "role": aisle.role,
            "issue": aisle_issue,
            "passing_bay_model_available": passing_bay_model_available,
            "passing_bay_marker_count": len(passing_bays),
        }
        for aisle in layout.aisles
        if aisle.role != "turnaround"
    ]
    narrow_aisle_ids = {item["aisle_id"] for item in aisle_issues}
    stall_issues = [
        {
            "stall_id": stall.id,
            "aisle_id": stall.served_by_aisle_id,
            "issue": stall_issue,
            "risk_score": float(issue_risk),
        }
        for stall in layout.stalls
        if stall.served_by_aisle_id in narrow_aisle_ids
    ]
    stall_issue_risk_score = sum(float(item["risk_score"]) for item in stall_issues)
    passing_bay_issue_risk_score = sum(float(item["risk_score"]) for item in passing_bay_reports)
    passing_bay_spacing_risk_score = sum(float(item["risk_score"]) for item in passing_bay_spacing_reports)
    meeting_risk_score = sum(float(item["risk_score"]) for item in meeting_risks)
    junction_merge_risk_score = sum(float(item["risk_score"]) for item in junction_merge_risks)
    summary = _narrow_two_way_summary(
        aisle_issues,
        stall_issues,
        len(layout.stalls),
        aisle_class,
        passing_bays,
        passing_bay_reports,
        passing_bay_spacing_reports,
        meeting_risks,
        junction_merge_risks,
        min_passing_bays,
    )
    summary_risks = _narrow_two_way_summary_risks(
        summary,
        max_stall_ratio,
        stall_ratio_risk,
        passing_bay_shortage_risk,
    )
    summary_risk_score = sum(float(item["risk_score"]) for item in summary_risks)
    return {
        "version": "phase5q-1",
        "status": "active",
        "risk_count": (
            len([item for item in stall_issues if float(item["risk_score"]) > 0])
            + len([item for item in passing_bay_reports if float(item["risk_score"]) > 0])
            + len([item for item in passing_bay_spacing_reports if float(item["risk_score"]) > 0])
            + len([item for item in meeting_risks if float(item["risk_score"]) > 0])
            + len([item for item in junction_merge_risks if float(item["risk_score"]) > 0])
            + len(summary_risks)
        ),
        "risk_score": float(
            stall_issue_risk_score
            + passing_bay_issue_risk_score
            + passing_bay_spacing_risk_score
            + meeting_risk_score
            + junction_merge_risk_score
            + summary_risk_score
        ),
        "stall_issue_risk_score": float(stall_issue_risk_score),
        "passing_bay_issue_risk_score": float(passing_bay_issue_risk_score),
        "passing_bay_spacing_risk_score": float(passing_bay_spacing_risk_score),
        "meeting_risk_score": float(meeting_risk_score),
        "junction_merge_risk_score": float(junction_merge_risk_score),
        "summary_risk_score": float(summary_risk_score),
        "narrow_two_way_issue_risk": issue_risk,
        "max_narrow_two_way_stall_ratio": max_stall_ratio,
        "narrow_two_way_stall_ratio_risk": stall_ratio_risk,
        "passing_bay_touch_tolerance": passing_bay_touch_tolerance,
        "min_passing_bay_area": min_passing_bay_area,
        "passing_bay_geometry_issue_risk": passing_bay_geometry_issue_risk,
        "max_passing_bay_spacing": max_passing_bay_spacing,
        "passing_bay_spacing_risk": passing_bay_spacing_risk,
        "meeting_gap_risk": meeting_gap_risk,
        "junction_merge_risk": junction_merge_risk,
        "min_passing_bays": min_passing_bays,
        "passing_bay_shortage_risk": passing_bay_shortage_risk,
        "selected_aisle_class": _aisle_class_report(aisle_class),
        "passing_bay_model_available": summary["passing_bay_model_available"],
        "passing_bays": passing_bay_reports,
        "passing_bay_spacing": passing_bay_spacing_reports,
        "meeting_risks": meeting_risks,
        "junction_merge_risks": junction_merge_risks,
        "summary": summary,
        "summary_risks": summary_risks,
        "aisle_issues": aisle_issues,
        "stall_issues": stall_issues,
    }


def _narrow_two_way_summary_risks(
    summary: dict[str, Any],
    max_stall_ratio: float | None,
    stall_ratio_risk: float,
    passing_bay_shortage_risk: float,
) -> list[dict[str, Any]]:
    risks: list[dict[str, Any]] = []
    ratio = summary.get("affected_stall_ratio")
    if (
        max_stall_ratio is not None
        and isinstance(ratio, int | float)
        and float(ratio) > max_stall_ratio + 1e-9
    ):
        risks.append(
            {
                "id": "OQ-NARROW-TWO-WAY-STALL-RATIO",
                "issue": "narrow_two_way_stall_ratio_exceeds_limit",
                "affected_stall_ratio": float(ratio),
                "max_narrow_two_way_stall_ratio": max_stall_ratio,
                "affected_stall_count": summary["affected_stall_count"],
                "checked_stall_count": summary["checked_stall_count"],
                "risk_score": float(stall_ratio_risk),
            }
        )
    shortage_count = summary.get("passing_bay_shortage_count")
    if isinstance(shortage_count, int | float) and shortage_count > 0:
        risks.append(
            {
                "id": "OQ-NARROW-TWO-WAY-PASSING-BAY-SHORTAGE",
                "issue": "passing_bay_count_below_minimum",
                "passing_bay_marker_count": summary["passing_bay_marker_count"],
                "usable_passing_bay_count": summary["usable_passing_bay_count"],
                "min_passing_bays": summary["min_passing_bays"],
                "passing_bay_shortage_count": int(shortage_count),
                "risk_score": float(shortage_count * passing_bay_shortage_risk),
            }
        )
    return risks


def _directionality_summary_risks(
    summary: dict[str, Any],
    max_issue_ratio: float | None,
    issue_ratio_risk: float,
) -> list[dict[str, Any]]:
    ratio = summary.get("stall_issue_ratio")
    if (
        max_issue_ratio is not None
        and isinstance(ratio, int | float)
        and float(ratio) > max_issue_ratio + 1e-9
    ):
        return [
            {
                "id": "OQ-DIRECTIONALITY-STALL-ISSUE-RATIO",
                "issue": "directionality_stall_issue_ratio_exceeds_limit",
                "stall_issue_ratio": float(ratio),
                "max_directionality_issue_ratio": max_issue_ratio,
                "stall_issue_count": summary["stall_issue_count"],
                "checked_stall_count": summary["checked_stall_count"],
                "risk_score": float(issue_ratio_risk),
            }
        ]
    return []


def _narrow_two_way_meeting_risks(
    spacing_reports: list[dict[str, Any]],
    meeting_gap_risk: float,
) -> list[dict[str, Any]]:
    risks: list[dict[str, Any]] = []
    for spacing in spacing_reports:
        aisle_id = spacing.get("aisle_id")
        gaps = spacing.get("gaps", [])
        if not isinstance(gaps, list):
            continue
        risk_index = 1
        for gap in gaps:
            if not isinstance(gap, dict) or not gap.get("exceeds_limit"):
                continue
            issue = _meeting_issue_for_gap(gap)
            risks.append(
                {
                    "id": f"OQ-NARROW-TWO-WAY-MEETING-{aisle_id}-{risk_index:03d}",
                    "aisle_id": aisle_id,
                    "issue": issue,
                    "model": "passing_bay_gap_proxy",
                    "segment_type": gap["segment_type"],
                    "start": gap["start"],
                    "end": gap["end"],
                    "length": gap["length"],
                    "start_kind": gap["start_kind"],
                    "start_id": gap["start_id"],
                    "start_network_kind": gap["start_network_kind"],
                    "start_network_id": gap["start_network_id"],
                    "end_kind": gap["end_kind"],
                    "end_id": gap["end_id"],
                    "end_network_kind": gap["end_network_kind"],
                    "end_network_id": gap["end_network_id"],
                    "network_segment_type": gap["network_segment_type"],
                    "max_passing_bay_spacing": spacing.get("max_passing_bay_spacing"),
                    "risk_score": float(meeting_gap_risk),
                }
            )
            risk_index += 1
    return risks


def _narrow_two_way_junction_merge_risks(
    spacing_reports: list[dict[str, Any]],
    junction_merge_risk: float,
) -> list[dict[str, Any]]:
    approaches_by_junction: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for spacing in spacing_reports:
        aisle_id = spacing.get("aisle_id")
        if aisle_id is None:
            continue
        gaps = spacing.get("gaps", [])
        if not isinstance(gaps, list):
            continue
        for gap in gaps:
            if not isinstance(gap, dict):
                continue
            for side in ("start", "end"):
                if gap.get(f"{side}_network_kind") != "aisle_junction":
                    continue
                remote_ids = _junction_network_ids(gap.get(f"{side}_network_id"))
                for remote_id in remote_ids:
                    key = tuple(sorted((str(aisle_id), remote_id)))
                    opposite_side = "end" if side == "start" else "start"
                    approaches_by_junction.setdefault(key, []).append(
                        {
                            "aisle_id": str(aisle_id),
                            "junction_aisle_id": remote_id,
                            "junction_side": side,
                            "opposite_network_kind": gap.get(f"{opposite_side}_network_kind"),
                            "opposite_network_id": gap.get(f"{opposite_side}_network_id"),
                            "segment_type": gap.get("segment_type"),
                            "network_segment_type": gap.get("network_segment_type"),
                            "length": float(gap.get("length", 0.0)),
                            "exceeds_limit": bool(gap.get("exceeds_limit")),
                            "has_refuge": gap.get(f"{opposite_side}_network_kind") == "passing_bay_refuge",
                        }
                    )

    risks: list[dict[str, Any]] = []
    for index, (junction_key, approaches) in enumerate(sorted(approaches_by_junction.items()), start=1):
        unique_approach_keys = {
            (
                item["aisle_id"],
                item["junction_side"],
                item["opposite_network_kind"],
                item["opposite_network_id"],
            )
            for item in approaches
        }
        approach_count = len(unique_approach_keys)
        if approach_count < 3:
            continue
        refuge_approach_count = sum(1 for item in approaches if item["has_refuge"])
        overlong_approach_count = sum(1 for item in approaches if item["exceeds_limit"])
        issues: list[str] = []
        if refuge_approach_count == 0:
            issues.append("multi_approach_junction_without_refuge")
        if overlong_approach_count:
            issues.append("multi_approach_junction_with_overlong_approach")
        if not issues:
            continue
        risks.append(
            {
                "id": f"OQ-NARROW-TWO-WAY-JUNCTION-MERGE-{index:03d}",
                "issue": issues[0],
                "issues": issues,
                "junction_aisle_ids": list(junction_key),
                "approach_count": approach_count,
                "refuge_approach_count": refuge_approach_count,
                "overlong_approach_count": overlong_approach_count,
                "approaches": approaches,
                "risk_score": float(junction_merge_risk),
            }
        )
    return risks


def _junction_network_ids(raw: object) -> list[str]:
    if raw is None:
        return []
    return [item.strip() for item in str(raw).split(",") if item.strip()]


def _meeting_issue_for_gap(gap: dict[str, Any]) -> str:
    network_segment_type = gap.get("network_segment_type")
    if network_segment_type == "entrance_to_terminal":
        return "entrance_to_terminal_without_meeting_refuge"
    if network_segment_type == "entrance_to_junction":
        return "entrance_to_junction_gap_exceeds_limit"
    if network_segment_type == "entrance_to_refuge":
        return "entrance_to_refuge_gap_exceeds_limit"
    if network_segment_type == "junction_to_terminal":
        return "junction_to_terminal_gap_exceeds_limit"
    if network_segment_type == "junction_to_refuge":
        return "junction_to_refuge_gap_exceeds_limit"
    if network_segment_type == "junction_to_junction":
        return "junction_to_junction_gap_exceeds_limit"
    if network_segment_type == "terminal_to_refuge":
        return "terminal_to_refuge_gap_exceeds_limit"
    segment_type = gap.get("segment_type")
    if segment_type == "no_passing_bay_full_aisle":
        return "full_aisle_without_meeting_refuge"
    return "refuge_to_refuge_gap_exceeds_limit"


def _route_summary_risks(
    summary: dict[str, Any],
    max_turnaround_dependency_ratio: float | None,
    turnaround_dependency_ratio_risk: float,
    max_average_route_length: float | None,
    average_route_length_risk: float,
    max_long_route_ratio: float | None,
    long_route_ratio_risk: float,
) -> list[dict[str, Any]]:
    risks: list[dict[str, Any]] = []
    ratio = summary.get("turnaround_dependency_ratio")
    if (
        max_turnaround_dependency_ratio is not None
        and isinstance(ratio, int | float)
        and float(ratio) > max_turnaround_dependency_ratio + 1e-9
    ):
        risks.append(
            {
                "id": "OQ-ROUTE-SUMMARY-TURNAROUND-RATIO",
                "issue": "turnaround_dependency_ratio_exceeds_limit",
                "turnaround_dependency_ratio": float(ratio),
                "max_turnaround_dependency_ratio": max_turnaround_dependency_ratio,
                "turnaround_dependency_count": summary["turnaround_dependency_count"],
                "checked_stall_count": summary["checked_stall_count"],
                "risk_score": float(turnaround_dependency_ratio_risk),
            }
        )
    average_route_length = summary.get("average_route_length")
    if (
        max_average_route_length is not None
        and isinstance(average_route_length, int | float)
        and float(average_route_length) > max_average_route_length + 1e-9
    ):
        risks.append(
            {
                "id": "OQ-ROUTE-SUMMARY-AVERAGE-LENGTH",
                "issue": "average_route_length_exceeds_limit",
                "average_route_length": float(average_route_length),
                "max_average_route_length": max_average_route_length,
                "checked_stall_count": summary["checked_stall_count"],
                "risk_score": float(average_route_length_risk),
            }
        )
    long_route_ratio = summary.get("long_route_ratio")
    if (
        max_long_route_ratio is not None
        and isinstance(long_route_ratio, int | float)
        and float(long_route_ratio) > max_long_route_ratio + 1e-9
    ):
        risks.append(
            {
                "id": "OQ-ROUTE-SUMMARY-LONG-ROUTE-RATIO",
                "issue": "long_route_ratio_exceeds_limit",
                "long_route_ratio": float(long_route_ratio),
                "max_long_route_ratio": max_long_route_ratio,
                "route_length_exceeds_limit_count": summary["route_length_exceeds_limit_count"],
                "checked_stall_count": summary["checked_stall_count"],
                "risk_score": float(long_route_ratio_risk),
            }
        )
    return risks


def _operational_quality_mode(site: SiteSpec) -> str:
    raw = site.optimization.get("operational_quality_mode", "score_only")
    mode = str(raw)
    if mode in {"score_only", "promotion_gate", "hard_reject"}:
        return mode
    return "score_only"


def _max_allowed_risk_score(site: SiteSpec) -> float | None:
    raw = site.optimization.get("operational_max_risk_score")
    if raw is None:
        return None
    try:
        return max(float(raw), 0.0)
    except (TypeError, ValueError):
        return None


def _optional_nonnegative_float(raw: object) -> float | None:
    if raw is None:
        return None
    try:
        return max(float(raw), 0.0)
    except (TypeError, ValueError):
        return None


def _optional_nonnegative_int(raw: object) -> int | None:
    value = _optional_nonnegative_float(raw)
    if value is None:
        return None
    return int(value)


def _optional_ratio(raw: object) -> float | None:
    value = _optional_nonnegative_float(raw)
    if value is None:
        return None
    return min(value, 1.0)


def _blocking_conflicts(
    junctions: list[dict[str, Any]],
    entrance_throats: list[dict[str, Any]],
    route_risks: dict[str, Any],
    directionality_risks: dict[str, Any],
    narrow_two_way_risks: dict[str, Any],
    pedestrian_conflicts: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    for junction in junctions:
        for stall in _stall_conflicts(junction):
            conflicts.append(
                {
                    "source_type": "junction",
                    "source_id": junction["id"],
                    "aisle_ids": list(junction["aisle_ids"]),
                    "stall_id": stall["stall_id"],
                    "served_by_aisle_id": stall["served_by_aisle_id"],
                    "aisle_side": stall["aisle_side"],
                    "overlap_area": stall["overlap_area"],
                    "distance_to_center": stall["distance_to_center"],
                }
            )
    for throat in entrance_throats:
        for stall in _stall_conflicts(throat):
            conflicts.append(
                {
                    "source_type": "entrance_throat",
                    "source_id": throat["id"],
                    "entrance_id": throat["entrance_id"],
                    "stall_id": stall["stall_id"],
                    "served_by_aisle_id": stall["served_by_aisle_id"],
                    "aisle_side": stall["aisle_side"],
                    "overlap_area": stall["overlap_area"],
                    "distance_to_center": stall["distance_to_center"],
                }
            )
    for route in _route_conflicts(route_risks):
        conflicts.append(route)
    for summary_risk in _route_summary_conflicts(route_risks):
        conflicts.append(summary_risk)
    for directionality in _directionality_conflicts(directionality_risks):
        conflicts.append(directionality)
    for narrow_two_way in _narrow_two_way_conflicts(narrow_two_way_risks):
        conflicts.append(narrow_two_way)
    for item in _pedestrian_conflict_conflicts(pedestrian_conflicts or {}):
        conflicts.append(item)
    return conflicts


def _pedestrian_conflict_conflicts(report: dict[str, Any]) -> list[dict[str, Any]]:
    raw = report.get("issues", [])
    if not isinstance(raw, list):
        return []
    conflicts: list[dict[str, Any]] = []
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            continue
        conflicts.append(
            {
                "source_type": "pedestrian_conflict",
                "source_id": f"OQ-PED-{index}",
                "kind": item.get("kind"),
                "stall_id": item.get("stall_id"),
                "aisle_id": item.get("aisle_id"),
                "route_id": item.get("route_id"),
                "distance": item.get("distance"),
                "risk_score": item.get("risk_score"),
            }
        )
    return conflicts


def _stall_conflicts(report_item: dict[str, Any]) -> list[dict[str, Any]]:
    raw = report_item.get("conflicting_stalls", [])
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _route_conflicts(route_risks: dict[str, Any]) -> list[dict[str, Any]]:
    raw = route_risks.get("routes", [])
    if not isinstance(raw, list):
        return []
    conflicts = []
    for route in raw:
        if not isinstance(route, dict) or not route.get("issues"):
            continue
        conflicts.append(
            {
                "source_type": "stall_route",
                "source_id": f"OQ-ROUTE-{route['stall_id']}",
                "stall_id": route["stall_id"],
                "aisle_id": route["aisle_id"],
                "issues": list(route["issues"]),
                "entry_path_length": route["entry_path_length"],
                "exit_path_length": route["exit_path_length"],
                "route_length": route["route_length"],
                "risk_score": route["risk_score"],
            }
        )
    return conflicts


def _route_summary_conflicts(route_risks: dict[str, Any]) -> list[dict[str, Any]]:
    raw = route_risks.get("summary_risks", [])
    if not isinstance(raw, list):
        return []
    conflicts = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        conflict = {
            "source_type": "route_summary",
            "source_id": item["id"],
            "issue": item["issue"],
            "risk_score": item["risk_score"],
        }
        for key in (
            "turnaround_dependency_ratio",
            "max_turnaround_dependency_ratio",
            "turnaround_dependency_count",
            "average_route_length",
            "max_average_route_length",
            "long_route_ratio",
            "max_long_route_ratio",
            "route_length_exceeds_limit_count",
            "checked_stall_count",
        ):
            if key in item:
                conflict[key] = item[key]
        conflicts.append(conflict)
    return conflicts


def _directionality_conflicts(directionality_risks: dict[str, Any]) -> list[dict[str, Any]]:
    conflicts = []
    raw_stalls = directionality_risks.get("stall_issues", [])
    if isinstance(raw_stalls, list):
        for item in raw_stalls:
            if not isinstance(item, dict) or float(item.get("risk_score", 0.0)) <= 0:
                continue
            conflicts.append(
                {
                    "source_type": "directionality_stall",
                    "source_id": f"OQ-DIRECTIONALITY-{item['stall_id']}",
                    "stall_id": item["stall_id"],
                    "aisle_id": item["aisle_id"],
                    "aisle_node_id": item["aisle_node_id"],
                    "issue": item["issue"],
                    "node_issue": item["node_issue"],
                    "risk_score": item["risk_score"],
                }
            )
    raw_summary = directionality_risks.get("summary_risks", [])
    if isinstance(raw_summary, list):
        for item in raw_summary:
            if not isinstance(item, dict):
                continue
            conflicts.append(
                {
                    "source_type": "directionality_summary",
                    "source_id": item["id"],
                    "issue": item["issue"],
                    "stall_issue_ratio": item["stall_issue_ratio"],
                    "max_directionality_issue_ratio": item["max_directionality_issue_ratio"],
                    "stall_issue_count": item["stall_issue_count"],
                    "checked_stall_count": item["checked_stall_count"],
                    "risk_score": item["risk_score"],
                }
            )
    return conflicts


def _narrow_two_way_conflicts(narrow_two_way_risks: dict[str, Any]) -> list[dict[str, Any]]:
    conflicts = []
    raw_junction_merge = narrow_two_way_risks.get("junction_merge_risks", [])
    if isinstance(raw_junction_merge, list):
        for item in raw_junction_merge:
            if not isinstance(item, dict) or float(item.get("risk_score", 0.0)) <= 0:
                continue
            conflicts.append(
                {
                    "source_type": "narrow_two_way_junction_merge",
                    "source_id": item["id"],
                    "issue": item["issue"],
                    "issues": list(item.get("issues", [])),
                    "junction_aisle_ids": list(item.get("junction_aisle_ids", [])),
                    "approach_count": item["approach_count"],
                    "refuge_approach_count": item["refuge_approach_count"],
                    "overlong_approach_count": item["overlong_approach_count"],
                    "risk_score": item["risk_score"],
                }
            )
    raw_meeting = narrow_two_way_risks.get("meeting_risks", [])
    if isinstance(raw_meeting, list):
        for item in raw_meeting:
            if not isinstance(item, dict) or float(item.get("risk_score", 0.0)) <= 0:
                continue
            conflicts.append(
                {
                    "source_type": "narrow_two_way_meeting",
                    "source_id": item["id"],
                    "aisle_id": item["aisle_id"],
                    "issue": item["issue"],
                    "segment_type": item["segment_type"],
                    "network_segment_type": item["network_segment_type"],
                    "start": item["start"],
                    "end": item["end"],
                    "start_network_kind": item["start_network_kind"],
                    "start_network_id": item["start_network_id"],
                    "end_network_kind": item["end_network_kind"],
                    "end_network_id": item["end_network_id"],
                    "length": item["length"],
                    "max_passing_bay_spacing": item["max_passing_bay_spacing"],
                    "risk_score": item["risk_score"],
                }
            )
    raw_spacing = narrow_two_way_risks.get("passing_bay_spacing", [])
    if isinstance(raw_spacing, list):
        for item in raw_spacing:
            if not isinstance(item, dict) or float(item.get("risk_score", 0.0)) <= 0:
                continue
            conflicts.append(
                {
                    "source_type": "passing_bay_spacing",
                    "source_id": f"OQ-PASSING-BAY-SPACING-{item['aisle_id']}",
                    "aisle_id": item["aisle_id"],
                    "issue": item["issue"],
                    "centerline_length": item["centerline_length"],
                    "usable_passing_bay_count": item["usable_passing_bay_count"],
                    "exceeded_gap_count": item.get("exceeded_gap_count"),
                    "longest_unserved_gap": item["longest_unserved_gap"],
                    "longest_unserved_gap_type": item.get("longest_unserved_gap_type"),
                    "max_passing_bay_spacing": item["max_passing_bay_spacing"],
                    "risk_score": item["risk_score"],
                }
            )
    raw_passing_bays = narrow_two_way_risks.get("passing_bays", [])
    if isinstance(raw_passing_bays, list):
        for item in raw_passing_bays:
            if not isinstance(item, dict) or float(item.get("risk_score", 0.0)) <= 0:
                continue
            conflicts.append(
                {
                    "source_type": "passing_bay",
                    "source_id": f"OQ-PASSING-BAY-{item['id']}",
                    "passing_bay_id": item["id"],
                    "associated_aisle_id": item.get("associated_aisle_id"),
                    "usable": item.get("usable"),
                    "issues": list(item.get("issues", [])),
                    "risk_score": item["risk_score"],
                }
            )
    raw_stalls = narrow_two_way_risks.get("stall_issues", [])
    if isinstance(raw_stalls, list):
        for item in raw_stalls:
            if not isinstance(item, dict) or float(item.get("risk_score", 0.0)) <= 0:
                continue
            conflicts.append(
                {
                    "source_type": "narrow_two_way_stall",
                    "source_id": f"OQ-NARROW-TWO-WAY-{item['stall_id']}",
                    "stall_id": item["stall_id"],
                    "aisle_id": item["aisle_id"],
                    "issue": item["issue"],
                    "risk_score": item["risk_score"],
                }
            )
    raw_summary = narrow_two_way_risks.get("summary_risks", [])
    if isinstance(raw_summary, list):
        for item in raw_summary:
            if not isinstance(item, dict):
                continue
            conflict = {
                "source_type": "narrow_two_way_summary",
                "source_id": item["id"],
                "issue": item["issue"],
                "risk_score": item["risk_score"],
            }
            for key in (
                "affected_stall_ratio",
                "max_narrow_two_way_stall_ratio",
                "affected_stall_count",
                "checked_stall_count",
                "passing_bay_marker_count",
                "usable_passing_bay_count",
                "min_passing_bays",
                "passing_bay_shortage_count",
            ):
                if key in item:
                    conflict[key] = item[key]
            conflicts.append(conflict)
    return conflicts


def _entrance_node_id(entrance_id: str) -> str:
    return f"N-ENTRANCE-{entrance_id}"


def _allows_entry(entrance) -> bool:
    if entrance.mode == "shared":
        return True
    if entrance.mode == "entry_only":
        return True
    if entrance.mode == "exit_only":
        return False
    return "enter" in entrance.allowed_movements


def _allows_exit(entrance) -> bool:
    if entrance.mode == "shared":
        return True
    if entrance.mode == "entry_only":
        return False
    if entrance.mode == "exit_only":
        return True
    return "exit" in entrance.allowed_movements


def _nonnegative_float(raw: object, default: float) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = default
    return max(value, 0.0)
