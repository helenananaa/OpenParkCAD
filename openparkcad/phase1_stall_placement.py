"""Phase-1 stall-family placement, local coordinates, and end-cap rules.

This layer constructs stall records only. Candidate enumeration, validation,
ranking, and publication remain in the phase-1 coordinator.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import math

from shapely import affinity
from shapely.geometry import Polygon as ShapelyPolygon

from openparkcad.layout_geometry import area_overlaps, normalized_local_box_to_world, polygon_points
from openparkcad.models import EntranceSpec, ParkingStall, SiteSpec, StallSpec
from openparkcad.phase1_support import angled_module_angle, boolean_opt as _boolean_opt, module_angle_allowed


@dataclass(frozen=True)
class ConnectorGeometry:
    polygon: object
    u_min: float
    u_max: float
    center_v: float
    side: str
    inset_depth: float
    pattern: str = "same_side_u"
    v_min: float = 0.0
    v_max: float = 0.0


def place_main_family_stalls(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    start_u: float,
    end_u: float,
    *,
    served_by_aisle_id: str,
    v_center: float = 0.0,
    stall_gap_m: float = 0.0,
) -> list[ParkingStall]:
    """Place one stall family along a main/spine aisle (both sides)."""
    if isinstance(stall_gap_m, bool) or not math.isfinite(stall_gap_m) or stall_gap_m < 0:
        raise ValueError("stall_gap_m must be finite and nonnegative")
    if stall_gap_m and stall_spec.family != "perpendicular":
        raise ValueError("stall_gap_m currently supports perpendicular stalls only")
    probe = replace(site, stall=stall_spec, main_stall=stall_spec)
    return _stalls_along_main_aisle(
        probe,
        available,
        entrance,
        heading_degrees,
        start_u,
        end_u,
        served_by_aisle_id=served_by_aisle_id,
        v_center=v_center,
        stall_gap_m=stall_gap_m,
    )


def _stalls_along_main_aisle(
    site: SiteSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    start_u: float,
    end_u: float,
    *,
    served_by_aisle_id: str = "A-MAIN",
    v_center: float = 0.0,
    stall_gap_m: float = 0.0,
) -> list[ParkingStall]:
    stall_spec = _main_stall(site)
    if stall_spec.family == "t_end":
        # T-end family uses only end-cap bays; side modules are empty by design.
        return []
    if stall_spec.family == "angled":
        if abs(v_center) > 1e-9:
            return []  # angled offset strip not implemented for dogleg rear
        return _angled_stalls_along_main_aisle(site, stall_spec, available, entrance, heading_degrees, start_u, end_u)
    if stall_spec.family == "parallel":
        if abs(v_center) > 1e-9:
            return _parallel_stalls_along_offset_main(
                site, stall_spec, available, entrance, heading_degrees, start_u, end_u, v_center, served_by_aisle_id
            )
        return _parallel_stalls_along_main_aisle(site, stall_spec, available, entrance, heading_degrees, start_u, end_u)
    if stall_spec.family != "perpendicular":
        return []

    stalls: list[ParkingStall] = []
    u = start_u
    half = site.aisle_width / 2
    while u + stall_spec.width <= end_u:
        if not module_angle_allowed(90.0, stall_spec.allowed_angles):
            break
        for side in ("left", "right"):
            if side == "left":
                local = (
                    u,
                    v_center + half,
                    u + stall_spec.width,
                    v_center + half + stall_spec.length,
                )
            else:
                local = (
                    u,
                    v_center - half - stall_spec.length,
                    u + stall_spec.width,
                    v_center - half,
                )
            stall = normalized_local_box_to_world(local, entrance, heading_degrees)
            if available.covers(stall):
                stall_id = f"P-{len(stalls) + 1:03d}"
                stalls.append(
                    ParkingStall(
                        id=stall_id,
                        polygon=polygon_points(stall),
                        angle_degrees=heading_degrees,
                        served_by_aisle_id=served_by_aisle_id,
                        aisle_side=side,
                        stall_type_id=stall_spec.id,
                    )
                )
        u += stall_spec.width + stall_gap_m
    return stalls


def _parallel_stalls_along_offset_main(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    start_u: float,
    end_u: float,
    v_center: float,
    served_by_aisle_id: str,
) -> list[ParkingStall]:
    stalls: list[ParkingStall] = []
    u = start_u
    half = site.aisle_width / 2
    while u + stall_spec.length <= end_u + 1e-9:
        for side in ("left", "right"):
            if side == "left":
                local = (u, v_center + half, u + stall_spec.length, v_center + half + stall_spec.width)
            else:
                local = (u, v_center - half - stall_spec.width, u + stall_spec.length, v_center - half)
            stall = normalized_local_box_to_world(local, entrance, heading_degrees)
            if available.covers(stall):
                stalls.append(
                    ParkingStall(
                        id=f"P-{len(stalls) + 1:03d}",
                        polygon=polygon_points(stall),
                        angle_degrees=heading_degrees,
                        served_by_aisle_id=served_by_aisle_id,
                        aisle_side=side,
                        stall_type_id=stall_spec.id,
                    )
                )
        u += stall_spec.length
    return stalls


def _parallel_stalls_along_main_aisle(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    start_u: float,
    end_u: float,
) -> list[ParkingStall]:
    """Place parallel stalls with length along the aisle and width as lateral depth."""
    stalls: list[ParkingStall] = []
    u = start_u
    while u + stall_spec.length <= end_u + 1e-9:
        for side in ("left", "right"):
            if side == "left":
                local = (u, site.aisle_width / 2, u + stall_spec.length, site.aisle_width / 2 + stall_spec.width)
            else:
                local = (u, -site.aisle_width / 2 - stall_spec.width, u + stall_spec.length, -site.aisle_width / 2)
            stall = normalized_local_box_to_world(local, entrance, heading_degrees)
            if available.covers(stall):
                stall_id = f"P-{len(stalls) + 1:03d}"
                stalls.append(
                    ParkingStall(
                        id=stall_id,
                        polygon=polygon_points(stall),
                        angle_degrees=heading_degrees,
                        served_by_aisle_id="A-MAIN",
                        aisle_side=side,
                        stall_type_id=stall_spec.id,
                    )
                )
        u += stall_spec.length
    return stalls


def _angled_stalls_along_main_aisle(site: SiteSpec, stall_spec: StallSpec, available, entrance: EntranceSpec, heading_degrees: float, start_u: float, end_u: float) -> list[ParkingStall]:
    angle = angled_module_angle(stall_spec.allowed_angles)
    if angle is None:
        return []

    stalls: list[ParkingStall] = []
    theta = math.radians(angle)
    front_pitch = stall_spec.width / math.sin(theta)
    forward_shift = stall_spec.length * math.cos(theta)
    lateral_depth = stall_spec.length * math.sin(theta)
    u = start_u
    while u + front_pitch + forward_shift <= end_u + 1e-9:
        for side in ("left", "right"):
            direction = 1 if side == "left" else -1
            front_v = direction * site.aisle_width / 2
            local_points = [
                (u, front_v),
                (u + front_pitch, front_v),
                (u + front_pitch + forward_shift, front_v + direction * lateral_depth),
                (u + forward_shift, front_v + direction * lateral_depth),
            ]
            stall = _local_polygon_to_world(local_points, entrance, heading_degrees)
            if available.covers(stall):
                stall_id = f"P-{len(stalls) + 1:03d}"
                stalls.append(
                    ParkingStall(
                        id=stall_id,
                        polygon=polygon_points(stall),
                        angle_degrees=heading_degrees + direction * angle,
                        served_by_aisle_id="A-MAIN",
                        aisle_side=side,
                        stall_type_id=stall_spec.id,
                    )
                )
        u += front_pitch
    return stalls


def place_branch_family_stalls(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    branch_u: float,
    side: str,
    branch_id: str,
    start_t: float,
    end_t: float,
    occupied,
    start_index: int = 1,
) -> list[ParkingStall]:
    """Place one stall family along a branch aisle (both stall sides)."""
    probe = replace(site, stall=stall_spec, branch_stall=stall_spec)
    return _stalls_along_branch(
        probe,
        available,
        entrance,
        heading_degrees,
        branch_u,
        side,
        branch_id,
        start_t,
        end_t,
        occupied,
        start_index,
    )


def _stalls_along_branch(
    site: SiteSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    branch_u: float,
    side: str,
    branch_id: str,
    start_t: float,
    end_t: float,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    stall_spec = _branch_stall(site)
    if stall_spec.family == "t_end":
        return []
    if stall_spec.family == "angled":
        return _angled_stalls_along_branch(
            site,
            stall_spec,
            available,
            entrance,
            heading_degrees,
            branch_u,
            side,
            branch_id,
            start_t,
            end_t,
            occupied,
            start_index,
        )
    if stall_spec.family == "parallel":
        return _parallel_stalls_along_branch(
            site,
            stall_spec,
            available,
            entrance,
            heading_degrees,
            branch_u,
            side,
            branch_id,
            start_t,
            end_t,
            occupied,
            start_index,
        )
    if stall_spec.family != "perpendicular":
        return []

    stalls: list[ParkingStall] = []
    t = start_t
    direction = 1 if side == "left" else -1
    while t + stall_spec.width <= end_t:
        if not module_angle_allowed(90.0, stall_spec.allowed_angles):
            break
        for stall_side in ("left", "right"):
            if stall_side == "left":
                local = (
                    branch_u + site.aisle_width / 2,
                    direction * t,
                    branch_u + site.aisle_width / 2 + stall_spec.length,
                    direction * (t + stall_spec.width),
                )
            else:
                local = (
                    branch_u - site.aisle_width / 2 - stall_spec.length,
                    direction * t,
                    branch_u - site.aisle_width / 2,
                    direction * (t + stall_spec.width),
                )
            stall = normalized_local_box_to_world(local, entrance, heading_degrees)
            if available.covers(stall) and not area_overlaps(occupied, stall):
                stall_id = f"P-{start_index + len(stalls):03d}"
                stalls.append(
                    ParkingStall(
                        id=stall_id,
                        polygon=polygon_points(stall),
                        angle_degrees=heading_degrees + (90 if side == "left" else -90),
                        served_by_aisle_id=branch_id,
                        aisle_side=stall_side,
                        stall_type_id=stall_spec.id,
                    )
                )
        t += stall_spec.width
    return stalls


def _parallel_stalls_along_branch(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    branch_u: float,
    side: str,
    branch_id: str,
    start_t: float,
    end_t: float,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    stalls: list[ParkingStall] = []
    t = start_t
    direction = 1 if side == "left" else -1
    branch_heading = heading_degrees + (90 if side == "left" else -90)
    while t + stall_spec.length <= end_t + 1e-9:
        for stall_side in ("left", "right"):
            if stall_side == "left":
                local = (
                    branch_u + site.aisle_width / 2,
                    direction * t,
                    branch_u + site.aisle_width / 2 + stall_spec.width,
                    direction * (t + stall_spec.length),
                )
            else:
                local = (
                    branch_u - site.aisle_width / 2 - stall_spec.width,
                    direction * t,
                    branch_u - site.aisle_width / 2,
                    direction * (t + stall_spec.length),
                )
            stall = normalized_local_box_to_world(local, entrance, heading_degrees)
            if available.covers(stall) and not area_overlaps(occupied, stall):
                stall_id = f"P-{start_index + len(stalls):03d}"
                stalls.append(
                    ParkingStall(
                        id=stall_id,
                        polygon=polygon_points(stall),
                        angle_degrees=branch_heading,
                        served_by_aisle_id=branch_id,
                        aisle_side=stall_side,
                        stall_type_id=stall_spec.id,
                    )
                )
        t += stall_spec.length
    return stalls


def _angled_stalls_along_branch(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    branch_u: float,
    side: str,
    branch_id: str,
    start_t: float,
    end_t: float,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    angle = angled_module_angle(stall_spec.allowed_angles)
    if angle is None:
        return []

    stalls: list[ParkingStall] = []
    theta = math.radians(angle)
    front_pitch = stall_spec.width / math.sin(theta)
    forward_shift = stall_spec.length * math.cos(theta)
    lateral_depth = stall_spec.length * math.sin(theta)
    direction = 1 if side == "left" else -1
    branch_heading = heading_degrees + (90 if side == "left" else -90)
    t = start_t
    while t + front_pitch + forward_shift <= end_t + 1e-9:
        for stall_side in ("left", "right"):
            cross = 1 if stall_side == "left" else -1
            front_u = branch_u + cross * site.aisle_width / 2
            local_points = [
                (front_u, direction * t),
                (front_u, direction * (t + front_pitch)),
                (front_u + cross * lateral_depth, direction * (t + front_pitch + forward_shift)),
                (front_u + cross * lateral_depth, direction * (t + forward_shift)),
            ]
            stall = _local_polygon_to_world(local_points, entrance, heading_degrees)
            if available.covers(stall) and not area_overlaps(occupied, stall):
                stall_id = f"P-{start_index + len(stalls):03d}"
                stalls.append(
                    ParkingStall(
                        id=stall_id,
                        polygon=polygon_points(stall),
                        angle_degrees=branch_heading + cross * angle,
                        served_by_aisle_id=branch_id,
                        aisle_side=stall_side,
                        stall_type_id=stall_spec.id,
                    )
                )
        t += front_pitch
    return stalls


def place_connector_family_stalls(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    connector: ConnectorGeometry,
    connector_id: str,
    occupied,
    start_index: int = 1,
) -> list[ParkingStall]:
    """Place one stall family along a connector (same-side U supports extra families)."""
    probe = replace(site, stall=stall_spec, branch_stall=stall_spec)
    return _stalls_along_connector(
        probe,
        available,
        entrance,
        heading_degrees,
        connector,
        connector_id,
        occupied,
        start_index,
    )


def _stalls_along_connector(
    site: SiteSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    connector: ConnectorGeometry,
    connector_id: str,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    stall_spec = _connector_stall(site)
    if connector.pattern == "opposite_cross":
        if stall_spec.family == "parallel":
            return _parallel_stalls_along_opposite_connector(
                site, stall_spec, available, entrance, heading_degrees, connector, connector_id, occupied, start_index
            )
        if stall_spec.family == "angled":
            return _angled_stalls_along_opposite_connector(
                site, stall_spec, available, entrance, heading_degrees, connector, connector_id, occupied, start_index
            )
        if stall_spec.family != "perpendicular" or not module_angle_allowed(90.0, stall_spec.allowed_angles):
            return []
        return _stalls_along_opposite_connector(
            site,
            stall_spec,
            available,
            entrance,
            heading_degrees,
            connector,
            connector_id,
            occupied,
            start_index,
        )
    if connector.pattern == "opposite_end_loop":
        if stall_spec.family == "parallel":
            return _parallel_stalls_along_end_loop_connector(
                site, stall_spec, available, entrance, heading_degrees, connector, connector_id, occupied, start_index
            )
        if stall_spec.family == "angled":
            return _angled_stalls_along_end_loop_connector(
                site, stall_spec, available, entrance, heading_degrees, connector, connector_id, occupied, start_index
            )
        if stall_spec.family != "perpendicular" or not module_angle_allowed(90.0, stall_spec.allowed_angles):
            return []
        return _stalls_along_end_loop_connector(
            site,
            stall_spec,
            available,
            entrance,
            heading_degrees,
            connector,
            connector_id,
            occupied,
            start_index,
        )
    if stall_spec.family == "parallel":
        return _parallel_stalls_along_same_side_connector(
            site,
            stall_spec,
            available,
            entrance,
            heading_degrees,
            connector,
            connector_id,
            occupied,
            start_index,
        )
    if stall_spec.family == "angled":
        return _angled_stalls_along_same_side_connector(
            site,
            stall_spec,
            available,
            entrance,
            heading_degrees,
            connector,
            connector_id,
            occupied,
            start_index,
        )
    if stall_spec.family != "perpendicular" or not module_angle_allowed(90.0, stall_spec.allowed_angles):
        return []

    stalls: list[ParkingStall] = []
    throat = 0.0 if _connector_l_shape_end_stalls_enabled(site) else _connector_throat_length(site)
    u = connector.u_min + throat
    end_u = connector.u_max - throat
    if end_u - u < stall_spec.width:
        return stalls

    direction = 1 if connector.side == "left" else -1
    half_width = site.aisle_width / 2
    while u + stall_spec.width <= end_u + 1e-9:
        for stall_side in ("outer", "inner"):
            if stall_side == "outer":
                v1 = connector.center_v + direction * half_width
                v2 = connector.center_v + direction * (half_width + stall_spec.length)
            else:
                v1 = connector.center_v - direction * half_width
                v2 = connector.center_v - direction * (half_width + stall_spec.length)
            stall = normalized_local_box_to_world((u, v1, u + stall_spec.width, v2), entrance, heading_degrees)
            if available.covers(stall) and not area_overlaps(occupied, stall):
                stalls.append(
                    ParkingStall(
                        id=f"P-{start_index + len(stalls):03d}",
                        polygon=polygon_points(stall),
                        angle_degrees=heading_degrees,
                        served_by_aisle_id=connector_id,
                        aisle_side=stall_side,
                        stall_type_id=stall_spec.id,
                    )
                )
        u += stall_spec.width
    return stalls


def _parallel_stalls_along_same_side_connector(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    connector: ConnectorGeometry,
    connector_id: str,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    stalls: list[ParkingStall] = []
    throat = 0.0 if _connector_l_shape_end_stalls_enabled(site) else _connector_throat_length(site)
    u = connector.u_min + throat
    end_u = connector.u_max - throat
    if end_u - u < stall_spec.length:
        return stalls
    direction = 1 if connector.side == "left" else -1
    half_width = site.aisle_width / 2
    while u + stall_spec.length <= end_u + 1e-9:
        for stall_side in ("outer", "inner"):
            if stall_side == "outer":
                v1 = connector.center_v + direction * half_width
                v2 = connector.center_v + direction * (half_width + stall_spec.width)
            else:
                v1 = connector.center_v - direction * half_width
                v2 = connector.center_v - direction * (half_width + stall_spec.width)
            stall = normalized_local_box_to_world((u, v1, u + stall_spec.length, v2), entrance, heading_degrees)
            if available.covers(stall) and not area_overlaps(occupied, stall):
                stalls.append(
                    ParkingStall(
                        id=f"P-{start_index + len(stalls):03d}",
                        polygon=polygon_points(stall),
                        angle_degrees=heading_degrees,
                        served_by_aisle_id=connector_id,
                        aisle_side=stall_side,
                        stall_type_id=stall_spec.id,
                    )
                )
        u += stall_spec.length
    return stalls


def _angled_stalls_along_same_side_connector(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    connector: ConnectorGeometry,
    connector_id: str,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    angle = angled_module_angle(stall_spec.allowed_angles)
    if angle is None:
        return []
    stalls: list[ParkingStall] = []
    throat = 0.0 if _connector_l_shape_end_stalls_enabled(site) else _connector_throat_length(site)
    u = connector.u_min + throat
    end_u = connector.u_max - throat
    theta = math.radians(angle)
    front_pitch = stall_spec.width / math.sin(theta)
    forward_shift = stall_spec.length * math.cos(theta)
    lateral_depth = stall_spec.length * math.sin(theta)
    direction = 1 if connector.side == "left" else -1
    half_width = site.aisle_width / 2
    while u + front_pitch + forward_shift <= end_u + 1e-9:
        for stall_side in ("outer", "inner"):
            side_dir = direction if stall_side == "outer" else -direction
            front_v = connector.center_v + side_dir * half_width
            local_points = [
                (u, front_v),
                (u + front_pitch, front_v),
                (u + front_pitch + forward_shift, front_v + side_dir * lateral_depth),
                (u + forward_shift, front_v + side_dir * lateral_depth),
            ]
            stall = _local_polygon_to_world(local_points, entrance, heading_degrees)
            if available.covers(stall) and not area_overlaps(occupied, stall):
                stalls.append(
                    ParkingStall(
                        id=f"P-{start_index + len(stalls):03d}",
                        polygon=polygon_points(stall),
                        angle_degrees=heading_degrees + side_dir * angle,
                        served_by_aisle_id=connector_id,
                        aisle_side=stall_side,
                        stall_type_id=stall_spec.id,
                    )
                )
        u += front_pitch
    return stalls


def _stalls_along_end_loop_connector(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    connector: ConnectorGeometry,
    connector_id: str,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    """Place stalls on the far face of the end-loop crossbar (away from the main aisle)."""
    stalls: list[ParkingStall] = []
    throat = 0.0 if _connector_l_shape_end_stalls_enabled(site) else _connector_throat_length(site)
    # End cross sits at the high-u edge of the connector envelope.
    u_front = connector.u_max - site.aisle_width
    v = connector.v_min + throat
    end_v = connector.v_max - throat
    if end_v - v < stall_spec.width:
        return stalls
    while v + stall_spec.width <= end_v + 1e-9:
        # Skip main-aisle band.
        if abs(v + stall_spec.width / 2) <= site.aisle_width / 2 + stall_spec.width:
            v += stall_spec.width
            continue
        local = (
            u_front + site.aisle_width / 2,
            v,
            u_front + site.aisle_width / 2 + stall_spec.length,
            v + stall_spec.width,
        )
        stall = normalized_local_box_to_world(local, entrance, heading_degrees)
        if available.covers(stall) and not area_overlaps(occupied, stall):
            stalls.append(
                ParkingStall(
                    id=f"P-{start_index + len(stalls):03d}",
                    polygon=polygon_points(stall),
                    angle_degrees=heading_degrees,
                    served_by_aisle_id=connector_id,
                    aisle_side="outer",
                    stall_type_id=stall_spec.id,
                )
            )
        v += stall_spec.width
    return stalls


def _stalls_along_opposite_connector(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    connector: ConnectorGeometry,
    connector_id: str,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    """Place 90-degree stalls on both long sides of an opposite-side cross aisle."""
    stalls: list[ParkingStall] = []
    throat = 0.0 if _connector_l_shape_end_stalls_enabled(site) else _connector_throat_length(site)
    v = connector.v_min + throat
    end_v = connector.v_max - throat
    if end_v - v < stall_spec.width:
        return stalls
    half_width = site.aisle_width / 2
    u_center = 0.5 * (connector.u_min + connector.u_max)
    while v + stall_spec.width <= end_v + 1e-9:
        # Skip the main-aisle band so cross-aisle stalls do not land on the spine.
        if abs(v + stall_spec.width / 2) <= half_width + stall_spec.width:
            v += stall_spec.width
            continue
        for stall_side, cross in (("left", 1.0), ("right", -1.0)):
            if cross > 0:
                local = (
                    u_center + half_width,
                    v,
                    u_center + half_width + stall_spec.length,
                    v + stall_spec.width,
                )
            else:
                local = (
                    u_center - half_width - stall_spec.length,
                    v,
                    u_center - half_width,
                    v + stall_spec.width,
                )
            stall = normalized_local_box_to_world(local, entrance, heading_degrees)
            if available.covers(stall) and not area_overlaps(occupied, stall):
                stalls.append(
                    ParkingStall(
                        id=f"P-{start_index + len(stalls):03d}",
                        polygon=polygon_points(stall),
                        angle_degrees=heading_degrees + (90.0 if cross > 0 else -90.0),
                        served_by_aisle_id=connector_id,
                        aisle_side=stall_side,
                        stall_type_id=stall_spec.id,
                    )
                )
        v += stall_spec.width
    return stalls


def _parallel_stalls_along_opposite_connector(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    connector: ConnectorGeometry,
    connector_id: str,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    stalls: list[ParkingStall] = []
    throat = 0.0 if _connector_l_shape_end_stalls_enabled(site) else _connector_throat_length(site)
    v = connector.v_min + throat
    end_v = connector.v_max - throat
    if end_v - v < stall_spec.length:
        return stalls
    half_width = site.aisle_width / 2
    u_center = 0.5 * (connector.u_min + connector.u_max)
    while v + stall_spec.length <= end_v + 1e-9:
        if abs(v + stall_spec.length / 2) <= half_width + stall_spec.width:
            v += stall_spec.length
            continue
        for stall_side, cross in (("left", 1.0), ("right", -1.0)):
            if cross > 0:
                local = (
                    u_center + half_width,
                    v,
                    u_center + half_width + stall_spec.width,
                    v + stall_spec.length,
                )
            else:
                local = (
                    u_center - half_width - stall_spec.width,
                    v,
                    u_center - half_width,
                    v + stall_spec.length,
                )
            stall = normalized_local_box_to_world(local, entrance, heading_degrees)
            if available.covers(stall) and not area_overlaps(occupied, stall):
                stalls.append(
                    ParkingStall(
                        id=f"P-{start_index + len(stalls):03d}",
                        polygon=polygon_points(stall),
                        angle_degrees=heading_degrees + (90.0 if cross > 0 else -90.0),
                        served_by_aisle_id=connector_id,
                        aisle_side=stall_side,
                        stall_type_id=stall_spec.id,
                    )
                )
        v += stall_spec.length
    return stalls


def _angled_stalls_along_opposite_connector(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    connector: ConnectorGeometry,
    connector_id: str,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    angle = angled_module_angle(stall_spec.allowed_angles)
    if angle is None:
        return []
    stalls: list[ParkingStall] = []
    throat = 0.0 if _connector_l_shape_end_stalls_enabled(site) else _connector_throat_length(site)
    v = connector.v_min + throat
    end_v = connector.v_max - throat
    theta = math.radians(angle)
    front_pitch = stall_spec.width / math.sin(theta)
    forward_shift = stall_spec.length * math.cos(theta)
    lateral_depth = stall_spec.length * math.sin(theta)
    half_width = site.aisle_width / 2
    u_center = 0.5 * (connector.u_min + connector.u_max)
    while v + front_pitch + forward_shift <= end_v + 1e-9:
        if abs(v + (front_pitch + forward_shift) / 2) <= half_width + stall_spec.width:
            v += front_pitch
            continue
        for stall_side, cross in (("left", 1.0), ("right", -1.0)):
            front_u = u_center + cross * half_width
            local_points = [
                (front_u, v),
                (front_u, v + front_pitch),
                (front_u + cross * lateral_depth, v + front_pitch + forward_shift),
                (front_u + cross * lateral_depth, v + forward_shift),
            ]
            stall = _local_polygon_to_world(local_points, entrance, heading_degrees)
            if available.covers(stall) and not area_overlaps(occupied, stall):
                stalls.append(
                    ParkingStall(
                        id=f"P-{start_index + len(stalls):03d}",
                        polygon=polygon_points(stall),
                        angle_degrees=heading_degrees + cross * angle,
                        served_by_aisle_id=connector_id,
                        aisle_side=stall_side,
                        stall_type_id=stall_spec.id,
                    )
                )
        v += front_pitch
    return stalls


def _parallel_stalls_along_end_loop_connector(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    connector: ConnectorGeometry,
    connector_id: str,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    stalls: list[ParkingStall] = []
    throat = 0.0 if _connector_l_shape_end_stalls_enabled(site) else _connector_throat_length(site)
    u_front = connector.u_max - site.aisle_width
    v = connector.v_min + throat
    end_v = connector.v_max - throat
    if end_v - v < stall_spec.length:
        return stalls
    while v + stall_spec.length <= end_v + 1e-9:
        if abs(v + stall_spec.length / 2) <= site.aisle_width / 2 + stall_spec.width:
            v += stall_spec.length
            continue
        local = (
            u_front + site.aisle_width / 2,
            v,
            u_front + site.aisle_width / 2 + stall_spec.width,
            v + stall_spec.length,
        )
        stall = normalized_local_box_to_world(local, entrance, heading_degrees)
        if available.covers(stall) and not area_overlaps(occupied, stall):
            stalls.append(
                ParkingStall(
                    id=f"P-{start_index + len(stalls):03d}",
                    polygon=polygon_points(stall),
                    angle_degrees=heading_degrees,
                    served_by_aisle_id=connector_id,
                    aisle_side="outer",
                    stall_type_id=stall_spec.id,
                )
            )
        v += stall_spec.length
    return stalls


def _angled_stalls_along_end_loop_connector(
    site: SiteSpec,
    stall_spec: StallSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    connector: ConnectorGeometry,
    connector_id: str,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    angle = angled_module_angle(stall_spec.allowed_angles)
    if angle is None:
        return []
    stalls: list[ParkingStall] = []
    throat = 0.0 if _connector_l_shape_end_stalls_enabled(site) else _connector_throat_length(site)
    u_front = connector.u_max - site.aisle_width
    v = connector.v_min + throat
    end_v = connector.v_max - throat
    theta = math.radians(angle)
    front_pitch = stall_spec.width / math.sin(theta)
    forward_shift = stall_spec.length * math.cos(theta)
    lateral_depth = stall_spec.length * math.sin(theta)
    front_u = u_front + site.aisle_width / 2
    while v + front_pitch + forward_shift <= end_v + 1e-9:
        if abs(v + (front_pitch + forward_shift) / 2) <= site.aisle_width / 2 + stall_spec.width:
            v += front_pitch
            continue
        local_points = [
            (front_u, v),
            (front_u, v + front_pitch),
            (front_u + lateral_depth, v + front_pitch + forward_shift),
            (front_u + lateral_depth, v + forward_shift),
        ]
        stall = _local_polygon_to_world(local_points, entrance, heading_degrees)
        if available.covers(stall) and not area_overlaps(occupied, stall):
            stalls.append(
                ParkingStall(
                    id=f"P-{start_index + len(stalls):03d}",
                    polygon=polygon_points(stall),
                    angle_degrees=heading_degrees + angle,
                    served_by_aisle_id=connector_id,
                    aisle_side="outer",
                    stall_type_id=stall_spec.id,
                )
            )
        v += front_pitch
    return stalls


def _connector_throat_length(site: SiteSpec) -> float:
    raw = site.optimization.get("connector_throat_length", site.aisle_width)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = site.aisle_width
    return max(value, 0.0)


def _connector_l_shape_end_stalls_enabled(site: SiteSpec) -> bool:
    raw = site.optimization.get(
        "connector_allow_l_shape_end_stalls",
        site.optimization.get("maneuver_l_shape_fallback", True),
    )
    if isinstance(raw, str):
        return raw.strip().lower() not in {"false", "0", "no", "off"}
    return bool(raw)


def _world_to_local(point: tuple[float, float], entrance: EntranceSpec, heading_degrees: float) -> tuple[float, float]:
    dx = float(point[0]) - entrance.center[0]
    dy = float(point[1]) - entrance.center[1]
    heading = math.radians(heading_degrees)
    u = dx * math.cos(heading) + dy * math.sin(heading)
    v = -dx * math.sin(heading) + dy * math.cos(heading)
    return u, v


def _local_to_world(
    u: float,
    v: float,
    entrance: EntranceSpec,
    heading_degrees: float,
) -> tuple[float, float]:
    heading = math.radians(heading_degrees)
    x = entrance.center[0] + u * math.cos(heading) - v * math.sin(heading)
    y = entrance.center[1] + u * math.sin(heading) + v * math.cos(heading)
    return (float(x), float(y))


def _local_polygon_to_world(points: list[tuple[float, float]], entrance: EntranceSpec, heading_degrees: float):
    geometry = ShapelyPolygon(points)
    rotated = affinity.rotate(geometry, heading_degrees, origin=(0, 0), use_radians=False)
    return affinity.translate(rotated, xoff=entrance.center[0], yoff=entrance.center[1])


def _main_stall(site: SiteSpec) -> StallSpec:
    return site.main_stall or site.stall


def _branch_stall(site: SiteSpec) -> StallSpec:
    return site.branch_stall or site.main_stall or site.stall


def _connector_stall(site: SiteSpec) -> StallSpec:
    return _branch_stall(site)


def _module_step_width(site: SiteSpec) -> float:
    return min(_module_pitch(_main_stall(site)), _module_pitch(_branch_stall(site)))


def _module_pitch(stall_spec: StallSpec) -> float:
    """Along-aisle spacing for one stall module of the given family."""
    if stall_spec.family == "parallel":
        return stall_spec.length
    return stall_spec.width


def _t_end_stall_spec(site: SiteSpec, role: str) -> StallSpec | None:
    """Return the stall dimensions used for end-cap bays, if any.

    - ``family == t_end`` always places end-cap stalls for that role.
    - Other families may opt in with ``optimization.enable_t_end_caps``.
    End-cap identity is reported with the active stall type id and
    ``aisle_side="end"`` so maneuver dispatch does not need a synthetic type.
    """
    active = _main_stall(site) if role == "main" else _branch_stall(site)
    if active.family == "t_end":
        return active
    if not _boolean_opt(site.optimization.get("enable_t_end_caps", False)):
        return None
    if active.family not in {"perpendicular", "angled", "parallel"}:
        return None
    # Geometry is a 90-degree end bay sized from the active module.
    return StallSpec(
        id=active.id,
        family="t_end",
        width=active.width,
        length=active.length,
        allowed_angles=(90.0,),
        drive_over=False,
        access_sides=("front",),
        blocked_sides=(),
        classifications=active.classifications,
        fixed_features=active.fixed_features,
    )


def _t_end_envelope_clearance(site: SiteSpec) -> float:
    """Extra far-edge room so a requested exact T-end envelope stays on site."""
    vehicle = site.vehicle
    if vehicle is None:
        return 0.0
    raw = site.constraints.get("maneuvering", {}) if isinstance(site.constraints, dict) else {}
    if not isinstance(raw, dict) or not _boolean_opt(raw.get("require_swept_path_check", False)):
        return 0.0
    try:
        margin = float(vehicle.swept_path_margin)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(margin) or margin < 0.0:
        return 0.0
    return margin


def _aisle_length_with_t_end_reserve(
    max_length: float,
    min_length: float,
    t_end_spec: StallSpec | None,
    *,
    force_reserve: bool,
    envelope_clearance: float = 0.0,
) -> float:
    """Reserve clear depth beyond the aisle end for t_end / end-cap bays."""
    if t_end_spec is None or not force_reserve:
        return max_length
    extra = max(float(envelope_clearance), 0.0)
    reserved = max_length - t_end_spec.length - extra
    if reserved > min_length:
        return reserved
    return max_length


def _t_end_stalls_for_main(
    site: SiteSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    aisle_length: float,
    start_index: int,
    occupied,
    *,
    v_center: float = 0.0,
) -> list[ParkingStall]:
    stall_spec = _t_end_stall_spec(site, role="main")
    if stall_spec is None:
        return []
    if not module_angle_allowed(90.0, stall_spec.allowed_angles):
        return []

    span = 2.0 * site.aisle_width
    count = max(int(span // stall_spec.width), 0)
    if count <= 0:
        return []
    start_v = v_center - 0.5 * count * stall_spec.width
    stalls: list[ParkingStall] = []
    for index in range(count):
        v1 = start_v + index * stall_spec.width
        v2 = v1 + stall_spec.width
        local = (aisle_length, v1, aisle_length + stall_spec.length, v2)
        stall = normalized_local_box_to_world(local, entrance, heading_degrees)
        if not available.covers(stall) or area_overlaps(occupied, stall):
            continue
        stalls.append(
            ParkingStall(
                id=f"P-{start_index + len(stalls):03d}",
                polygon=polygon_points(stall),
                angle_degrees=heading_degrees,
                served_by_aisle_id="A-TURNAROUND",
                aisle_side="end",
                stall_type_id=stall_spec.id,
            )
        )
    return stalls


def _t_end_stalls_for_branch(
    site: SiteSpec,
    available,
    entrance: EntranceSpec,
    heading_degrees: float,
    branch_u: float,
    side: str,
    branch_id: str,
    branch_length: float,
    occupied,
    start_index: int,
) -> list[ParkingStall]:
    stall_spec = _t_end_stall_spec(site, role="branch")
    if stall_spec is None:
        return []
    if not module_angle_allowed(90.0, stall_spec.allowed_angles):
        return []

    span = 2.0 * site.aisle_width
    count = max(int(span // stall_spec.width), 0)
    if count <= 0:
        return []
    branch_heading = heading_degrees + (90 if side == "left" else -90)
    start_u = branch_u - 0.5 * count * stall_spec.width
    turnaround_id = f"{branch_id}-TURNAROUND"
    stalls: list[ParkingStall] = []
    for index in range(count):
        u1 = start_u + index * stall_spec.width
        u2 = u1 + stall_spec.width
        if side == "left":
            local = (u1, branch_length, u2, branch_length + stall_spec.length)
        else:
            local = (u1, -branch_length - stall_spec.length, u2, -branch_length)
        stall = normalized_local_box_to_world(local, entrance, heading_degrees)
        if not available.covers(stall) or area_overlaps(occupied, stall):
            continue
        stalls.append(
            ParkingStall(
                id=f"P-{start_index + len(stalls):03d}",
                polygon=polygon_points(stall),
                angle_degrees=branch_heading,
                served_by_aisle_id=turnaround_id,
                aisle_side="end",
                stall_type_id=stall_spec.id,
            )
        )
    return stalls
