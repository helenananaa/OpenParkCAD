"""Hard generation/selection locks for project objects."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from itertools import chain
from typing import Any, Callable

from shapely.geometry import Polygon as ShapelyPolygon

from openparkcad.models import EntranceSpec, LayoutResult, ParkingAisle, ParkingStall, SiteSpec

SUPPORTED_LOCK_KINDS = ("entrance", "main_aisle", "road", "stall_group")
_GEOM_TOLERANCE = 1e-6


@dataclass(frozen=True)
class StallGroupMember:
    object_id: str
    geometry: list[tuple[float, float]]
    stall_type_id: str | None
    angle_degrees: float = 0.0
    served_by_aisle_id: str | None = None
    aisle_side: str | None = None

    def to_record(self) -> dict[str, Any]:
        return {
            "object_id": self.object_id,
            "geometry": [list(point) for point in self.geometry],
            "stall_type_id": self.stall_type_id,
            "angle_degrees": self.angle_degrees,
            "served_by_aisle_id": self.served_by_aisle_id,
            "aisle_side": self.aisle_side,
        }


@dataclass(frozen=True)
class LayoutLock:
    lock_id: str
    kind: str
    object_id: str
    geometry: list[tuple[float, float]] | None
    heading_degrees: float | None = None
    width: float | None = None
    directionality: str | None = None
    stall_type_id: str | None = None
    project_object_id: str | None = None
    members: tuple[StallGroupMember, ...] = ()

    def to_record(self) -> dict[str, Any]:
        record = {
            "lock_id": self.lock_id,
            "kind": self.kind,
            "object_id": self.object_id,
            "project_object_id": self.project_object_id or self.object_id,
            "geometry": [list(point) for point in self.geometry] if self.geometry else None,
            "heading_degrees": self.heading_degrees,
            "width": self.width,
            "directionality": self.directionality,
            "stall_type_id": self.stall_type_id,
        }
        if self.members:
            record["members"] = [member.to_record() for member in self.members]
        return record


def parse_lock(raw: dict[str, Any]) -> LayoutLock:
    kind = str(raw.get("kind") or "")
    if kind not in SUPPORTED_LOCK_KINDS:
        raise ValueError(f"unsupported lock kind {kind!r}")
    geometry = raw.get("geometry")
    points = None
    if geometry is not None:
        points = [(float(x), float(y)) for x, y in geometry]
    members: tuple[StallGroupMember, ...] = ()
    if "members" in raw:
        raw_members = raw["members"]
        if kind != "stall_group" or not isinstance(raw_members, list) or not raw_members:
            raise ValueError("stall_group members must be a nonempty list")
        members = tuple(_parse_stall_group_member(member) for member in raw_members)
        if len({member.object_id for member in members}) != len(members):
            raise ValueError("stall_group member object ids must be distinct")
    return LayoutLock(
        lock_id=str(raw.get("lock_id") or raw.get("id") or raw.get("object_id")),
        kind=kind,
        object_id=str(raw.get("object_id")),
        geometry=points,
        heading_degrees=float(raw["heading_degrees"]) if raw.get("heading_degrees") is not None else None,
        width=float(raw["width"]) if raw.get("width") is not None else None,
        directionality=str(raw["directionality"]) if raw.get("directionality") is not None else None,
        stall_type_id=str(raw["stall_type_id"]) if raw.get("stall_type_id") is not None else None,
        project_object_id=str(raw.get("project_object_id") or raw.get("object_id")),
        members=members,
    )


def _parse_stall_group_member(raw: Any) -> StallGroupMember:
    if not isinstance(raw, dict):
        raise ValueError("stall_group member must be an object")
    object_id = raw.get("object_id")
    if not isinstance(object_id, str) or not object_id.strip():
        raise ValueError("stall_group member object_id must be a nonempty string")
    geometry = raw.get("geometry")
    if not isinstance(geometry, list | tuple) or len(geometry) < 3:
        raise ValueError("stall_group member geometry must be a polygon")
    points = []
    for point in geometry:
        if not isinstance(point, list | tuple) or len(point) != 2:
            raise ValueError("stall_group member polygon points must contain two coordinates")
        try:
            x, y = float(point[0]), float(point[1])
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("stall_group member polygon coordinates must be finite numbers") from exc
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("stall_group member polygon coordinates must be finite numbers")
        points.append((x, y))
    polygon = ShapelyPolygon(points)
    if polygon.is_empty or not polygon.is_valid or polygon.area <= 0:
        raise ValueError("stall_group member geometry must be a valid polygon")
    stall_type_id = raw.get("stall_type_id")
    if stall_type_id is not None and (not isinstance(stall_type_id, str) or not stall_type_id):
        raise ValueError("stall_group member stall_type_id must be a nonempty string or null")
    try:
        angle = float(raw.get("angle_degrees", 0.0))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("stall_group member angle_degrees must be finite") from exc
    if not math.isfinite(angle):
        raise ValueError("stall_group member angle_degrees must be finite")
    for field in ("served_by_aisle_id", "aisle_side"):
        value = raw.get(field)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"stall_group member {field} must be a nonempty string or null")
    return StallGroupMember(
        object_id=object_id,
        geometry=points,
        stall_type_id=stall_type_id,
        angle_degrees=angle,
        served_by_aisle_id=raw.get("served_by_aisle_id"),
        aisle_side=raw.get("aisle_side"),
    )


def _stall_group_members(lock: LayoutLock) -> tuple[StallGroupMember, ...]:
    if lock.members:
        return lock.members
    if not lock.geometry:
        return ()
    return (StallGroupMember(lock.object_id, lock.geometry, lock.stall_type_id),)


def _matching_group_member(
    member: StallGroupMember, stalls: list[ParkingStall], used: set[int],
    id_indices: dict[str, list[int]], *, match_type: bool = True,
) -> int | None:
    # Prefer the original id, then allow official ids to change while the
    # locked geometry and declared type identify the same physical stall.
    candidates = chain(
        id_indices.get(member.object_id, ()),
        (index for index, stall in enumerate(stalls) if stall.id != member.object_id),
    )
    for index in candidates:
        if index in used:
            continue
        stall = stalls[index]
        if (not match_type or stall.stall_type_id == member.stall_type_id) and not _polygon_mismatch(member.geometry, stall.polygon):
            return index
    return None


def _stall_id_indices(stalls: list[ParkingStall]) -> dict[str, list[int]]:
    indices: dict[str, list[int]] = {}
    for index, stall in enumerate(stalls):
        indices.setdefault(stall.id, []).append(index)
    return indices


def lock_from_aisle(aisle: ParkingAisle, *, lock_id: str | None = None) -> LayoutLock:
    if aisle.role not in {"main", "aisle"}:
        raise ValueError("main_aisle locks require a main aisle")
    return LayoutLock(
        lock_id=lock_id or f"lock-{aisle.id}",
        kind="main_aisle",
        object_id=aisle.id,
        geometry=list(aisle.polygon),
        heading_degrees=aisle.angle_degrees,
        directionality=aisle.directionality,
        project_object_id=aisle.id,
    )


def lock_from_entrance(entrance: EntranceSpec, *, lock_id: str | None = None) -> LayoutLock:
    return LayoutLock(
        lock_id=lock_id or f"lock-entrance-{entrance.id}",
        kind="entrance",
        object_id=entrance.id,
        geometry=[entrance.center],
        heading_degrees=entrance.heading_degrees,
        width=entrance.width,
        project_object_id=entrance.id,
    )


def generation_locks_from_site(site: SiteSpec) -> list[LayoutLock]:
    raw = (site.constraints or {}).get("generation_locks") or []
    return [parse_lock(item) for item in raw]


def site_with_generation_locks(site: SiteSpec, locks: list[LayoutLock]) -> SiteSpec:
    constraints = dict(site.constraints or {})
    constraints["generation_locks"] = [lock.to_record() for lock in locks]
    return replace(site, constraints=constraints)


def apply_entrance_locks(site: SiteSpec, locks: list[LayoutLock]) -> SiteSpec:
    entrance_locks = {lock.object_id: lock for lock in locks if lock.kind == "entrance"}
    if not entrance_locks:
        return site
    updated: list[EntranceSpec] = []
    for entrance in site.entrances:
        lock = entrance_locks.get(entrance.id)
        if lock is None:
            updated.append(entrance)
            continue
        center = lock.geometry[0] if lock.geometry else entrance.center
        updated.append(
            replace(
                entrance,
                center=center,
                heading_degrees=lock.heading_degrees if lock.heading_degrees is not None else entrance.heading_degrees,
                width=lock.width if lock.width is not None else entrance.width,
            )
        )
    return replace(site, entrances=updated)


def prepare_site_locks(site: SiteSpec, locks: list[LayoutLock] | None) -> tuple[SiteSpec, list[LayoutLock]]:
    merged = list(locks or []) + generation_locks_from_site(site)
    if not merged:
        return site, []
    prepared = site_with_generation_locks(apply_entrance_locks(site, merged), merged)
    return prepared, merged


def generate_with_locks(
    site: SiteSpec,
    locks: list[LayoutLock],
    unconstrained: Callable[[SiteSpec], LayoutResult],
    finalize: Callable[[LayoutResult], LayoutResult],
) -> LayoutResult:
    """Pin locked geometry while regenerating the rest; do not post-draw moved objects."""

    main_lock = next((lock for lock in locks if lock.kind == "main_aisle"), None)
    if main_lock is not None:
        built = build_layout_from_main_lock(site, main_lock, locks)
        if built is None:
            return finalize(LayoutResult(site=site, stalls=[], aisles=[], generation_mode="locked_main_aisle"))
        return finalize(built)
    layout = unconstrained(site)
    overlaid = overlay_locked_stalls(layout, locks)
    if overlaid is layout:
        return layout
    return finalize(overlaid)


def build_layout_from_main_lock(site: SiteSpec, main_lock: LayoutLock, locks: list[LayoutLock]) -> LayoutResult | None:
    if not main_lock.geometry:
        return None
    from openparkcad.layout_geometry import available_area, polygon_points, turnaround_polygon
    from openparkcad.phase1_candidates import place_main_family_stalls
    from openparkcad.phase1_support import entry_capable_entrances
    from openparkcad.road_transitions import aisle_centerline

    entries = entry_capable_entrances(site)
    if not entries:
        return None
    heading = main_lock.heading_degrees if main_lock.heading_degrees is not None else _heading_from_polygon(main_lock.geometry)
    directionality = main_lock.directionality or "two_way"
    main = ParkingAisle(
        id=main_lock.object_id,
        polygon=list(main_lock.geometry),
        angle_degrees=heading,
        role="main",
        connected_to_entrance_id=entries[0].id,
        connected_aisle_ids=("A-TURNAROUND",),
        directionality=directionality,
    )
    centerline = aisle_centerline(main)
    if centerline is None or centerline.length < site.aisle_width:
        return None
    start = centerline.interpolate(0.0, normalized=True)
    geom_entrance = EntranceSpec(
        id=entries[0].id,
        mode=entries[0].mode,
        center=(float(start.x), float(start.y)),
        width=entries[0].width,
        heading_degrees=heading,
        allowed_movements=entries[0].allowed_movements,
    )
    usable = available_area(site)
    start_u = site.aisle_width * 0.25
    end_u = centerline.length - site.aisle_width * 0.25
    stalls = place_main_family_stalls(
        site,
        site.main_stall or site.stall,
        usable,
        geom_entrance,
        heading,
        start_u,
        end_u,
        served_by_aisle_id=main.id,
    )
    turnaround = ParkingAisle(
        id="A-TURNAROUND",
        polygon=polygon_points(turnaround_polygon(site, geom_entrance, heading, centerline.length)),
        angle_degrees=heading,
        role="turnaround",
        parent_aisle_id=main.id,
        directionality=directionality,
    )
    layout = LayoutResult(
        site=site,
        stalls=stalls,
        aisles=[main, turnaround],
        generation_mode="locked_main_aisle",
        main_entrance_id=entries[0].id,
        selected_heading_degrees=heading,
        selected_stall_type_id=site.stall.id,
    )
    return overlay_locked_stalls(layout, locks)


def overlay_locked_stalls(layout: LayoutResult, locks: list[LayoutLock]) -> LayoutResult:
    group_locks = [lock for lock in locks if lock.kind == "stall_group" and (lock.geometry or lock.members)]
    if not group_locks:
        return layout
    stalls = list(layout.stalls)
    parent_id = layout.aisles[0].id if layout.aisles else None
    id_indices = None
    for lock in group_locks:
        if lock.members:
            if id_indices is None:
                id_indices = _stall_id_indices(stalls)
            used: set[int] = set()
            aisle_ids = {aisle.id for aisle in layout.aisles}
            for member in lock.members:
                match = _matching_group_member(member, stalls, used, id_indices)
                if match is not None:
                    used.add(match)
                    continue
                match = _matching_group_member(member, stalls, used, id_indices, match_type=False)
                if match is not None:
                    stalls[match] = replace(
                        stalls[match],
                        stall_type_id=member.stall_type_id,
                        angle_degrees=member.angle_degrees,
                        served_by_aisle_id=member.served_by_aisle_id
                        if member.served_by_aisle_id in aisle_ids else parent_id,
                        aisle_side=member.aisle_side,
                    )
                    used.add(match)
                    continue
                stall_id = member.object_id
                existing_ids = {stall.id for stall in stalls}
                suffix = 1
                while stall_id in existing_ids:
                    stall_id = f"{member.object_id}-locked-{suffix}"
                    suffix += 1
                stalls.append(ParkingStall(
                    id=stall_id,
                    polygon=list(member.geometry),
                    angle_degrees=member.angle_degrees,
                    served_by_aisle_id=member.served_by_aisle_id
                    if member.served_by_aisle_id in aisle_ids else parent_id,
                    aisle_side=member.aisle_side,
                    stall_type_id=member.stall_type_id,
                ))
                used.add(len(stalls) - 1)
                id_indices.setdefault(stall_id, []).append(len(stalls) - 1)
            continue
        if any(not _polygon_mismatch(lock.geometry, stall.polygon) for stall in stalls):
            continue
        stalls.append(
            ParkingStall(
                id=lock.object_id,
                polygon=list(lock.geometry),
                angle_degrees=0.0,
                served_by_aisle_id=parent_id,
                stall_type_id=lock.stall_type_id,
            )
        )
        if id_indices is not None:
            id_indices.setdefault(lock.object_id, []).append(len(stalls) - 1)
    if stalls == layout.stalls:
        return layout
    return replace(layout, stalls=stalls)


def lock_site_conflicts(layout: LayoutResult, locks: list[LayoutLock]) -> list[dict[str, Any]]:
    from openparkcad.layout_geometry import available_area

    conflicts: list[dict[str, Any]] = []
    usable = available_area(layout.site)
    for lock in locks:
        if lock.kind not in {"main_aisle", "road", "stall_group"}:
            continue
        members = _stall_group_members(lock) if lock.kind == "stall_group" else (
            (StallGroupMember(lock.object_id, lock.geometry, None),) if lock.geometry else ()
        )
        for member in members:
            try:
                poly = ShapelyPolygon(member.geometry)
            except Exception:
                continue
            if poly.is_empty:
                continue
            leftover = poly.difference(usable)
            if leftover.area > _GEOM_TOLERANCE:
                conflict = {
                    "lock_id": lock.lock_id,
                    "reason": "locked_geometry_conflicts_with_site",
                    "object_id": lock.object_id,
                }
                if lock.members:
                    conflict["member_id"] = member.object_id
                conflicts.append(conflict)
    return conflicts


def _heading_from_polygon(points: list[tuple[float, float]]) -> float:
    best_length = -1.0
    heading = 0.0
    count = len(points)
    for index in range(count):
        start = points[index]
        end = points[(index + 1) % count]
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        if length > best_length:
            best_length = length
            heading = math.degrees(math.atan2(end[1] - start[1], end[0] - start[0]))
    return heading


def lock_from_stalls(stalls: list[ParkingStall], *, lock_id: str, project_object_id: str) -> LayoutLock:
    if not stalls:
        raise ValueError("stall_group lock requires at least one stall")
    # Keep the legacy iteration/error order for singleton locks.
    union_points: list[tuple[float, float]] = []
    for stall in stalls:
        union_points.extend(stall.polygon)
    geometry = list(stalls[0].polygon)
    stall_type_id = stalls[0].stall_type_id
    members = ()
    if len(stalls) > 1:
        members = tuple(_parse_stall_group_member({
            "object_id": stall.id,
            "geometry": stall.polygon,
            "stall_type_id": stall.stall_type_id,
            "angle_degrees": stall.angle_degrees,
            "served_by_aisle_id": stall.served_by_aisle_id,
            "aisle_side": stall.aisle_side,
        }) for stall in stalls)
        if len({member.object_id for member in members}) != len(members):
            raise ValueError("stall_group member object ids must be distinct")
    return LayoutLock(
        lock_id=lock_id,
        kind="stall_group",
        object_id=project_object_id,
        geometry=geometry,
        stall_type_id=stall_type_id,
        project_object_id=project_object_id,
        members=members,
    )


def locks_satisfied(layout: LayoutResult, locks: list[LayoutLock]) -> tuple[bool, list[dict[str, Any]]]:
    conflicts: list[dict[str, Any]] = []
    aisles = {aisle.id: aisle for aisle in layout.aisles}
    stalls = {stall.id: stall for stall in layout.stalls}
    id_indices = None
    for lock in locks:
        if lock.kind == "entrance":
            entrance = next((item for item in layout.site.entrances if item.id == lock.object_id), None)
            if entrance is None:
                conflicts.append({"lock_id": lock.lock_id, "reason": "locked_entrance_missing", "object_id": lock.object_id})
                continue
            if lock.heading_degrees is not None and abs(entrance.heading_degrees - lock.heading_degrees) > 1e-6:
                conflicts.append({"lock_id": lock.lock_id, "reason": "locked_entrance_heading_changed", "object_id": lock.object_id})
            if lock.width is not None and abs(entrance.width - lock.width) > 1e-6:
                conflicts.append({"lock_id": lock.lock_id, "reason": "locked_entrance_width_changed", "object_id": lock.object_id})
            if lock.geometry and _points_mismatch(lock.geometry[:1], [entrance.center]):
                conflicts.append({"lock_id": lock.lock_id, "reason": "locked_entrance_moved", "object_id": lock.object_id})
        elif lock.kind in {"main_aisle", "road"}:
            aisle = aisles.get(lock.object_id)
            if aisle is None and lock.kind == "main_aisle":
                aisle = next((item for item in layout.aisles if item.role == "main"), None)
            if aisle is None or lock.geometry is None or _polygon_mismatch(lock.geometry, aisle.polygon):
                conflicts.append({"lock_id": lock.lock_id, "reason": "locked_main_aisle_geometry_changed", "object_id": lock.object_id})
            elif lock.directionality and aisle.directionality != lock.directionality:
                conflicts.append({"lock_id": lock.lock_id, "reason": "locked_main_aisle_direction_changed", "object_id": lock.object_id})
        elif lock.kind == "stall_group":
            if lock.members:
                if id_indices is None:
                    id_indices = _stall_id_indices(layout.stalls)
                used: set[int] = set()
                for member in lock.members:
                    match = _matching_group_member(member, layout.stalls, used, id_indices)
                    if match is not None:
                        used.add(match)
                        continue
                    type_changed = any(
                        index not in used and not _polygon_mismatch(member.geometry, item.polygon)
                        and item.stall_type_id != member.stall_type_id
                        for index, item in enumerate(layout.stalls)
                    )
                    conflicts.append({
                        "lock_id": lock.lock_id,
                        "reason": "locked_stall_group_type_changed" if type_changed
                        else "locked_stall_group_moved_or_missing",
                        "object_id": lock.object_id,
                        "member_id": member.object_id,
                    })
                continue
            stall = stalls.get(lock.object_id)
            if stall is None:
                # group identity is stable; match by geometry
                match = next((item for item in layout.stalls if lock.geometry and not _polygon_mismatch(lock.geometry, item.polygon)), None)
                if match is None:
                    conflicts.append({"lock_id": lock.lock_id, "reason": "locked_stall_group_moved_or_missing", "object_id": lock.object_id})
            elif lock.geometry and _polygon_mismatch(lock.geometry, stall.polygon):
                conflicts.append({"lock_id": lock.lock_id, "reason": "locked_stall_group_moved_or_missing", "object_id": lock.object_id})
        else:
            conflicts.append({"lock_id": lock.lock_id, "reason": "unsupported_lock_kind", "object_id": lock.object_id})
    return not conflicts, conflicts


def _polygon_mismatch(left: list[tuple[float, float]], right: list[tuple[float, float]]) -> bool:
    try:
        a = ShapelyPolygon(left)
        b = ShapelyPolygon(right)
    except Exception:
        return True
    if a.is_empty or b.is_empty:
        return True
    return a.symmetric_difference(b).area > _GEOM_TOLERANCE


def _points_mismatch(left: list[tuple[float, float]], right: list[tuple[float, float]]) -> bool:
    if len(left) != len(right):
        return True
    return any(abs(a[0] - b[0]) > _GEOM_TOLERANCE or abs(a[1] - b[1]) > _GEOM_TOLERANCE for a, b in zip(left, right))
