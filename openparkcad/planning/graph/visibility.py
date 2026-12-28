"""Site-specific road supply and subgraph construction on orthogonal visibility lines.

A station contributes every unobstructed span, not a mandatory through aisle.
The two axes compete for space. A gate ray, obstacle, or crossing can terminate
any span. Components with no street access and non-port leaves are pruned.
"""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise, product
import math

from shapely import get_coordinates
from shapely.geometry import LineString

from openparkcad.road_network_config import RoadNetworkConfig
from openparkcad.search_budget import check_refinement_deadline

from .domain import Domain, band, crossing_windows, ranges
from .topology import EPS, Link, Port, RoadGraph, merge, point, snap


@dataclass(frozen=True)
class Track:
    offset: float
    spans: tuple[Link, ...]
    potential: float


def _events(values, limit):
    values = sorted(set(values))
    if len(values) <= limit:
        return values
    return [values[round(i * (len(values) - 1) / (limit - 1))] for i in range(limit)]


def _stations(domain: Domain, axis: int, pitch: float, limit: int):
    """Sample boundary, obstacle, gate and repeated double-loaded pitch events."""
    lo, hi = domain.centers.bounds[1 - axis], domain.centers.bounds[3 - axis]
    count = min(limit, int((hi - lo) / pitch) + 1)
    marks = set()
    if count:
        for i in range(count):
            for d in (i * pitch, domain.depth + i * pitch):
                marks.update((lo + d, hi - d))
        for k in {count, count - 1}:
            for i in range(k):
                marks.add((lo + hi) / 2 + (i - (k - 1) / 2) * pitch)
    gates = set()
    for p in domain.ports:
        origin = domain.dock(p)[1 - axis]
        gates.add(origin)
        for i in range(1, count):
            marks.update((origin - pitch * i, origin + pitch * i))
    for v in _events((snap(p[1 - axis]) for p in get_coordinates(domain.roads)), 16):
        for sign in (-1, 1):
            marks.update((v + sign * domain.half, v + sign * (domain.half + domain.depth)))
    # Regular interior samples cover wide intervals with no boundary events.
    steps = max(1, min(64, math.ceil((hi - lo) / (domain.bay / 2))))
    marks.update(lo + (hi - lo) * i / steps for i in range(steps + 1))
    return sorted({snap(v) for v in marks | gates if lo - EPS <= v <= hi + EPS})


def _gate_clear(domain, road):
    # Do not lay another centerline inside the gate throat. It can coincide
    # exactly, in which case the portal and the continuing road are merged.
    for port in domain.ports:
        entry = Link.between(port.position, domain.dock(port))
        if road.axis == port.axis:
            if (0 < abs(port.position[1 - road.axis] - road.offset) < domain.width - EPS
                    and max(entry.lo, road.lo) <= min(entry.hi, road.hi) + domain.half):
                return False
        elif road.lo <= entry.offset <= road.hi:
            if (road.offset - port.position[port.axis]) * port.sign < domain.lead - EPS:
                return False
    return True


def tracks(domain: Domain, axis: int, pitch: float, limit: int, deadline: float) -> list[Track]:
    options = []
    for offset in _stations(domain, axis, pitch, limit):
        check_refinement_deadline(deadline)
        spans = tuple(r for r in ranges(domain.centers, axis, offset)
                      if r.length >= domain.width and _gate_clear(domain, r))
        value = 0.0
        for run in spans:
            for side in [-1, 1]:
                near = run.offset + side * domain.half
                strip = band(axis, run.lo, run.hi, near, near + side * domain.depth)
                value += domain.parking.intersection(strip).area
        if value > 0:
            options.append(Track(offset, spans, round(value, 5)))
    return options


def _pack(options, pitch, limit, reverse):
    """Best projected strip area for each cardinality, independent of connectivity."""
    order = -1 if reverse else 1
    choices = options[::order]
    xs = [order * t.offset for t in choices]
    before = [bisect_right(xs, x - pitch + EPS, 0, i) for i, x in enumerate(xs)]
    prev = [(0.0, ())] * (len(xs) + 1)
    for _ in range(min(len(xs), limit)):
        prefix = [None]
        for i, track in enumerate(choices):
            best, take = prefix[-1], prev[before[i]]
            if take is not None:
                gain = take[0] + track.potential
                if best is None or gain > best[0] + EPS:
                    best = gain, take[1] + (track,)
            prefix.append(best)
        prev = prefix
        if not prev[-1]:
            return
        yield prev[-1][0], tuple(sorted(prev[-1][1], key=lambda t: t.offset))


def _packs(domain, axis, config, deadline):
    # A single permitted parking aisle may still require a second road
    # for return traffic. Parking activation is budgeted separately.
    limit = max(2, config.max_parallel_aisles)
    gaps = config.spacing_search.inter_aisle_gaps_m
    gaps = (domain.default_gap, 0.0) if gaps is None else tuple(reversed(gaps))
    seen = {}
    for gap in gaps:
        pitch = domain.width + 2 * domain.depth + gap
        options = tracks(domain, axis, pitch, limit, deadline)
        for reverse in (False, True):
            for score, pack in _pack(options, pitch, limit, reverse):
                key = tuple(t.offset for t in pack)
                seen.setdefault(key, (score, pack))
    return sorted(seen.values(), key=lambda item: -item[0])


def _port_connection(domain: Domain, port: Port, runs: tuple[Link, ...]) -> list[Link] | None:
    """Shortest visible lead or one-bend connection to any road, with a tangent."""
    gate = port.position
    dock = domain.dock(port)
    choices = []
    for r in runs:
        if r.axis != port.axis and r.lo <= gate[r.axis] <= r.hi:
            length = (r.offset - gate[port.axis]) * port.sign
            if length >= domain.lead - EPS:
                choices.append((length, (Link.between(gate, point(port.axis, r.offset, gate[r.axis])),)))
        if r.axis == port.axis and r.lo <= dock[r.axis] <= r.hi:
            gap = abs(r.offset - dock[1 - r.axis])
            if gap <= EPS:
                choices.append((domain.lead, (Link.between(gate, dock),)))
            elif gap >= domain.width - EPS:
                target = point(port.axis, dock[port.axis], r.offset)
                choices.append((domain.lead + gap, (Link.between(gate, dock), Link.between(dock, target))))
    center_space = domain.centers.buffer(2 * EPS)
    for _, path in sorted(choices):
        target = max(path[0].ends, key=lambda p: abs(p[port.axis] - gate[port.axis]))
        if target != dock and not center_space.covers(LineString([dock, target])):
            continue
        if any(not center_space.covers(LineString(edge.ends)) for edge in path[1:]):
            continue
        return list(path)
    return None


def attach_ports(domain: Domain, spans: list[Link]) -> RoadGraph | None:
    runs = merge(spans)
    links = list(runs)
    for port in domain.ports:
        route = _port_connection(domain, port, runs)
        if not route:
            return None
        links.extend(route)
    return RoadGraph.build(links, domain.ports, trim=True)


def _transverse(domain, axis, pack, inset, deadline):
    """All visible neighbor connections at the limits of each free interval.

    The selected stations are local to the visible spans. They may stop,
    branch or change level at any intermediate road.
    """
    cuts = set()
    for a, b in pairwise(pack):
        check_refinement_deadline(deadline)
        for low, high in crossing_windows(domain.centers, 1 - axis, a.offset, b.offset):
            # Inward gate tangents are protected before crossing each ray.
            for p in domain.ports:
                if p.axis != axis:
                    continue
                lead = domain.dock(p)[axis]
                if p.sign == 1 and low < lead and high >= p.position[axis]:
                    low = max(low, lead)
                if p.sign == -1 and high > lead and low <= p.position[axis]:
                    high = min(high, lead)
            if high < low:
                continue
            far = high - inset if high - low >= inset + domain.width else high
            cuts.update((snap(low), snap(far)))
    # Collapse nearby parallel connectors, avoiding overlapping paving.
    selected = []
    for value in sorted(cuts):
        if not selected or value - selected[-1] >= domain.width - EPS:
            selected.append(value)
    for cut in selected:
        yield from (line for line in ranges(domain.centers, 1 - axis, cut)
                    if _gate_clear(domain, line))


def arrangements(domain: Domain, config: RoadNetworkConfig, deadline: float) -> Iterator[RoadGraph]:
    """Build supply graphs, then keep only their connected, leaf-free core."""
    if domain.centers.is_empty or domain.parking.is_empty:
        return
    packs = [_packs(domain, a, config, deadline) for a in (0, 1)]
    offered = set()
    # Rank station sets by strip potential, keeping both orientations alive.
    for rank in range(min(max(map(len, packs)), max(4, 2 * config.max_skeletons))):
        for axis in (1, 0):
            if rank >= len(packs[axis]):
                continue
            _, pack = packs[axis][rank]
            strokes = [edge for track in pack for edge in track.spans]
            for setback in (0.0, domain.depth):
                check_refinement_deadline(deadline)
                spans = strokes + list(_transverse(domain, axis, pack, setback, deadline))
                graph = attach_ports(domain, spans)
                if graph and graph not in offered:
                    offered.add(graph)
                    yield graph
    # Free intersections of independent x/y supplies are another source of
    # networks. No crossing, link, or number of cycles is prescribed.
    for horizontal, vertical in product(packs[0][:3], packs[1][:3]):
        check_refinement_deadline(deadline)
        spans = [edge for track in horizontal[1] + vertical[1] for edge in track.spans]
        graph = attach_ports(domain, spans)
        if graph and graph not in offered:
            offered.add(graph)
            yield graph
