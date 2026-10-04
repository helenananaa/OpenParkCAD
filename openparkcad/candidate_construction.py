"""Construct catalog candidate objects from stored layout geometry and evidence."""
from __future__ import annotations

from shapely.geometry import Polygon as ShapelyPolygon
from shapely.ops import unary_union

from openparkcad.candidate_catalog import STALL_MODULE_KIND, STALL_MODULE_ROLE, catalog_class, stall_module_segment_stalls
from openparkcad.candidate_conflicts import _source_id
from openparkcad.layout_geometry import normalized_local_box_to_world, polygon_points
from openparkcad.models import CandidateObject, LayoutResult, ParkingAisle, ParkingStall, Polygon
from openparkcad.phase1_candidates import ConnectorGeometry, _world_to_local


def _main_attempt_candidates(layout: LayoutResult) -> list[CandidateObject]:
    candidates: list[CandidateObject] = []
    selected_key = (
        layout.main_entrance_id,
        layout.selected_heading_degrees,
        layout.selected_entrance_offset,
    )
    for index, attempt in enumerate(layout.attempts, start=1):
        key = (
            attempt.entrance_id,
            attempt.angle_degrees,
            attempt.entrance_offset,
        )
        selected = _same_main_attempt(key, selected_key)
        status = "selected" if selected else ("rejected" if attempt.graph_valid else "invalid")
        candidates.append(
            CandidateObject(
                id=f"C-MAIN-{index:03d}",
                kind="aisle_skeleton",
                role="main",
                status=status,
                score_features={
                    "stall_count": float(attempt.stall_count),
                    "heading_delta_degrees": float(attempt.heading_delta_degrees),
                    "entrance_offset": float(attempt.entrance_offset),
                },
                metadata={
                    "entrance_id": attempt.entrance_id,
                    "heading_degrees": attempt.angle_degrees,
                    "heading_delta_degrees": attempt.heading_delta_degrees,
                    "entrance_offset": attempt.entrance_offset,
                    "branch_side": attempt.branch_side,
                    "branch_start_u": attempt.branch_start_u,
                    "branch_length": attempt.branch_length,
                    "graph_valid": attempt.graph_valid,
                    "graph_errors": attempt.graph_errors,
                    "selection_class": catalog_class(kind="aisle_skeleton", role="main"),
                },
            )
        )
    return candidates


def _branch_and_connector_attempt_candidates(layout: LayoutResult) -> list[CandidateObject]:
    candidates: list[CandidateObject] = []
    sequence = 1
    for attempt in layout.attempts:
        for diagnostic in _flatten_attempt_diagnostics(attempt.branch_candidates):
            source_id = str(diagnostic.get("branch_id") or diagnostic.get("connector_id") or "")
            if not source_id:
                continue
            is_connector = "connector_id" in diagnostic
            candidate_id = f"{source_id}-TRY-{sequence:03d}"
            selected = (
                _connector_attempt_selected(diagnostic, layout.selected_connectors)
                if is_connector
                else _branch_attempt_selected(diagnostic, layout.selected_branches)
            )
            candidates.append(_attempt_candidate(candidate_id, source_id, diagnostic, selected, is_connector))
            sequence += 1
    return candidates


def _flatten_attempt_diagnostics(diagnostics: list[dict[str, object]]) -> list[dict[str, object]]:
    """Dogleg/multi-jog nest branch trials under branch_diagnostics."""
    flat: list[dict[str, object]] = []
    for diagnostic in diagnostics:
        if not isinstance(diagnostic, dict):
            continue
        nested = diagnostic.get("branch_diagnostics")
        if isinstance(nested, list):
            flat.extend(item for item in nested if isinstance(item, dict))
        if diagnostic.get("branch_id") or diagnostic.get("connector_id"):
            flat.append(diagnostic)
    return flat


def _attempt_candidate(
    candidate_id: str,
    source_id: str,
    diagnostic: dict[str, object],
    selected: bool,
    is_connector: bool,
) -> CandidateObject:
    reason = str(diagnostic.get("reason", "candidate_evaluated"))
    graph_valid = bool(diagnostic.get("graph_valid", True))
    status = "selected" if selected else ("rejected" if graph_valid else "invalid")
    role = "connector" if is_connector else "branch"
    if is_connector:
        parent_ids = tuple(str(item) for item in diagnostic.get("connects", []))
    else:
        parent = diagnostic.get("parent_aisle_id") or diagnostic.get("spine_parent") or "A-MAIN"
        parent_ids = (str(parent),)
    score_features: dict[str, float] = {}
    for key in ("stall_count", "base_stall_count", "removed_stalls", "added_stalls", "length", "start_u", "connector_inset_depth"):
        value = diagnostic.get(key)
        if isinstance(value, int | float):
            score_features[key] = float(value)
    return CandidateObject(
        id=f"C-{candidate_id}",
        kind="aisle_skeleton",
        role=role,
        status=status,
        geometry=_diagnostic_geometry(diagnostic),
        parent_ids=parent_ids,
        score_features=score_features,
        metadata={
            **diagnostic,
            "source_id": source_id,
            "accepted_reason": reason if selected else None,
            "parent_aisle_id": parent_ids[0] if parent_ids and not is_connector else diagnostic.get("parent_aisle_id"),
            "selection_class": catalog_class(kind="aisle_skeleton", role=role),
        },
    )


def _best_shadow_branches_by_source(candidates: list[CandidateObject]) -> list[CandidateObject]:
    best: dict[str, CandidateObject] = {}
    for candidate in candidates:
        if candidate.role != "branch" or candidate.geometry is None or candidate.status == "invalid":
            continue
        if not _branch_metadata_complete(candidate):
            continue
        source = _source_id(candidate)
        if source not in best or _branch_candidate_score(candidate) > _branch_candidate_score(best[source]):
            best[source] = candidate
    return sorted(best.values(), key=lambda item: (_side(item), _start_u(item), _source_id(item)))


def _synthetic_connector_pairs(branches: list[CandidateObject]) -> list[tuple[CandidateObject, CandidateObject]]:
    pairs: list[tuple[CandidateObject, CandidateObject]] = []
    by_side: dict[str, list[CandidateObject]] = {}
    for branch in branches:
        by_side.setdefault(_side(branch), []).append(branch)
    for side_branches in by_side.values():
        ordered = sorted(side_branches, key=_start_u)
        pairs.extend(zip(ordered, ordered[1:]))
    return pairs


def _synthetic_connector_geometry(
    layout: LayoutResult,
    entrance,
    heading_degrees: float,
    left: CandidateObject,
    right: CandidateObject,
    inset_depth: float,
) -> tuple[Polygon, float] | None:
    u1 = _start_u(left)
    u2 = _start_u(right)
    if abs(u2 - u1) <= layout.site.aisle_width:
        return None
    if _side(left) != _side(right):
        return None
    direction = 1 if _side(left) == "left" else -1
    length = min(_branch_length(left), _branch_length(right))
    if length <= layout.site.aisle_width:
        return None
    actual_inset_depth = min(max(float(inset_depth), 0.0), _max_connector_inset_depth(layout.site, length))
    center_v = direction * (length - layout.site.aisle_width / 2 - actual_inset_depth)
    u_min = min(u1, u2) - layout.site.aisle_width / 2
    u_max = max(u1, u2) + layout.site.aisle_width / 2
    local = (
        u_min,
        center_v - layout.site.aisle_width / 2,
        u_max,
        center_v + layout.site.aisle_width / 2,
    )
    return polygon_points(normalized_local_box_to_world(local, entrance, heading_degrees)), actual_inset_depth


def _connector_inset_depths(site, left: CandidateObject, right: CandidateObject) -> tuple[float, ...]:
    branch_length = min(_branch_length(left), _branch_length(right))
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
    stall = site.branch_stall or site.main_stall or site.stall
    if stall.family != "perpendicular" or not _angle_allowed(90.0, stall.allowed_angles):
        return (0.0,)
    return _normalized_inset_depths(
        [0.0, stall.length / 2, stall.length, stall.length * 1.5],
        max_depth,
    )


def _normalized_inset_depths(depths: list[float], max_depth: float) -> tuple[float, ...]:
    values = {round(min(max(depth, 0.0), max_depth), 6) for depth in depths}
    values.add(0.0)
    return tuple(sorted(values))


def _max_connector_inset_depth(site, branch_length: float) -> float:
    return max(branch_length - site.aisle_width * 2, 0.0)


def _angle_allowed(angle: float, allowed_angles) -> bool:
    return any(abs(float(item) - angle) <= 1e-6 for item in allowed_angles)


def _connector_outer_stall_depth(site, branch_length: float) -> float:
    if not site.optimization.get("connector_allow_outer_stall_row", True):
        return 0.0
    stall = site.branch_stall or site.main_stall or site.stall
    if stall.family != "perpendicular" or not _angle_allowed(90.0, stall.allowed_angles):
        return 0.0
    return min(stall.length, _max_connector_inset_depth(site, branch_length))


def _branch_metadata_complete(candidate: CandidateObject) -> bool:
    return (
        isinstance(candidate.metadata.get("source_id"), str)
        and isinstance(candidate.metadata.get("side"), str)
        and isinstance(candidate.metadata.get("start_u"), int | float)
        and isinstance(candidate.metadata.get("length"), int | float)
    )


def _branch_candidate_score(candidate: CandidateObject) -> float:
    stall_count = candidate.score_features.get("stall_count")
    base_stall_count = candidate.score_features.get("base_stall_count")
    if isinstance(stall_count, int | float) and isinstance(base_stall_count, int | float):
        return float(stall_count) - float(base_stall_count)
    return float(candidate.score_features.get("length", 0.0))


def _existing_connector_keys(candidates: list[CandidateObject]) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    for candidate in candidates:
        if candidate.role != "connector":
            continue
        connects = candidate.metadata.get("connects", [])
        if not isinstance(connects, list | tuple) or len(connects) != 2:
            continue
        keys.add(tuple(sorted(str(item) for item in connects)))
    return keys


def _selected_aisle_candidates(layout: LayoutResult) -> list[CandidateObject]:
    return [_aisle_candidate(aisle) for aisle in layout.aisles]


def _stall_module(
    *,
    module_id: str,
    stalls_geometry: list,
    stall_source_ids: list[str],
    generated_stalls: list[dict[str, object]],
    served_by_aisle_id: str,
    aisle_side: str,
    parent_ids: tuple[str, ...],
    parent_is_base: bool,
    parent_candidate_id: str,
    stall_type_id: str = "",
    stall_family: str = "",
    shadow_family: bool = False,
    segment_index: int | None = None,
) -> CandidateObject | None:
    geometry = _union_polygons(stalls_geometry)
    if geometry is None or not stall_source_ids:
        return None
    slot = f"{parent_candidate_id}|{aisle_side}"
    source = f"{served_by_aisle_id}-{aisle_side}-{stall_type_id}" if stall_type_id else f"{served_by_aisle_id}-{aisle_side}"
    if segment_index is not None:
        slot = f"{slot}|seg{segment_index}"
        source = f"{source}-seg{segment_index}"
    return CandidateObject(
        id=module_id,
        kind=STALL_MODULE_KIND,
        role=STALL_MODULE_ROLE,
        status="rejected",
        geometry=geometry,
        parent_ids=parent_ids,
        score_features={"stall_count": float(len(stall_source_ids)), "area": _area(geometry)},
        metadata={
            "source_id": source,
            "served_by_aisle_id": served_by_aisle_id,
            "aisle_side": aisle_side,
            "parent_is_base": parent_is_base,
            "parent_candidate_id": parent_candidate_id,
            "family_slot": slot,
            "segment_index": segment_index,
            "stall_type_id": stall_type_id,
            "stall_family": stall_family,
            "shadow_family": shadow_family,
            "stall_source_ids": stall_source_ids,
            "generated_stalls": generated_stalls,
            "selection_class": catalog_class(kind=STALL_MODULE_KIND, role=STALL_MODULE_ROLE),
        },
    )


def _generated_stall_sort_key(item: dict[str, object]) -> tuple[float, float]:
    geom = item.get("geometry")
    if not isinstance(geom, list) or not geom:
        return (0.0, 0.0)
    xs = [float(point[0]) for point in geom if isinstance(point, list | tuple) and len(point) == 2]
    ys = [float(point[1]) for point in geom if isinstance(point, list | tuple) and len(point) == 2]
    if not xs or not ys:
        return (0.0, 0.0)
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def _iter_stall_segments(site, items: list[dict[str, object]]) -> list[tuple[int | None, list[dict[str, object]]]]:
    ordered = sorted(items, key=_generated_stall_sort_key)
    size = stall_module_segment_stalls(site.optimization)
    if not ordered:
        return []
    if size <= 0 or len(ordered) <= size:
        return [(None, ordered)]
    return [(index, ordered[index : index + size]) for index in range(0, len(ordered), size)]


def _official_stall_dict(stall: ParkingStall) -> dict[str, object]:
    return {
        "source_id": stall.id,
        "geometry": stall.polygon,
        "angle_degrees": stall.angle_degrees,
        "served_by_aisle_id": stall.served_by_aisle_id,
        "aisle_side": stall.aisle_side,
        "stall_type_id": stall.stall_type_id,
    }


def _append_stall_modules(
    modules: list[CandidateObject],
    site,
    generated: list[dict[str, object]],
    *,
    module_id_prefix: str,
    served_by_aisle_id: str,
    aisle_side: str,
    parent_ids: tuple[str, ...],
    parent_is_base: bool,
    parent_candidate_id: str,
    stall_type_id: str,
    stall_family: str,
    shadow_family: bool,
) -> None:
    for segment_index, chunk in _iter_stall_segments(site, generated):
        suffix = "" if segment_index is None else f"-seg{segment_index}"
        module = _stall_module(
            module_id=f"{module_id_prefix}{suffix}",
            stalls_geometry=[item["geometry"] for item in chunk if "geometry" in item],
            stall_source_ids=[str(item.get("source_id") or "") for item in chunk if item.get("source_id")],
            generated_stalls=chunk,
            served_by_aisle_id=served_by_aisle_id,
            aisle_side=aisle_side,
            parent_ids=parent_ids,
            parent_is_base=parent_is_base,
            parent_candidate_id=parent_candidate_id,
            stall_type_id=stall_type_id,
            stall_family=stall_family,
            shadow_family=shadow_family,
            segment_index=segment_index,
        )
        if module is not None:
            modules.append(module)


def _stall_family_for_type(site, stall_type_id: str) -> str:
    for spec in (site.stall_candidates or (site.stall,)):
        if spec.id == stall_type_id:
            return spec.family
    return site.stall.family


def _connector_geometry_from_metadata(metadata: dict[str, object]) -> ConnectorGeometry | None:
    try:
        u_min = float(metadata["u_min"])
        u_max = float(metadata["u_max"])
        center_v = float(metadata["center_v"])
        inset_depth = float(metadata.get("connector_inset_depth") or metadata.get("inset_depth") or 0.0)
    except (KeyError, TypeError, ValueError):
        return None
    side = metadata.get("side")
    if not isinstance(side, str):
        return None
    pattern = str(metadata.get("connector_pattern") or metadata.get("pattern") or "same_side_u")
    v_min = float(metadata.get("v_min") or 0.0)
    v_max = float(metadata.get("v_max") or 0.0)
    polygon = metadata.get("geometry")
    return ConnectorGeometry(
        polygon=polygon,
        u_min=u_min,
        u_max=u_max,
        center_v=center_v,
        side=side,
        inset_depth=inset_depth,
        pattern=pattern,
        v_min=v_min,
        v_max=v_max,
    )


def _aisle_local_span(polygon: Polygon, entrance, heading_degrees: float) -> tuple[float, float, float] | None:
    us: list[float] = []
    vs: list[float] = []
    for point in polygon:
        u, v = _world_to_local((float(point[0]), float(point[1])), entrance, heading_degrees)
        us.append(u)
        vs.append(v)
    if not us:
        return None
    return min(us), max(us), (min(vs) + max(vs)) / 2


def _union_polygons(polygons: list) -> Polygon | None:
    parts = []
    for item in polygons:
        if not isinstance(item, list) or len(item) < 3:
            continue
        try:
            poly = ShapelyPolygon(item)
        except Exception:
            continue
        if not poly.is_empty:
            parts.append(poly)
    if not parts:
        return None
    merged = unary_union(parts)
    if merged.is_empty:
        return None
    if merged.geom_type == "Polygon":
        return polygon_points(merged)
    geoms = [item for item in getattr(merged, "geoms", []) if getattr(item, "area", 0.0) > 1e-6]
    if not geoms:
        return None
    return polygon_points(max(geoms, key=lambda item: item.area))


def _selected_stall_candidates(layout: LayoutResult) -> list[CandidateObject]:
    return [_stall_candidate(stall) for stall in layout.stalls]


def _aisle_candidate(aisle: ParkingAisle) -> CandidateObject:
    parent_ids = tuple(item for item in (aisle.parent_aisle_id, aisle.connected_to_entrance_id) if item)
    return CandidateObject(
        id=f"C-SELECTED-{aisle.id}",
        kind="aisle",
        role=aisle.role,
        status="selected",
        geometry=aisle.polygon,
        parent_ids=parent_ids,
        score_features={"area": _area(aisle.polygon)},
        metadata={
            "source_id": aisle.id,
            "angle_degrees": aisle.angle_degrees,
            "connected_to_entrance_id": aisle.connected_to_entrance_id,
            "parent_aisle_id": aisle.parent_aisle_id,
            "connected_aisle_ids": list(aisle.connected_aisle_ids),
            "directionality": aisle.directionality,
            "selection_class": catalog_class(kind="aisle", role=aisle.role),
        },
    )


def _stall_candidate(stall: ParkingStall) -> CandidateObject:
    return CandidateObject(
        id=f"C-SELECTED-{stall.id}",
        kind="stall",
        role="stall",
        status="selected",
        geometry=stall.polygon,
        parent_ids=(stall.served_by_aisle_id,) if stall.served_by_aisle_id else (),
        score_features={"area": _area(stall.polygon)},
        metadata={
            "source_id": stall.id,
            "angle_degrees": stall.angle_degrees,
            "aisle_side": stall.aisle_side,
            "stall_type_id": stall.stall_type_id,
            "selection_class": catalog_class(kind="stall", role="stall"),
        },
    )


def _same_main_attempt(
    left: tuple[str | None, float, float],
    right: tuple[str | None, float | None, float],
) -> bool:
    return (
        left[0] == right[0]
        and right[1] is not None
        and abs(left[1] - right[1]) <= 1e-6
        and abs(left[2] - right[2]) <= 1e-6
    )


def _branch_attempt_selected(diagnostic: dict[str, object], selected_branches: list[dict[str, object]]) -> bool:
    for branch in selected_branches:
        if str(diagnostic.get("branch_id")) != str(branch.get("id")):
            continue
        if str(diagnostic.get("side")) != str(branch.get("side")):
            continue
        if not _close(diagnostic.get("start_u"), branch.get("start_u")):
            continue
        if not _close(diagnostic.get("length"), branch.get("length")):
            continue
        return True
    return False


def _connector_attempt_selected(diagnostic: dict[str, object], selected_connectors: list[dict[str, object]]) -> bool:
    diagnostic_connects = [str(item) for item in diagnostic.get("connects", [])]
    for connector in selected_connectors:
        if str(diagnostic.get("connector_id")) != str(connector.get("id")):
            continue
        if diagnostic_connects == [str(item) for item in connector.get("connects", [])]:
            diagnostic_inset = diagnostic.get("connector_inset_depth")
            selected_inset = connector.get("connector_inset_depth")
            if diagnostic_inset is None and selected_inset is None:
                return True
            if _close(diagnostic_inset, selected_inset):
                return True
    return False


def _close(left: object, right: object) -> bool:
    if not isinstance(left, int | float) or not isinstance(right, int | float):
        return False
    return abs(float(left) - float(right)) <= 1e-6


def _diagnostic_geometry(diagnostic: dict[str, object]) -> Polygon | None:
    raw = diagnostic.get("geometry")
    if not isinstance(raw, list):
        return None
    points: Polygon = []
    for item in raw:
        if not isinstance(item, list | tuple) or len(item) != 2:
            return None
        points.append((float(item[0]), float(item[1])))
    return points if len(points) >= 3 else None


def _side(candidate: CandidateObject) -> str:
    return str(candidate.metadata.get("side", ""))


def _start_u(candidate: CandidateObject) -> float:
    value = candidate.metadata.get("start_u")
    return float(value) if isinstance(value, int | float) else 0.0


def _branch_length(candidate: CandidateObject) -> float:
    value = candidate.metadata.get("length")
    return float(value) if isinstance(value, int | float) else 0.0


def _area(polygon: Polygon) -> float:
    return float(ShapelyPolygon(polygon).area)


def _deduplicate(objects: list[CandidateObject]) -> list[CandidateObject]:
    unique: list[CandidateObject] = []
    seen: set[str] = set()
    for item in objects:
        if item.id in seen:
            continue
        unique.append(item)
        seen.add(item.id)
    return unique
