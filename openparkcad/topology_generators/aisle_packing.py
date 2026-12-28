"""Bounded, entrance-relative packing of independent parking aisles.

Strip areas and module counts only rank proposals. No proposal bypasses the
ordinary skeleton, parking, road, lock or publication checks.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import replace
import math

from shapely import box, get_coordinates, get_parts
from shapely.affinity import affine_transform

from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.search_budget import RefinementDeadlineExceeded, check_refinement_deadline
from openparkcad.site_constraints import site_usable_area
from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules
from openparkcad.topology_generators.parallel_ladder import (
    LadderCandidate, _build_one, _candidate_axes, _minimum_entry_station,
    _prefilter_score, _primary_entrance,
)
from openparkcad.vehicle_kinematics import rear_axle_turning_radius

VERSION = "independent-aisle-packing-1"
_EPS = 1e-7


def prioritize_clearance(candidates):
    """Compare vehicle-spaced grids across seeds before dense-grid repair."""
    first, phases, dense = [], [], []
    seen = set()
    for candidate in candidates:
        source = candidate.skeleton.source
        if source.get("stall_gap_m", 0) <= 0:
            dense.append(candidate)
            continue
        parent = source.get("base_skeleton_id", candidate.skeleton.skeleton_id)
        (phases if parent in seen else first).append(candidate)
        seen.add(parent)
    return first + phases + dense


def _corridors(center_space, start, end):
    """Project every forbidden component across the requested longitudinal span."""
    _, low, _, high = center_space.bounds
    blocked = box(start, low, end, high).difference(center_space)
    cursor = low
    for lo, hi in sorted((p.bounds[1], p.bounds[3]) for p in get_parts(blocked) if p.area > 0):
        if lo > cursor + _EPS:
            yield cursor, lo
        cursor = max(cursor, hi)
    if high > cursor + _EPS:
        yield cursor, high


def _samples(intervals, pitch, reach, max_count, step):
    # Include edge-flush rows and their pitch translates. Interior samples
    # let rows move independently around obstacles between those events.
    points = set()
    for lo, hi in intervals:
        n = min(64, max(1, math.ceil((hi - lo) / step)))
        for i in range(n + 1):
            points.add(lo + (hi - lo) * i / n)
        for i in range(min(max_count, int((hi - lo) / pitch) + 1)):
            # Keep the outer stall edge just inside the usable boundary.
            # A mathematically flush row can flicker outside after rotation.
            for offset in (i * pitch, reach + 1e-5 + i * pitch):
                if offset <= hi - lo:
                    points.update((lo + offset, hi - offset))
        if lo <= 0 <= hi:
            points.add(0.0)
    return sorted({round(v, 8) for v in points})


def _best_rows(positions, values, pitch, limit):
    """Weighted interval scheduling with a cardinality cap and stable local ties."""
    previous = [bisect_right(positions, v - pitch + _EPS, 0, i) for i, v in enumerate(positions)]
    # Each prefix stores the best exact-k arrangement or None. Prefer larger
    # aggregate lateral clearance using the supplied secondary score.
    prefix = [(0, 0, ())] * (len(positions) + 1)
    for count in range(1, min(limit, len(positions)) + 1):
        current = [None]
        for i, v in enumerate(positions):
            best = current[-1]
            left = prefix[previous[i]]
            if left is not None:
                gain, clearance = values[i]
                include = (left[0] + gain, left[1] + clearance, left[2] + (v,))
                if best is None or include[:2] > best[:2]:
                    best = include
            current.append(best)
        if current[-1] is None:
            break
        if count >= 2:
            yield current[-1]
        prefix = current


def _axis_plans(site, usable, stalls, heading, config, pitch, deadline):
    gate = _primary_entrance(site)
    c, s = math.cos(math.radians(heading)), math.sin(math.radians(heading))
    x, y = gate.center
    matrix = [c, s, -s, c, -x * c - y * s, x * s - y * c]
    local = affine_transform(usable, matrix)
    parking = affine_transform(stalls, matrix)
    half = site.aisle_width / 2
    depth = site.stall.length
    space = local.buffer(-half)
    if space.is_empty:
        return
    near = _minimum_entry_station(site, local.bounds[0], site.aisle_width)
    far = local.bounds[2] - half
    radius = rear_axle_turning_radius(site.vehicle).rear_axle_radius
    reserve = max(half, 2 * (radius or 0))
    # A narrowing may cost a whole parking aisle. Compare full depth with
    # shorter runs before and after boundary / exclusion events.
    events = sorted({round(float(u), 7) for u, _ in get_coordinates(local)})
    starts = [near] + [u + half for u in events if u + half > near + _EPS][:3]
    ends = [far] + [u - half for u in reversed(events) if u - half < far - _EPS][:3]
    for start in starts:
        for end in ends:
            check_refinement_deadline(deadline)
            if end - start < max(2 * reserve + site.stall.width, 8.0):
                continue
            runs = list(_corridors(space, start + _EPS, end - _EPS))
            if not runs or runs[-1][1] - runs[0][0] < pitch - _EPS:
                continue
            positions = _samples(runs, pitch, depth, config.max_parallel_aisles, site.stall.width / 2)
            scores = []
            for v in positions:
                check_refinement_deadline(deadline)
                area = sum(parking.intersection(box(start + reserve, v + sign * half,
                                                    end - reserve, v + sign * (half + depth))).area
                           for sign in (-1, 1))
                clearance = max(min(v - lo, hi - v) for lo, hi in runs)
                scores.append((round(area, 5), round(min(clearance, depth), 5)))
            for gain, margin, centers in _best_rows(positions, scores, pitch, config.max_parallel_aisles):
                if gain > 0:
                    yield gain, margin, heading, start, end, centers


def refine_placements(site, generation, config, deadline):
    """Challenge the shortlist within its existing seed and evaluation caps."""
    report = {"version": VERSION, "status": "unchanged", "plans": 0, "built": 0,
              "eligible": 0, "retained": 0, "basis": "geometric_module_count_only"}
    try:
        return _refine(site, generation, config, deadline, report), report
    except RefinementDeadlineExceeded:
        report["status"] = "incomplete"
        return generation, report


def _refine(site, generation, config, deadline, report):
    check_refinement_deadline(deadline)
    roads = site_usable_area(site, "aisle")
    stalls = site_usable_area(site, "stall")
    if roads.is_empty or stalls.is_empty:
        return generation
    width, depth = site.aisle_width, site.stall.length
    gaps = config.spacing_search.inter_aisle_gaps_m
    gap = (next((g for g in gaps if g > 0), 0.0) if gaps is not None
           else round(2 * max(site.vehicle.swept_path_margin, 0.0) + .05, 9))
    pitch = width + 2 * depth + gap
    plans = []
    for _, heading in _candidate_axes(site, roads, config.dominant_axis_count):
        plans.extend(_axis_plans(site, roads, stalls, heading, config, pitch, deadline))
    report["plans"] = len(plans)
    if not plans:
        return generation

    def estimate(candidate):
        catalog = build_and_select_ladder_modules(site, candidate.skeleton, backend="greedy", deadline=deadline)
        return len(catalog.selected_stalls)

    original = generation.candidates
    high = max(map(estimate, original), default=0)
    report["incumbent_raw_stalls"] = high
    proposals = []
    seen = {candidate.skeleton.skeleton_id for candidate in original}
    for gain, margin, heading, start, end, centers in sorted(plans, reverse=True)[:2 * config.max_skeletons]:
        check_refinement_deadline(deadline)
        report["built"] += 1
        built = _build_one(site, roads, heading, len(centers), "both_ends", width, depth, pitch,
                           max(2 * site.stall.width, 8.0), entry_u=start, terminal_u=end,
                           lane_centers=centers)
        if built is None:
            continue
        skeleton, components = built
        if skeleton.skeleton_id in seen or validate_skeleton(skeleton, site=site):
            continue
        seen.add(skeleton.skeleton_id)
        report["eligible"] += 1
        candidate = LadderCandidate(skeleton, _prefilter_score(components), components,
                                    heading, len(centers), "both_ends")
        size = estimate(candidate)
        if size > high:
            proposals.append((size, candidate))
    if not proposals:
        return generation
    proposals.sort(key=lambda pair: -pair[0])
    # Never evict the leading incumbent. It may outperform raw capacity
    # estimates after occupied-neighbour and vehicle checks.
    free = config.max_skeletons - int(bool(original))
    added = [candidate for _, candidate in proposals[:free]]
    if not added:
        return generation
    retained = (original[:1] + added + original[1:])[:config.max_skeletons]
    report.update(status="expanded", retained=len(added), best_proposal_stalls=proposals[0][0])
    counts = dict(generation.counts)
    counts["generated"] += report["built"]
    counts["prefilter_passed"] += report["eligible"]
    counts["rejected_geometry"] += report["built"] - report["eligible"]
    counts["retained"] = len(retained)
    counts["omitted_by_cap"] += len(original) + len(proposals) - len(retained)
    counts["terminal_fallback_retained"] = sum("terminal_u" in c.skeleton.source for c in retained)
    counts["entry_station_retained"] = sum("entry_u" in c.skeleton.source for c in retained)
    return replace(generation, candidates=retained, counts=counts, failure_class=None,
                   truncated=generation.truncated or len(original) + len(proposals) > len(retained))
