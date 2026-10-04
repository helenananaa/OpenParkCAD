"""Phase-1 connector pairing, pavement geometry, and endpoint trimming.

Pure geometry helpers depend on stall specifications, never on the candidate
coordinator's ranking or validation callbacks.
"""

from __future__ import annotations

import math

from shapely.geometry import Polygon as ShapelyPolygon
from shapely.ops import unary_union

from openparkcad.layout_geometry import area_overlaps, normalized_local_box_to_world, polygon_points
from openparkcad.models import EntranceSpec, LayoutResult, ParkingAisle, SiteSpec
from openparkcad.phase1_stall_placement import ConnectorGeometry, _connector_stall
from openparkcad.phase1_support import boolean_opt as _boolean_opt, module_angle_allowed


def _branches_for_connector_parent(
    layout: LayoutResult,
    parent_aisle_id: str | None,
) -> list[dict[str, object]]:
    if parent_aisle_id is None:
        return list(layout.selected_branches)
    return [
        branch
        for branch in layout.selected_branches
        if str(branch.get("parent_aisle_id", "A-MAIN")) == parent_aisle_id
    ]


def _connector_pairs(
    layout: LayoutResult,
    *,
    parent_aisle_id: str | None = None,
) -> list[tuple[dict[str, object], dict[str, object]]]:
    pairs: list[tuple[dict[str, object], dict[str, object]]] = []
    scoped = _branches_for_connector_parent(layout, parent_aisle_id)
    for side in ("left", "right"):
        branches = sorted(
            [branch for branch in scoped if branch.get("side") == side],
            key=lambda item: float(item["start_u"]),
        )
        for first, second in zip(branches, branches[1:]):
            pairs.append((first, second))
    pairs.extend(_opposite_connector_pairs(layout, parent_aisle_id=parent_aisle_id))
    return pairs


def _opposite_connector_pairs(
    layout: LayoutResult,
    *,
    parent_aisle_id: str | None = None,
) -> list[tuple[dict[str, object], dict[str, object]]]:
    """Pair left/right branches for opposite-side connectors.

    Includes:
    - nearly aligned stations (short cross or end-loop)
    - high-value end-loop pairs by min branch length even when not aligned
    """
    scoped = _branches_for_connector_parent(layout, parent_aisle_id)
    left = sorted(
        [branch for branch in scoped if branch.get("side") == "left"],
        key=lambda item: float(item["start_u"]),
    )
    right = sorted(
        [branch for branch in scoped if branch.get("side") == "right"],
        key=lambda item: float(item["start_u"]),
    )
    if not left or not right:
        return []

    used_right: set[str] = set()
    pairs: list[tuple[dict[str, object], dict[str, object]]] = []
    max_align = _opposite_connector_align_tolerance(layout.site)
    for left_branch in left:
        best: dict[str, object] | None = None
        best_delta = None
        for right_branch in right:
            right_id = str(right_branch["id"])
            if right_id in used_right:
                continue
            delta = abs(float(left_branch["start_u"]) - float(right_branch["start_u"]))
            if delta > max_align + 1e-9:
                continue
            if best is None or delta < best_delta:  # type: ignore[operator]
                best = right_branch
                best_delta = delta
        if best is not None:
            used_right.add(str(best["id"]))
            pairs.append((left_branch, best))

    # Also offer the single best end-loop pair by usable outer length if not already paired.
    if _boolean_opt(layout.site.optimization.get("enable_opposite_end_loops", True)):
        best_pair: tuple[dict[str, object], dict[str, object]] | None = None
        best_score = -1.0
        for left_branch in left:
            for right_branch in right:
                score = min(float(left_branch["length"]), float(right_branch["length"]))
                span = abs(float(left_branch["start_u"]) - float(right_branch["start_u"]))
                score = score + min(span, layout.site.aisle_width * 2) * 0.1
                if score > best_score:
                    best_score = score
                    best_pair = (left_branch, right_branch)
        if best_pair is not None and best_pair not in pairs:
            pairs.append(best_pair)
    return pairs


def _opposite_connector_align_tolerance(site: SiteSpec) -> float:
    raw = site.optimization.get("opposite_connector_align_tolerance", site.aisle_width)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = site.aisle_width
    return max(value, 0.0)


def _connector_geometry(
    site: SiteSpec,
    entrance: EntranceSpec,
    heading_degrees: float,
    branch_a: dict[str, object],
    branch_b: dict[str, object],
    inset_depth: float,
    main_aisle_length: float | None = None,
) -> ConnectorGeometry | None:
    side_a = str(branch_a["side"])
    side_b = str(branch_b["side"])
    if side_a == side_b:
        return _same_side_connector_geometry(site, entrance, heading_degrees, branch_a, branch_b, inset_depth)
    if {side_a, side_b} == {"left", "right"}:
        opposite_enabled = _boolean_opt(site.optimization.get("enable_opposite_connectors", True))
        end_loop_enabled = _boolean_opt(
            site.optimization.get("enable_opposite_end_loops", opposite_enabled)
        )
        if end_loop_enabled:
            end_loop = _opposite_end_loop_geometry(
                site,
                entrance,
                heading_degrees,
                branch_a,
                branch_b,
                inset_depth,
                main_aisle_length=main_aisle_length,
            )
            if end_loop is not None:
                return end_loop
        if opposite_enabled:
            return _opposite_connector_geometry(site, entrance, heading_degrees, branch_a, branch_b, inset_depth)
        return None
    return None


def _same_side_connector_geometry(
    site: SiteSpec,
    entrance: EntranceSpec,
    heading_degrees: float,
    branch_a: dict[str, object],
    branch_b: dict[str, object],
    inset_depth: float,
) -> ConnectorGeometry | None:
    u1 = float(branch_a["start_u"])
    u2 = float(branch_b["start_u"])
    if abs(u2 - u1) <= site.aisle_width:
        return None
    side = str(branch_a["side"])
    direction = 1 if side == "left" else -1
    length = min(float(branch_a["length"]), float(branch_b["length"]))
    capped_inset = min(max(float(inset_depth), 0.0), _max_connector_inset_depth(site, length))
    center_v = direction * (length - site.aisle_width / 2 - capped_inset)
    u_min = min(u1, u2) - site.aisle_width / 2
    u_max = max(u1, u2) + site.aisle_width / 2
    local = (
        u_min,
        center_v - site.aisle_width / 2,
        u_max,
        center_v + site.aisle_width / 2,
    )
    return ConnectorGeometry(
        polygon=normalized_local_box_to_world(local, entrance, heading_degrees),
        u_min=u_min,
        u_max=u_max,
        center_v=center_v,
        side=side,
        inset_depth=capped_inset,
        pattern="same_side_u",
        v_min=center_v - site.aisle_width / 2,
        v_max=center_v + site.aisle_width / 2,
    )


def _opposite_connector_geometry(
    site: SiteSpec,
    entrance: EntranceSpec,
    heading_degrees: float,
    branch_a: dict[str, object],
    branch_b: dict[str, object],
    inset_depth: float,
) -> ConnectorGeometry | None:
    """Short cross-link joining nearly aligned left/right branches through the main aisle.

    This is intentionally not a full-length through aisle: a long cross destroys too
    many branch stalls. The short stub creates a limited loop junction while leaving
    end turnarounds in place.
    """
    left = branch_a if str(branch_a["side"]) == "left" else branch_b
    right = branch_b if str(branch_a["side"]) == "left" else branch_a
    u_left = float(left["start_u"])
    u_right = float(right["start_u"])
    if abs(u_left - u_right) > _opposite_connector_align_tolerance(site) + 1e-9:
        return None
    length_left = float(left["length"])
    length_right = float(right["length"])
    if min(length_left, length_right) <= site.aisle_width * 2:
        return None
    # inset_depth is ignored for the short junction form; kept for API symmetry.
    _ = inset_depth
    # Span both branch stations so the cross touches both branch polygons.
    u_min = min(u_left, u_right) - site.aisle_width / 2
    u_max = max(u_left, u_right) + site.aisle_width / 2
    stub = site.aisle_width
    v_max = min(length_left, site.aisle_width / 2 + stub)
    v_min = -min(length_right, site.aisle_width / 2 + stub)
    if v_max - v_min <= site.aisle_width:
        return None
    local = (u_min, v_min, u_max, v_max)
    return ConnectorGeometry(
        polygon=normalized_local_box_to_world(local, entrance, heading_degrees),
        u_min=u_min,
        u_max=u_max,
        center_v=0.0,
        side="opposite",
        inset_depth=0.0,
        pattern="opposite_cross",
        v_min=v_min,
        v_max=v_max,
    )


def _opposite_end_loop_geometry(
    site: SiteSpec,
    entrance: EntranceSpec,
    heading_degrees: float,
    branch_a: dict[str, object],
    branch_b: dict[str, object],
    inset_depth: float,
    main_aisle_length: float | None = None,
) -> ConnectorGeometry | None:
    """C-shaped outer ring joining left/right branch ends beyond the main-aisle end.

    Geometry is the union of:
    - left outer rail along +v tip out to the far end
    - right outer rail along -v tip out to the far end
    - end cross past the main turnaround, so the ring does not cut the main aisle
    """
    left = branch_a if str(branch_a["side"]) == "left" else branch_b
    right = branch_b if str(branch_a["side"]) == "left" else branch_a
    u_left = float(left["start_u"])
    u_right = float(right["start_u"])
    length_left = float(left["length"])
    length_right = float(right["length"])
    width = site.aisle_width
    if min(length_left, length_right) <= width * 2:
        return None

    max_depth = _max_connector_inset_depth(site, min(length_left, length_right))
    capped_inset = min(max(float(inset_depth), 0.0), max_depth)
    v_left = length_left - width / 2 - capped_inset
    v_right = -(length_right - width / 2 - capped_inset)
    if v_left <= width / 2 + 1e-9 or v_right >= -width / 2 - 1e-9:
        return None

    # Prefer routing past the main end when the parcel still has depth; otherwise
    # form the end cross just beyond the farther branch station (may meet main).
    main_end = float(main_aisle_length) if main_aisle_length is not None else max(u_left, u_right) + width * 3
    branch_far = max(u_left, u_right) + width
    if main_end > branch_far + width:
        # Keep the cross inside the parcel, just before the main terminus.
        u_far = min(main_end - width * 0.5, branch_far + width * 2)
    else:
        u_far = branch_far
    left_rail = (
        min(u_left, u_far) - width / 2,
        v_left - width / 2,
        max(u_left, u_far) + width / 2,
        v_left + width / 2,
    )
    right_rail = (
        min(u_right, u_far) - width / 2,
        v_right - width / 2,
        max(u_right, u_far) + width / 2,
        v_right + width / 2,
    )
    end_cross = (
        u_far - width / 2,
        v_right - width / 2,
        u_far + width / 2,
        v_left + width / 2,
    )
    polygon = unary_union(
        [
            normalized_local_box_to_world(left_rail, entrance, heading_degrees),
            normalized_local_box_to_world(right_rail, entrance, heading_degrees),
            normalized_local_box_to_world(end_cross, entrance, heading_degrees),
        ]
    )
    if polygon.is_empty or not getattr(polygon, "is_valid", True):
        return None
    return ConnectorGeometry(
        polygon=polygon,
        u_min=min(left_rail[0], right_rail[0], end_cross[0]),
        u_max=max(left_rail[2], right_rail[2], end_cross[2]),
        center_v=0.0,
        side="opposite",
        inset_depth=capped_inset,
        pattern="opposite_end_loop",
        v_min=v_right - width / 2,
        v_max=v_left + width / 2,
    )


def _estimate_main_aisle_length(layout: LayoutResult, entrance: EntranceSpec, heading_degrees: float) -> float:
    main = next((aisle for aisle in layout.aisles if aisle.id == "A-MAIN" or aisle.role == "main"), None)
    if main is None or not main.polygon:
        starts = [float(branch["start_u"]) for branch in layout.selected_branches]
        return (max(starts) if starts else layout.site.aisle_width * 4) + layout.site.aisle_width * 2
    heading = math.radians(heading_degrees)
    us = []
    for x, y in main.polygon:
        dx = x - entrance.center[0]
        dy = y - entrance.center[1]
        us.append(dx * math.cos(heading) + dy * math.sin(heading))
    return max(us) if us else layout.site.aisle_width * 4


def _connector_inset_depths(site: SiteSpec, branch_a: dict[str, object], branch_b: dict[str, object]) -> tuple[float, ...]:
    branch_length = min(float(branch_a["length"]), float(branch_b["length"]))
    max_depth = _max_connector_inset_depth(site, branch_length)
    raw = site.optimization.get("connector_inset_depths")
    if isinstance(raw, list):
        depths = []
        for item in raw:
            try:
                depths.append(float(item))
            except (TypeError, ValueError):
                continue
        return _normalized_inset_depths(depths, max_depth)
    if not site.optimization.get("connector_allow_outer_stall_row", True):
        return (0.0,)
    stall_spec = _connector_stall(site)
    if stall_spec.family != "perpendicular" or not module_angle_allowed(90.0, stall_spec.allowed_angles):
        return (0.0,)
    return _normalized_inset_depths(
        [0.0, stall_spec.length / 2, stall_spec.length, stall_spec.length * 1.5],
        max_depth,
    )


def _normalized_inset_depths(depths: list[float], max_depth: float) -> tuple[float, ...]:
    values = {round(min(max(depth, 0.0), max_depth), 6) for depth in depths}
    values.add(0.0)
    return tuple(sorted(values))


def _max_connector_inset_depth(site: SiteSpec, branch_length: float) -> float:
    return max(branch_length - site.aisle_width * 2, 0.0)


def _connector_outer_stall_depth(site: SiteSpec, branch_length: float) -> float:
    if not site.optimization.get("connector_allow_outer_stall_row", True):
        return 0.0
    stall_spec = _connector_stall(site)
    if stall_spec.family != "perpendicular" or not module_angle_allowed(90.0, stall_spec.allowed_angles):
        return 0.0
    return min(stall_spec.length, _max_connector_inset_depth(site, branch_length))


def _connector_conflict(layout: LayoutResult, connector, endpoint_branch_ids: set[str]) -> str | None:
    allowed = set(endpoint_branch_ids)
    allowed.update(f"{branch_id}-TURNAROUND" for branch_id in endpoint_branch_ids)
    for aisle in layout.aisles:
        if aisle.id in allowed:
            continue
        if area_overlaps(ShapelyPolygon(aisle.polygon), connector):
            return aisle.id
    return None


def _trim_endpoint_branch_aisles(
    aisles: list[ParkingAisle],
    connector,
    endpoint_branch_ids: set[str],
) -> list[ParkingAisle]:
    main = next((ShapelyPolygon(aisle.polygon) for aisle in aisles if aisle.role == "main"), None)
    if main is None:
        return aisles
    trimmed: list[ParkingAisle] = []
    for aisle in aisles:
        if aisle.id not in endpoint_branch_ids:
            trimmed.append(aisle)
            continue
        geometry = _trim_branch_aisle_to_connector(ShapelyPolygon(aisle.polygon), main, connector)
        if geometry is None:
            trimmed.append(aisle)
            continue
        trimmed.append(
            ParkingAisle(
                id=aisle.id,
                polygon=polygon_points(geometry),
                angle_degrees=aisle.angle_degrees,
                role=aisle.role,
                connected_to_entrance_id=aisle.connected_to_entrance_id,
                parent_aisle_id=aisle.parent_aisle_id,
                connected_aisle_ids=aisle.connected_aisle_ids,
                directionality=aisle.directionality,
            )
        )
    return trimmed


def _trim_branch_aisle_to_connector(branch, main, connector):
    axis = _branch_axis(branch, main)
    if axis is None:
        return None
    cut = _branch_connector_half_plane(branch, main, connector, axis)
    if cut is None:
        return None
    kept = branch.intersection(cut)
    components = [item for item in getattr(kept, "geoms", [kept]) if getattr(item, "area", 0.0) > 1e-6]
    if not components:
        return None
    return max(components, key=lambda item: item.area)


def _branch_connector_half_plane(branch, main, connector, axis: tuple[float, float]):
    connector_projections = [_project(point, axis) for point in connector.exterior.coords]
    if not connector_projections:
        return None
    main_projection = _project((main.centroid.x, main.centroid.y), axis)
    connector_projection = _project((connector.centroid.x, connector.centroid.y), axis)
    keep_greater = main_projection >= connector_projection
    threshold = max(connector_projections) if keep_greater else min(connector_projections)
    min_x, min_y, max_x, max_y = unary_union([branch, main, connector]).bounds
    span = max(max_x - min_x, max_y - min_y, 1.0) * 4
    return _half_plane(axis, threshold, keep_greater, span)


def _half_plane(axis: tuple[float, float], threshold: float, keep_greater: bool, span: float) -> ShapelyPolygon:
    ax, ay = axis
    px, py = -ay, ax
    origin = (ax * threshold, ay * threshold)
    direction = 1 if keep_greater else -1
    return ShapelyPolygon(
        [
            (origin[0] + px * span, origin[1] + py * span),
            (origin[0] + ax * span * direction + px * span, origin[1] + ay * span * direction + py * span),
            (origin[0] + ax * span * direction - px * span, origin[1] + ay * span * direction - py * span),
            (origin[0] - px * span, origin[1] - py * span),
        ]
    )


def _branch_axis(branch, main) -> tuple[float, float] | None:
    rectangle = branch.minimum_rotated_rectangle
    coords = list(rectangle.exterior.coords)
    edges: list[tuple[float, float, float]] = []
    for start, end in zip(coords, coords[1:]):
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        edges.append((dx * dx + dy * dy, dx, dy))
    if not edges:
        return None
    _, dx, dy = max(edges, key=lambda item: item[0])
    axis = _unit_vector(dx, dy)
    if axis is None:
        return None
    to_main = (main.centroid.x - branch.centroid.x, main.centroid.y - branch.centroid.y)
    if axis[0] * to_main[0] + axis[1] * to_main[1] < 0:
        return (-axis[0], -axis[1])
    return axis


def _unit_vector(dx: float, dy: float) -> tuple[float, float] | None:
    length = (dx * dx + dy * dy) ** 0.5
    if length <= 1e-9:
        return None
    return (dx / length, dy / length)


def _project(point, axis: tuple[float, float]) -> float:
    return float(point[0]) * axis[0] + float(point[1]) * axis[1]


def _connected_turnaround_ids(branch_ids: set[str]) -> set[str]:
    return {f"{branch_id}-TURNAROUND" for branch_id in branch_ids}
