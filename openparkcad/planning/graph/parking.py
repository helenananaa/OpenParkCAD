"""Demand on the curbs of a road graph. Parking is independent of link names."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import floor
from typing import Any

from shapely import Polygon, STRtree

from openparkcad.layout_locks import _polygon_mismatch, _stall_group_members, generation_locks_from_site
from openparkcad.models import ParkingStall, SiteSpec
from openparkcad.parking_selection import select_stalls
from openparkcad.road_network_config import RoadNetworkConfig
from openparkcad.road_skeleton import stable_digest
from openparkcad.search_budget import RefinementDeadlineExceeded, check_refinement_deadline

from .allocation import parking_runs
from .compile import Network
from .domain import Domain, band, projection, subtract
from .topology import EPS, Link, RoadGraph, point, snap


@dataclass(frozen=True)
class Curb:
    run: Link
    sign: int             # +1 increases the transverse coordinate
    lo: float
    hi: float

    @property
    def side(self) -> str:
        return "left" if (self.run.axis == 0) == (self.sign > 0) else "right"

    def count(self, width, gap):
        return max(0, floor((self.hi - self.lo + gap + EPS) / (width + gap)))

    def starts(self, width: float, gap: float, phase: float):
        count = self.count(width, gap)
        slack = max(0.0, self.hi - self.lo - count * width - (count - 1) * gap)
        first = self.lo + phase * slack
        for i in range(count):
            yield first + i * (width + gap)


@dataclass(frozen=True)
class Packing:
    gap: float
    alignment: float      # fraction of unused length left before the first bay
    overrides: tuple[tuple[str, str, float], ...] = ()

    def phase(self, run_id, side):
        return next((v for r, s, v in self.overrides if r == run_id and s == side), self.alignment)

    @property
    def key(self):
        return self.gap, self.alignment, self.overrides


def packings(domain: Domain, config: RoadNetworkConfig) -> tuple[Packing, ...]:
    search = config.spacing_search
    gaps = search.stall_gaps_m
    if gaps is None:
        gaps = (0.0, domain.default_gap)
    gaps = sorted(gaps, key=lambda g: (abs(g - domain.default_gap), -g))
    phases = sorted(search.stall_start_phases, key=lambda value: (abs(value - .5), value))
    return tuple(Packing(g, p) for g in gaps for p in phases)[:search.max_variants]


class Curbs:
    """Memoize side-strip projections only within one immutable site."""

    def __init__(self, domain: Domain):
        self.domain = domain
        self._blocked: dict[tuple[Link, int], list[tuple[float, float]]] = {}

    def _exclusions(self, r, sign):
        key = (r, sign)
        if key not in self._blocked:
            start = r.offset + sign * self.domain.half
            strip = band(r.axis, r.lo, r.hi, start, start + sign * self.domain.depth)
            self._blocked[key] = projection(strip.difference(self.domain.parking), r.axis)
        return self._blocked[key]

    def intervals(self, graph: RoadGraph) -> tuple[Curb, ...]:
        d = self.domain
        # Start with the physical pavement width. A uniform turn-radius
        # setback discards viable bays on the outside of a bend as well as
        # on a through curb. Both approaches and their sweeps decide access.
        reserve = d.half
        result = []
        runs = graph.runs
        for run in runs:
            # A straight continuation can be split solely to retain two
            # distinct gate identities. It does not create a turning end.
            low, high = run.lo + reserve, run.hi - reserve
            for other in runs:
                if run.axis == other.axis and run.offset == other.offset:
                    if other.hi == run.lo:
                        low = run.lo + d.default_gap / 2
                    if other.lo == run.hi:
                        high = run.hi - d.default_gap / 2
            if high - low < d.bay - EPS:
                continue
            for sign in (-1, 1):
                blocked = list(self._exclusions(run, sign))
                near = run.offset + sign * d.half
                far = near + sign * d.depth
                for other in runs:
                    if other == run:
                        continue
                    if other.axis == run.axis:
                        dist = sign * (other.offset - run.offset)
                        if EPS < dist < d.width + d.depth - EPS:
                            blocked.append((other.lo - d.half, other.hi + d.half))
                    else:
                        if other.lo >= max(near, far) + d.half - EPS:
                            continue
                        if other.hi <= min(near, far) - d.half + EPS:
                            continue
                        # A T blocks the curb it actually joins. Its opposite
                        # curb can still serve bays, subject to the motion test.
                        blocked.append((other.offset - reserve, other.offset + reserve))
                for lo, hi in subtract(low, high, blocked):
                    if hi - lo >= d.bay - EPS:
                        result.append(Curb(run, sign, lo, hi))
        return tuple(result)

    def assign(self, graph: RoadGraph, gap: float, limit: int) -> tuple[Curb, ...]:
        intervals = self.intervals(graph)
        weights = Counter()
        for curb in intervals:
            weights[curb.run] += curb.count(self.domain.bay, gap)
        selected = parking_runs(weights, limit)
        return tuple(c for c in intervals if c.run in selected)

    def potential(self, graph: RoadGraph, gap: float, limit: int, phase: float = .5) -> int:
        """Count compatible local rectangles without CAD or motion simulation.

        Intersecting perpendicular parking rows often claim the same corner.
        The buffer at the back of each rectangle estimates competing parked
        footprints. Only the full catalog and occupied sweeps decide feasibility.
        """
        intervals = self.assign(graph, gap, limit)
        d = self.domain
        boxes = []
        for c in intervals:
            front = c.run.offset + c.sign * d.half
            back = front + c.sign * (d.depth + d.default_gap / 2)
            a, b = sorted((front, back))
            for start in c.starts(d.bay, gap, phase):
                boxes.append((*point(c.run.axis, start, a), *point(c.run.axis, start + d.bay, b)))
        boxes.sort()
        active = []
        conflicts = [set() for _ in boxes]
        for i, (x, y, _, top) in enumerate(boxes):
            active = [j for j in active if boxes[j][2] > x + EPS]
            for j in active:
                if boxes[j][3] > y + EPS and boxes[j][1] < top - EPS:
                    conflicts[i].add(j)
                    conflicts[j].add(i)
            active.append(i)
        selected = set()
        for i in sorted(range(len(boxes)), key=lambda k: len(conflicts[k])):
            if selected.isdisjoint(conflicts[i]):
                selected.add(i)
        return len(selected)


@dataclass
class Catalog:
    modules: list[ParkingStall]
    conflicts: set[tuple[str, str]]
    selected_stalls: list[ParkingStall]
    requested_backend: str
    actual_backend: str
    provenance: dict[str, Any]

    @property
    def selected_ids(self):
        return [stall.id for stall in self.selected_stalls]


def _bay(site: SiteSpec, d: Domain, curb: Curb, start: float) -> ParkingStall:
    r = curb.run
    near = r.offset + curb.sign * d.half
    far = near + curb.sign * d.depth
    # Use a right-handed local frame for both road orientations.
    sign = 1 if r.axis == 0 else -1
    lo, hi = sorted((near, far), key=lambda x: x * sign)
    coords = [(start + d.bay, lo), (start + d.bay, hi), (start, hi), (start, lo)]
    polygon = [d.frame.to_world(point(r.axis, t, o)) for t, o in coords]
    key = stable_digest((r.key, curb.sign, snap(start), site.stall.id, d.bay, d.depth))[:18]
    return ParkingStall(id="B-" + key, polygon=polygon, angle_degrees=(d.frame.angle + 90 * r.axis) % 360,
                        served_by_aisle_id=r.road_id, aisle_side=curb.side, stall_type_id=site.stall.id)


def catalog_for(site: SiteSpec, domain: Domain, network: Network, intervals: tuple[Curb, ...],
                packing: Packing, backend: str, deadline: float) -> Catalog:
    """Combine independently placed curbs with exact inter-road conflict checks."""
    bays = []
    polys = []
    pavement = [Polygon(a.polygon) for a in network.aisles]
    roads = STRtree(pavement)
    for curb in intervals:
        check_refinement_deadline(deadline)
        phase = packing.phase(curb.run.road_id, curb.side)
        for start in curb.starts(domain.bay, packing.gap, phase):
            bay = _bay(site, domain, curb, start)
            poly = Polygon(bay.polygon)
            if any(poly.intersection(pavement[i]).area > EPS for i in roads.query(poly)):
                continue
            bays.append(bay)
            polys.append(poly)
    conflicts = set()
    tree = STRtree(polys)
    for i, poly in enumerate(polys):
        check_refinement_deadline(deadline)
        for j in tree.query(poly):
            if j > i and poly.intersection(polys[j]).area > EPS:
                conflicts.add((bays[i].id, bays[j].id))
    pinned = {bay.id for lock in generation_locks_from_site(site) if lock.kind == "stall_group"
              for member in _stall_group_members(lock) for bay in bays
              if not _polygon_mismatch(member.geometry, bay.polygon)}
    ids = [b.id for b in bays]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate graph bay identifier")
    chosen, meta = select_stalls(ids, conflicts, pinned, backend, deadline)
    if meta["status"] == "incomplete":
        raise RefinementDeadlineExceeded("refinement_time_limit")
    check_refinement_deadline(deadline)
    return Catalog(bays, conflicts, [b for b in bays if b.id in chosen], backend, meta["actual"],
                   {"selector": {**meta, "scope": "fixed_road_graph"}})
