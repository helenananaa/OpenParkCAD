"""A noded, undirected rectilinear road graph in a site-local metric frame.

Runs are maximal straight intervals. Links are atoms between *adjacent*
junctions. All edits are re-noded, so an intersection is never just a
drawing artifact. Neither identifiers nor insertion order decide adjacency.
"""
from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import pairwise
import math

from openparkcad.models import Point
from openparkcad.road_skeleton import stable_digest

FAMILY = "road_graph"
EPS = 1e-6


def snap(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("nonfinite road coordinate")
    return round(float(value), 6) or 0.0


def point(axis: int, t: float, offset: float) -> Point:
    return (t, offset) if axis == 0 else (offset, t)


@dataclass(frozen=True, order=True)
class Link:
    axis: int            # longitudinal coordinate: 0 = x, 1 = y
    offset: float        # coordinate on the transverse axis
    lo: float
    hi: float

    def __post_init__(self):
        if self.axis not in (0, 1):
            raise ValueError("unknown road axis")
        for key in ("lo", "hi", "offset"):
            object.__setattr__(self, key, snap(getattr(self, key)))
        if self.hi <= self.lo:
            raise ValueError("a road must have positive length")

    @classmethod
    def between(cls, a: Point, b: Point) -> Link:
        x, y = map(snap, a)
        u, v = map(snap, b)
        if x == u:
            return cls(1, x, min(y, v), max(y, v))
        if y == v:
            return cls(0, y, min(x, u), max(x, u))
        raise ValueError("road is not aligned to the local frame")

    @property
    def ends(self) -> tuple[Point, Point]:
        return point(self.axis, self.lo, self.offset), point(self.axis, self.hi, self.offset)

    @property
    def length(self) -> float:
        return self.hi - self.lo

    @property
    def key(self):
        return self.axis, self.offset, self.lo, self.hi

    @property
    def road_id(self) -> str:
        return "R-" + stable_digest(self.key)[:16]

    def contains(self, p: Point) -> bool:
        return p[1 - self.axis] == self.offset and self.lo <= p[self.axis] <= self.hi

    def covers(self, edge: Link) -> bool:
        return (edge.axis == self.axis and edge.offset == self.offset
                and self.lo <= edge.lo and edge.hi <= self.hi)


@dataclass(frozen=True, order=True)
class Port:
    id: str
    position: Point
    axis: int
    sign: int
    entry: bool
    exit: bool

    def __post_init__(self):
        if self.axis not in (0, 1) or self.sign not in (-1, 1) or not (self.entry or self.exit):
            raise ValueError("invalid port")
        object.__setattr__(self, "position", (snap(self.position[0]), snap(self.position[1])))

    def inward(self, distance: float) -> Point:
        return point(self.axis, snap(self.position[self.axis] + distance * self.sign),
                     self.position[1 - self.axis])


def merge(links: Iterable[Link]) -> tuple[Link, ...]:
    """Union touching collinear intervals, including overlaps and duplicates."""
    runs: list[Link] = []
    for edge in sorted(set(links)):
        if runs:
            prev = runs[-1]
            if prev.axis == edge.axis and prev.offset == edge.offset and edge.lo <= prev.hi:
                if edge.hi > prev.hi:
                    runs[-1] = Link(edge.axis, edge.offset, prev.lo, edge.hi)
                continue
        runs.append(edge)
    return tuple(runs)


def node(links: Iterable[Link], breaks: Iterable[Point] = ()) -> tuple[Link, ...]:
    runs = merge(links)
    extra = tuple(breaks)
    links_out = []
    by_axis = [[r for r in runs if r.axis == a] for a in (0, 1)]
    for r in runs:
        splits = {r.lo, r.hi}
        splits.update(t.offset for t in by_axis[1 - r.axis]
                      if r.lo < t.offset < r.hi and t.lo <= r.offset <= t.hi)
        splits.update(p[r.axis] for p in extra if r.contains(p))
        links_out.extend(Link(r.axis, r.offset, a, b) for a, b in pairwise(sorted(splits)))
    return tuple(links_out)


def adjacency(links: Iterable[Link]) -> dict[Point, set[Point]]:
    neighbors: dict[Point, set[Point]] = defaultdict(set)
    for edge in links:
        a, b = edge.ends
        neighbors[a].add(b)
        neighbors[b].add(a)
    return dict(neighbors)


def reachable(start: Point, neighbors: dict[Point, set[Point]]) -> set[Point]:
    found = set()
    stack = [start]
    while stack:
        p = stack.pop()
        if p in neighbors and p not in found:
            found.add(p)
            stack.extend(neighbors[p] - found)
    return found


def prune(links: Iterable[Link], ports: tuple[Port, ...]) -> tuple[Link, ...]:
    """Discard unserved tails and components. Never silently discard a required port."""
    pinned = {p.position for p in ports}
    atoms = node(links, pinned)
    neighbors = adjacency(atoms)
    leaves = deque(p for p, ns in neighbors.items() if len(ns) == 1 and p not in pinned)
    while leaves:
        p = leaves.popleft()
        for other in neighbors.pop(p, ()):
            neighbors[other].discard(p)
            if len(neighbors[other]) == 1 and other not in pinned:
                leaves.append(other)
    if ports:
        live = reachable(ports[0].position, neighbors)
        if not pinned.issubset(live):
            return ()
    else:
        live = set(neighbors)
    return node((e for e in atoms if all(p in live for p in e.ends)), pinned)


@dataclass(frozen=True)
class RoadGraph:
    links: tuple[Link, ...]
    ports: tuple[Port, ...]

    @classmethod
    def build(cls, links: Iterable[Link], ports: Iterable[Port], *, trim=False) -> RoadGraph | None:
        """Normalize a proposal. Fail closed on ambiguous gates or disconnected roads."""
        gates = tuple(sorted(ports))
        if not any(p.entry for p in gates) or not any(p.exit for p in gates):
            return None
        pinned = {p.position for p in gates}
        if len(pinned) != len(gates) or len({p.id for p in gates}) != len(gates):
            return None
        edges = prune(links, gates) if trim else node(links, pinned)
        if not edges:
            return None
        neighbors = adjacency(edges)
        if len(reachable(gates[0].position, neighbors)) != len(neighbors):
            return None
        if {p for p, ns in neighbors.items() if len(ns) == 1} != pinned:
            return None
        for gate in gates:
            other = next(iter(neighbors[gate.position]))
            if ((other[gate.axis] - gate.position[gate.axis]) * gate.sign <= 0
                    or other[1 - gate.axis] != gate.position[1 - gate.axis]):
                return None
        # ParkingAisle has a single port reference. Split a through run at a
        # real junction or one straight node so both ports are represented.
        breaks = set(pinned)
        for line in merge(edges):
            a, b = line.ends
            if a in pinned and b in pinned and line in edges:
                mid = point(line.axis, snap((line.lo + line.hi) / 2), line.offset)
                if mid in line.ends:
                    return None
                breaks.add(mid)
        if len(breaks) > len(pinned):
            edges = node(edges, breaks)
        return cls(edges, gates)

    @property
    def runs(self) -> tuple[Link, ...]:
        pinned = {p.position for p in self.ports}
        result = []
        for line in merge(self.links):
            if all(p in pinned for p in line.ends):
                cuts = [e.hi for e in self.links if line.covers(e) and e.hi < line.hi]
                mid = min(cuts, key=lambda x: abs(2 * x - line.lo - line.hi))
                result.extend((Link(line.axis, line.offset, line.lo, mid),
                               Link(line.axis, line.offset, mid, line.hi)))
            else:
                result.append(line)
        return tuple(result)

    @property
    def cycle_rank(self) -> int:
        return len(self.links) - len(adjacency(self.links)) + 1

    def edit(self, *, remove: Iterable[Link] = (), add: Iterable[Link] = (),
             trim: bool = False) -> RoadGraph | None:
        """Apply a transaction to atomic edges, then rebuild *all* junctions."""
        removed = set(remove)
        if not removed.issubset(self.links):
            raise ValueError("edit references absent links")
        return self.build([*(e for e in self.links if e not in removed), *add], self.ports, trim=trim)

    def shifted(self, run: Link, offset: float) -> RoadGraph | None:
        """Move a straight run. Extend incident end links, keep through links fixed."""
        offset = snap(offset)
        if run not in self.runs or offset == run.offset or any(run.contains(p.position) for p in self.ports):
            return None
        updated = []
        for other in self.runs:
            if other == run:
                updated.append(Link(run.axis, offset, run.lo, run.hi))
            elif other.axis == run.axis:
                updated.append(other)
            elif any(run.contains(p) for p in other.ends):
                lo = offset if other.lo == run.offset else other.lo
                hi = offset if other.hi == run.offset else other.hi
                if lo >= hi:
                    return None
                updated.append(Link(other.axis, other.offset, lo, hi))
            else:
                updated.append(other)
        return self.build(updated, self.ports)
