"""Catalog conflict geometry with exact overlap and source-relationship rules."""
from __future__ import annotations

from dataclasses import replace

from shapely.geometry import Polygon as ShapelyPolygon
from shapely.strtree import STRtree

from openparkcad.candidate_catalog import STALL_MODULE_KIND
from openparkcad.models import CandidateObject


def _with_conflicts(objects: list[CandidateObject]) -> list[CandidateObject]:
    conflict_map: dict[str, set[str]] = {item.id: set() for item in objects}
    eligible = [item for item in objects if item.geometry is not None and item.kind != STALL_MODULE_KIND]
    polygons = [ShapelyPolygon(item.geometry) for item in eligible]
    tree = STRtree(polygons)
    for index, left in enumerate(eligible):
        # Bounding-box candidates only; retain exact intersection and semantic
        # exclusions as the authoritative conflict decision.
        for right_index in sorted(int(value) for value in tree.query(polygons[index])):
            if right_index <= index:
                continue
            right = eligible[right_index]
            conflict = _geometry_conflict(left, right, polygons=(polygons[index], polygons[right_index]))
            if conflict is None:
                continue
            conflict_map[left.id].add(right.id)
            conflict_map[right.id].add(left.id)
    return [
        replace(item, conflict_ids=tuple(sorted(conflict_map[item.id])))
        for item in objects
    ]


def _conflict_matrix(objects: list[CandidateObject]) -> list[dict[str, object]]:
    object_by_id = {item.id: item for item in objects}
    polygons = {item.id: ShapelyPolygon(item.geometry) for item in objects
                if item.geometry is not None and item.conflict_ids and item.kind != STALL_MODULE_KIND}
    seen: set[tuple[str, str]] = set()
    conflicts: list[dict[str, object]] = []
    for left in objects:
        for right_id in left.conflict_ids:
            first_id, second_id = sorted((left.id, right_id))
            pair = (first_id, second_id)
            if pair in seen:
                continue
            seen.add(pair)
            right = object_by_id.get(right_id)
            if right is None:
                continue
            pair_polygons = (polygons[left.id], polygons[right.id]) if left.id in polygons and right.id in polygons else None
            conflict = _geometry_conflict(left, right, polygons=pair_polygons)
            if conflict is None:
                continue
            conflicts.append(conflict)
    return sorted(conflicts, key=lambda item: (str(item["left_id"]), str(item["right_id"])))


def _geometry_conflict(
    left: CandidateObject, right: CandidateObject, *, polygons: tuple | None = None
) -> dict[str, object] | None:
    if left.geometry is None or right.geometry is None:
        return None
    # Stall modules are coarse side-strips; stall-level overlap is filtered in
    # the layout preview instead of excluding the whole strip.
    if left.kind == STALL_MODULE_KIND or right.kind == STALL_MODULE_KIND:
        return None
    if _allowed_overlap(left, right):
        return None
    left_geometry, right_geometry = polygons if polygons is not None else (
        ShapelyPolygon(left.geometry), ShapelyPolygon(right.geometry)
    )
    intersection = left_geometry.intersection(right_geometry)
    if intersection.area <= 1e-6:
        return None
    return {
        "left_id": left.id,
        "right_id": right.id,
        "type": "geometry_overlap",
        "overlap_area": float(intersection.area),
    }


def _allowed_overlap(left: CandidateObject, right: CandidateObject) -> bool:
    if _module_parent_overlap(left, right) or _module_parent_overlap(right, left):
        return True
    if not _is_aisle_like(left) or not _is_aisle_like(right):
        return False
    left_source = _source_id(left)
    right_source = _source_id(right)
    if left_source in right.parent_ids or right_source in left.parent_ids:
        return True
    if left_source in _connected_source_ids(right) or right_source in _connected_source_ids(left):
        return True
    return False


def _is_aisle_like(candidate: CandidateObject) -> bool:
    return candidate.kind in {"aisle", "aisle_skeleton"}


def _module_parent_overlap(module: CandidateObject, other: CandidateObject) -> bool:
    if module.kind != STALL_MODULE_KIND:
        return False
    if other.id in module.parent_ids:
        return True
    served = module.metadata.get("served_by_aisle_id")
    other_source = other.metadata.get("source_id")
    return bool(served and other_source and served == other_source)


def _source_id(candidate: CandidateObject) -> str:
    source_id = candidate.metadata.get("source_id")
    return str(source_id) if source_id is not None else candidate.id


def _connected_source_ids(candidate: CandidateObject) -> tuple[str, ...]:
    raw = candidate.metadata.get("connected_aisle_ids", [])
    if not isinstance(raw, list | tuple):
        return ()
    return tuple(str(item) for item in raw)
