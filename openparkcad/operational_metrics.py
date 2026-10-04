"""Operational graph distances, issue counts, and summary measurements.

These helpers aggregate observations without choosing report modes, risk
weights, promotion thresholds, or rejection policy.
"""

from __future__ import annotations

from heapq import heappop, heappush
from typing import Any

from openparkcad.models import SiteSpec


def _narrow_two_way_summary(
    aisle_issues: list[dict[str, Any]],
    stall_issues: list[dict[str, Any]],
    checked_stall_count: int,
    aisle_class,
    passing_bays: list[dict[str, Any]],
    passing_bay_reports: list[dict[str, Any]],
    passing_bay_spacing_reports: list[dict[str, Any]],
    meeting_risks: list[dict[str, Any]],
    junction_merge_risks: list[dict[str, Any]],
    min_passing_bays: int | None,
) -> dict[str, Any]:
    affected_stall_count = len(stall_issues)
    is_narrow_two_way = _is_narrow_two_way_class(aisle_class)
    passing_bay_marker_count = len(passing_bays)
    usable_passing_bay_count = sum(1 for item in passing_bay_reports if item.get("usable"))
    invalid_passing_bay_count = len(passing_bay_reports) - usable_passing_bay_count
    spacing_issue_count = sum(1 for item in passing_bay_spacing_reports if item.get("issue"))
    longest_spacing = _max_report_value(passing_bay_spacing_reports, "longest_unserved_gap")
    exceeded_gap_count = sum(int(item.get("exceeded_gap_count", 0)) for item in passing_bay_spacing_reports)
    endpoint_gap_count = sum(int(item.get("endpoint_gap_count", 0)) for item in passing_bay_spacing_reports)
    projected_junction_count = sum(
        int(item.get("projected_junction_count", 0)) for item in passing_bay_spacing_reports
    )
    junction_gap_count = sum(int(item.get("junction_gap_count", 0)) for item in passing_bay_spacing_reports)
    meeting_risk_counts = _issue_counts(meeting_risks)
    junction_merge_issue_counts = _junction_merge_issue_counts(junction_merge_risks)
    shortage_count = (
        max(min_passing_bays - usable_passing_bay_count, 0)
        if is_narrow_two_way and min_passing_bays is not None
        else 0
    )
    return {
        "selected_aisle_class": _aisle_class_report(aisle_class),
        "is_narrow_two_way": is_narrow_two_way,
        "passing_bay_model_available": bool(passing_bays),
        "passing_bay_marker_count": passing_bay_marker_count,
        "usable_passing_bay_count": usable_passing_bay_count,
        "invalid_passing_bay_count": invalid_passing_bay_count,
        "passing_bay_geometry_checked": is_narrow_two_way,
        "passing_bay_spacing_checked": bool(passing_bay_spacing_reports),
        "passing_bay_spacing_issue_count": spacing_issue_count,
        "passing_bay_spacing_exceeded_gap_count": exceeded_gap_count,
        "passing_bay_endpoint_gap_count": endpoint_gap_count,
        "passing_bay_projected_junction_count": projected_junction_count,
        "passing_bay_junction_gap_count": junction_gap_count,
        "longest_passing_bay_gap": longest_spacing,
        "longest_passing_bay_gap_type": _longest_spacing_gap_type(passing_bay_spacing_reports, longest_spacing),
        "meeting_risk_count": len(meeting_risks),
        "full_aisle_meeting_risk_count": meeting_risk_counts.get("full_aisle_without_meeting_refuge", 0),
        "endpoint_meeting_trap_count": _endpoint_meeting_risk_count(meeting_risk_counts),
        "entrance_meeting_trap_count": _entrance_meeting_risk_count(meeting_risk_counts),
        "junction_meeting_trap_count": _junction_meeting_risk_count(meeting_risk_counts),
        "mid_segment_meeting_risk_count": meeting_risk_counts.get("refuge_to_refuge_gap_exceeds_limit", 0),
        "meeting_risk_counts": meeting_risk_counts,
        "junction_merge_issue_count": len(junction_merge_risks),
        "junction_merge_missing_refuge_count": junction_merge_issue_counts.get("multi_approach_junction_without_refuge", 0),
        "junction_merge_overlong_approach_count": junction_merge_issue_counts.get("multi_approach_junction_with_overlong_approach", 0),
        "junction_merge_issue_counts": junction_merge_issue_counts,
        "min_passing_bays": min_passing_bays,
        "passing_bay_shortage_count": shortage_count,
        "narrow_two_way_aisle_count": len(aisle_issues),
        "affected_stall_count": affected_stall_count,
        "checked_stall_count": checked_stall_count,
        "affected_stall_ratio": (
            float(affected_stall_count / checked_stall_count)
            if checked_stall_count
            else 0.0
        ),
        "issue": (
            (
                "narrow_two_way_passing_bay_spacing_checked"
                if usable_passing_bay_count
                else "narrow_two_way_without_usable_passing_bay"
                if passing_bays
                else "narrow_two_way_without_passing_bay_model"
            )
            if aisle_issues
            else None
        ),
    }


def _directionality_node_issues(graph, reachable_from_entries: set[str], can_reach_exits: set[str]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for node in graph.nodes:
        if node.kind == "entrance":
            continue
        reachable = node.id in reachable_from_entries
        can_exit = node.id in can_reach_exits
        issue = None
        if reachable and not can_exit:
            issue = "one_way_trap"
        elif can_exit and not reachable:
            issue = "exit_only_fragment"
        elif not reachable and not can_exit:
            issue = "isolated_directional_fragment"
        if issue is None:
            continue
        issues.append(
            {
                "node_id": node.id,
                "aisle_id": node.ref_id,
                "node_kind": node.kind,
                "issue": issue,
                "reachable_from_entry": reachable,
                "can_reach_exit": can_exit,
            }
        )
    return issues


def _directionality_stall_issues(stall_access, node_issue_by_id: dict[str, dict[str, Any]], issue_risk: float) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for access in stall_access:
        if not access.aisle_node_id or access.aisle_node_id not in node_issue_by_id:
            continue
        node_issue = node_issue_by_id[access.aisle_node_id]
        issues.append(
            {
                "stall_id": access.stall_id,
                "aisle_id": access.aisle_id,
                "aisle_node_id": access.aisle_node_id,
                "issue": f"stall_on_{node_issue['issue']}",
                "node_issue": node_issue["issue"],
                "risk_score": float(issue_risk),
            }
        )
    return issues


def _directionality_summary(node_issues: list[dict[str, Any]], stall_issues: list[dict[str, Any]], checked_stall_count: int) -> dict[str, Any]:
    node_issue_counts = _issue_counts(node_issues)
    stall_issue_counts = _issue_counts(stall_issues)
    stall_issue_count = len(stall_issues)
    return {
        "checked_stall_count": checked_stall_count,
        "node_issue_count": len(node_issues),
        "stall_issue_count": stall_issue_count,
        "stall_issue_ratio": float(stall_issue_count / checked_stall_count) if checked_stall_count else 0.0,
        "one_way_trap_node_count": node_issue_counts.get("one_way_trap", 0),
        "exit_only_fragment_node_count": node_issue_counts.get("exit_only_fragment", 0),
        "isolated_directional_fragment_node_count": node_issue_counts.get("isolated_directional_fragment", 0),
        "stall_on_one_way_trap_count": stall_issue_counts.get("stall_on_one_way_trap", 0),
        "stall_on_exit_only_fragment_count": stall_issue_counts.get("stall_on_exit_only_fragment", 0),
        "stall_on_isolated_directional_fragment_count": stall_issue_counts.get("stall_on_isolated_directional_fragment", 0),
        "node_issue_counts": node_issue_counts,
        "stall_issue_counts": stall_issue_counts,
    }


def _issue_counts(items: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        issue = item.get("issue")
        if issue is None:
            continue
        counts[str(issue)] = counts.get(str(issue), 0) + 1
    return counts


def _junction_merge_issue_counts(items: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        issues = item.get("issues")
        if not isinstance(issues, list):
            issue = item.get("issue")
            issues = [issue] if issue is not None else []
        for issue in issues:
            counts[str(issue)] = counts.get(str(issue), 0) + 1
    return counts


def _selected_aisle_class(site: SiteSpec):
    if site.fixed_aisle_class:
        for aisle_class in site.aisle_classes:
            if aisle_class.id == site.fixed_aisle_class:
                return aisle_class
    for aisle_class in site.aisle_classes:
        if aisle_class.enabled:
            return aisle_class
    return None


def _is_narrow_two_way_class(aisle_class) -> bool:
    return bool(
        aisle_class
        and aisle_class.capacity == "single_vehicle"
        and aisle_class.directionality == "two_way"
    )


def _aisle_class_report(aisle_class) -> dict[str, Any] | None:
    if aisle_class is None:
        return None
    return {
        "id": aisle_class.id,
        "width": aisle_class.width,
        "capacity": aisle_class.capacity,
        "directionality": aisle_class.directionality,
        "centerline_crossing": aisle_class.centerline_crossing,
        "enabled": aisle_class.enabled,
    }


def _route_summary(routes: list[dict[str, Any]]) -> dict[str, Any]:
    finite_routes = [
        route
        for route in routes
        if isinstance(route.get("route_length"), int | float)
    ]
    issue_counts: dict[str, int] = {}
    for route in routes:
        issues = route.get("issues", [])
        if not isinstance(issues, list):
            continue
        for issue in issues:
            issue_counts[str(issue)] = issue_counts.get(str(issue), 0) + 1
    turnaround_dependency_count = len(
        [
            route
            for route in routes
            if bool(route.get("depends_on_dead_end_turnaround"))
        ]
    )
    long_route_count = issue_counts.get("route_length_exceeds_limit", 0)
    return {
        "checked_stall_count": len(routes),
        "route_with_length_count": len(finite_routes),
        "average_route_length": _average_route_length(finite_routes),
        "max_route_length": _max_route_length(finite_routes),
        "max_entry_path_length": _max_path_length(routes, "entry_path_length"),
        "max_exit_path_length": _max_path_length(routes, "exit_path_length"),
        "longest_route_stall_id": _longest_route_stall_id(finite_routes),
        "turnaround_dependency_count": turnaround_dependency_count,
        "turnaround_dependency_ratio": (
            float(turnaround_dependency_count / len(routes))
            if routes
            else 0.0
        ),
        "missing_entry_path_count": issue_counts.get("missing_entry_path", 0),
        "missing_exit_path_count": issue_counts.get("missing_exit_path", 0),
        "route_length_exceeds_limit_count": issue_counts.get("route_length_exceeds_limit", 0),
        "long_route_ratio": float(long_route_count / len(routes)) if routes else 0.0,
        "depends_on_dead_end_turnaround_count": issue_counts.get("depends_on_dead_end_turnaround", 0),
        "issue_counts": issue_counts,
    }


def _weighted_adjacency(edges, node_points: dict[str, tuple[float, float]], reverse: bool) -> dict[str, list[tuple[str, float]]]:
    adjacency: dict[str, list[tuple[str, float]]] = {}
    for edge in edges:
        _add_weighted_arc(adjacency, edge.from_node_id, edge.to_node_id, _edge_weight(edge.from_node_id, edge.to_node_id, node_points))
        if edge.directionality == "two_way":
            _add_weighted_arc(adjacency, edge.to_node_id, edge.from_node_id, _edge_weight(edge.to_node_id, edge.from_node_id, node_points))
    if not reverse:
        return adjacency
    reversed_adjacency: dict[str, list[tuple[str, float]]] = {}
    for source, targets in adjacency.items():
        for target, weight in targets:
            _add_weighted_arc(reversed_adjacency, target, source, weight)
    return reversed_adjacency


def _reachable_node_ids(edges, starts: set[str], reverse: bool) -> set[str]:
    adjacency: dict[str, set[str]] = {}
    for edge in edges:
        _add_arc(adjacency, edge.from_node_id, edge.to_node_id)
        if edge.directionality == "two_way":
            _add_arc(adjacency, edge.to_node_id, edge.from_node_id)
    if reverse:
        reversed_adjacency: dict[str, set[str]] = {}
        for source, targets in adjacency.items():
            for target in targets:
                _add_arc(reversed_adjacency, target, source)
        adjacency = reversed_adjacency

    seen: set[str] = set()
    stack = list(starts)
    while stack:
        node_id = stack.pop()
        if node_id in seen:
            continue
        seen.add(node_id)
        stack.extend(sorted(adjacency.get(node_id, set()) - seen))
    return seen


def _shortest_distances(adjacency: dict[str, list[tuple[str, float]]], starts: set[str]) -> dict[str, float]:
    distances: dict[str, float] = {}
    heap: list[tuple[float, str]] = []
    for start in sorted(starts):
        heappush(heap, (0.0, start))
    while heap:
        distance, node_id = heappop(heap)
        if node_id in distances:
            continue
        distances[node_id] = distance
        for target, weight in adjacency.get(node_id, []):
            if target not in distances:
                heappush(heap, (distance + weight, target))
    return distances


def _edge_weight(source: str, target: str, node_points: dict[str, tuple[float, float]]) -> float:
    left = node_points.get(source)
    right = node_points.get(target)
    if left is None or right is None:
        return 1.0
    dx = left[0] - right[0]
    dy = left[1] - right[1]
    return float((dx * dx + dy * dy) ** 0.5)


def _add_weighted_arc(adjacency: dict[str, list[tuple[str, float]]], source: str, target: str, weight: float) -> None:
    adjacency.setdefault(source, []).append((target, weight))


def _add_arc(adjacency: dict[str, set[str]], source: str, target: str) -> None:
    adjacency.setdefault(source, set()).add(target)


def _finite_distance(value: float | None) -> float | None:
    return None if value is None else float(value)


def _average_route_length(routes: list[dict[str, Any]]) -> float | None:
    if not routes:
        return None
    return float(sum(float(route["route_length"]) for route in routes) / len(routes))


def _max_route_length(routes: list[dict[str, Any]]) -> float | None:
    if not routes:
        return None
    return float(max(float(route["route_length"]) for route in routes))


def _max_path_length(routes: list[dict[str, Any]], key: str) -> float | None:
    values = [
        float(route[key])
        for route in routes
        if isinstance(route.get(key), int | float)
    ]
    return max(values) if values else None


def _longest_route_stall_id(routes: list[dict[str, Any]]) -> str | None:
    if not routes:
        return None
    longest = max(routes, key=lambda item: float(item["route_length"]))
    stall_id = longest.get("stall_id")
    return str(stall_id) if stall_id is not None else None


def _max_report_value(reports: list[dict[str, Any]], key: str) -> float | None:
    values = [float(item[key]) for item in reports if isinstance(item.get(key), int | float)]
    return max(values) if values else None


def _longest_spacing_gap_type(reports: list[dict[str, Any]], longest_spacing: float | None) -> str | None:
    if longest_spacing is None:
        return None
    for item in reports:
        if not isinstance(item.get("longest_unserved_gap"), int | float):
            continue
        if abs(float(item["longest_unserved_gap"]) - longest_spacing) <= 1e-9:
            gap_type = item.get("longest_unserved_gap_type")
            return str(gap_type) if gap_type is not None else None
    return None


def _endpoint_meeting_risk_count(counts: dict[str, int]) -> int:
    return sum(
        counts.get(issue, 0)
        for issue in (
            "endpoint_to_refuge_gap_exceeds_limit",
            "entrance_to_refuge_gap_exceeds_limit",
            "terminal_to_refuge_gap_exceeds_limit",
            "entrance_to_terminal_without_meeting_refuge",
            "entrance_to_junction_gap_exceeds_limit",
            "junction_to_terminal_gap_exceeds_limit",
            "junction_to_refuge_gap_exceeds_limit",
            "junction_to_junction_gap_exceeds_limit",
        )
    )


def _entrance_meeting_risk_count(counts: dict[str, int]) -> int:
    return sum(
        counts.get(issue, 0)
        for issue in (
            "entrance_to_refuge_gap_exceeds_limit",
            "entrance_to_terminal_without_meeting_refuge",
        )
    )


def _junction_meeting_risk_count(counts: dict[str, int]) -> int:
    return sum(
        counts.get(issue, 0)
        for issue in (
            "entrance_to_junction_gap_exceeds_limit",
            "junction_to_terminal_gap_exceeds_limit",
            "junction_to_refuge_gap_exceeds_limit",
            "junction_to_junction_gap_exceeds_limit",
        )
    )
