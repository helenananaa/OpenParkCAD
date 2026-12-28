"""Project scoped site geometry into a metric, gate-aligned road design domain."""
from __future__ import annotations

from dataclasses import dataclass
from math import cos, radians, sin

from shapely import get_parts, set_precision
from shapely.affinity import affine_transform
from shapely.geometry import LineString, Polygon, box
from shapely.geometry.base import BaseGeometry

from openparkcad.models import Point, SiteSpec
from openparkcad.site_constraints import site_usable_area
from openparkcad.swept_path import resolve_vehicle_overhangs
from openparkcad.vehicle_kinematics import rear_axle_turning_radius

from .topology import EPS, Link, Port, merge, point, snap


@dataclass(frozen=True)
class Frame:
    origin: Point
    angle: float

    @property
    def rotation(self):
        return cos(radians(self.angle)), sin(radians(self.angle))

    def to_local(self, p: Point) -> Point:
        c, s = self.rotation
        dx, dy = p[0] - self.origin[0], p[1] - self.origin[1]
        return snap(c * dx + s * dy), snap(-s * dx + c * dy)

    def to_world(self, p: Point) -> Point:
        c, s = self.rotation
        return self.origin[0] + c * p[0] - s * p[1], self.origin[1] + s * p[0] + c * p[1]

    def local_geometry(self, shape: BaseGeometry) -> BaseGeometry:
        c, s = self.rotation
        x, y = self.origin
        # Stabilise projected events, never the final world-space checks.
        return set_precision(affine_transform(shape, [c, s, -s, c, -x * c - y * s, x * s - y * c]), EPS)


@dataclass(frozen=True)
class Domain:
    frame: Frame
    ports: tuple[Port, ...]
    roads: BaseGeometry
    parking: BaseGeometry
    centers: BaseGeometry
    width: float
    depth: float
    bay: float
    radius: float
    lead: float
    default_gap: float

    @property
    def half(self):
        return self.width / 2

    @property
    def turn(self):
        return max(2 * self.radius, self.lead)

    @property
    def pitch(self):
        return self.width + 2 * self.depth + self.default_gap

    def dock(self, gate: Port) -> Point:
        return gate.inward(self.lead)

    @classmethod
    def from_site(cls, site: SiteSpec) -> Domain:
        primary = next((p for p in site.entrances if p.mode != "exit_only" and "enter" in p.allowed_movements), None)
        if primary is None:
            raise ValueError("road graph requires an entry-capable gate")
        frame = Frame(primary.center, (primary.heading_degrees - 90) % 360)
        ports = []
        for gate in site.entrances:
            entry = gate.mode != "exit_only" and "enter" in gate.allowed_movements
            exit_ok = gate.mode != "entry_only" and "exit" in gate.allowed_movements
            if not entry and not exit_ok:
                continue
            quarter = (gate.heading_degrees - frame.angle) / 90
            if abs(quarter - round(quarter)) > 1e-7:
                raise ValueError("road graph requires mutually parallel or perpendicular gate headings")
            direction = round(quarter) % 4
            ports.append(Port(gate.id, frame.to_local(gate.center), direction % 2,
                              1 if direction < 2 else -1, entry, exit_ok))
        if not any(g.exit for g in ports):
            raise ValueError("road graph requires an exit-capable gate")
        vehicle = site.vehicle
        if vehicle is None:
            raise ValueError("road graph requires a design vehicle")
        radius = rear_axle_turning_radius(vehicle)
        overhangs = resolve_vehicle_overhangs(vehicle)
        if not radius.valid or not overhangs.valid or not radius.rear_axle_radius:
            raise ValueError("road graph requires resolved vehicle overhangs and turning radius")
        rear = radius.rear_axle_radius
        reach = max(vehicle.wheelbase + overhangs.front_overhang, overhangs.rear_overhang)
        lead = max(site.aisle_width / 2, rear + reach + vehicle.swept_path_margin + .05)
        roads = frame.local_geometry(site_usable_area(site, "aisle"))
        parking = frame.local_geometry(site_usable_area(site, "stall"))
        centers = set_precision(roads.buffer(-site.aisle_width / 2, quad_segs=16), EPS)
        return cls(frame, tuple(sorted(ports)), roads, parking, centers,
                   site.aisle_width, site.stall.length, site.stall.width, rear, lead,
                   round(2 * max(vehicle.swept_path_margin, 0.0) + .05, 9))


def band(axis: int, lo: float, hi: float, left: float, right: float) -> Polygon:
    return box(*point(axis, lo, left), *point(axis, hi, right))


def ranges(shape: BaseGeometry, axis: int, offset: float) -> list[Link]:
    """Continuous visible intervals along one grid line, including cuts by holes."""
    if shape.is_empty:
        return []
    lo, hi = shape.bounds[axis], shape.bounds[axis + 2]
    line = LineString([point(axis, lo - 1, offset), point(axis, hi + 1, offset)])
    result = []
    for piece in get_parts(line.intersection(shape)):
        if piece.length > EPS:
            a, b = piece.bounds[axis], piece.bounds[axis + 2]
            result.append(Link(axis, offset, a, b))
    # GEOS can split a visible line at each boundary contact, even
    # though it stays entirely inside the closed centerline domain.
    return list(merge(result))


def subtract(lo, hi, blocked):
    """Complement of projected exclusion intervals within [lo, hi]."""
    cursor = lo
    for a, b in sorted(blocked):
        if a >= hi:
            break
        if b <= cursor:
            continue
        if a - cursor > EPS:
            yield cursor, a
        cursor = max(cursor, b)
    if hi - cursor > EPS:
        yield cursor, hi


def projection(shape: BaseGeometry, axis: int):
    return [(p.bounds[axis], p.bounds[axis + 2]) for p in get_parts(shape) if p.area > EPS * EPS]


def crossing_windows(centers: BaseGeometry, axis: int, start: float, end: float):
    """Stations where a whole transverse connection can join two line offsets."""
    low, high = centers.bounds[1 - axis], centers.bounds[3 - axis]
    outside = band(axis, start, end, low, high).difference(centers)
    return list(subtract(low, high, projection(outside, 1 - axis)))
