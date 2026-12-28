"""Topology invariants have no dependency on a particular parking lot or generator."""
from dataclasses import replace
import itertools
import json
from pathlib import Path
import time

import pytest
from shapely import LineString, Polygon, box, union_all

from openparkcad.models import site_from_dict
from openparkcad.planning.graph.allocation import parallel_count, parking_runs
from openparkcad.planning.graph.compile import compile_network, restore_graph
from openparkcad.planning.graph.domain import Domain, crossing_windows, ranges
from openparkcad.planning.graph.edits import chords, detours, reductions
from openparkcad.planning.graph.routing import Router
from openparkcad.planning.graph.topology import Link, Port, RoadGraph, adjacency, node
from openparkcad.road_skeleton_geometry import derive_segment_polygon
from openparkcad.road_skeleton_validation import validate_skeleton

ROOT = Path(__file__).parents[1]
PORT = Port("south-gate", (0, 0), 1, 1, True, True)
RING = [Link(0, 10, -20, 20), Link(0, 44, -20, 20),
        Link(1, -20, 10, 44), Link(1, 20, 10, 44), Link(1, 0, 0, 10)]


def site():
    spec = json.loads((ROOT / "tests/fixtures/generation_quality/clipped_corner.json").read_bytes())
    spec["site"]["boundary"]["points"] = [[0, 0], [60, 0], [60, 56], [0, 56]]
    return site_from_dict(spec)


def test_normalization_nodes_every_crossing_and_reunites_split_straights():
    horizontal = Link(0, 4, -8, 8)
    vertical = Link(1, 2, 0, 10)
    edges = [horizontal, vertical, vertical, Link(0, 4, -5, 5)]
    atoms = node(edges)
    assert len(atoms) == 4
    assert len(adjacency(atoms)[2, 4]) == 4
    assert node(atoms) == atoms == node(reversed(edges))
    assert node([Link(0, 1, 0, 20), Link(0, 1, 20, 24)]) == (Link(0, 1, 0, 24),)


def test_visibility_is_continuous_along_contact_and_split_through_exclusion():
    space = box(0, 0, 40, 32).difference(box(10, 10, 30, 18))
    assert ranges(space, 0, 10) == [Link(0, 10, 0, 40)]
    assert ranges(space, 1, 30) == [Link(1, 30, 0, 32)]
    assert ranges(space, 0, 11) == [Link(0, 11, 0, 10), Link(0, 11, 30, 40)]
    assert ranges(space, 1, 29) == [Link(1, 29, 0, 10), Link(1, 29, 18, 32)]


def test_assignment_matches_exact_interval_subsets_at_each_aisle_cap():
    import random

    rng = random.Random(7189)
    for _ in range(10):
        weights = {Link(int(i == 7), 9 * i, lo, lo + rng.randint(1, 18)): rng.randint(1, 10)
                   for i in range(8) for lo in [rng.randint(1, 12)]}
        subsets = [subset for n in range(len(weights) + 1) for subset in itertools.combinations(weights, n)]
        for limit in (1, 2, 3):
            chosen = parking_runs(weights, limit)
            assert parallel_count(chosen) <= limit
            assert chosen == parking_runs(dict(reversed(list(weights.items()))), limit)
            assert sum(weights[r] for r in chosen) == max(
                sum(weights[r] for r in subset) for subset in subsets if parallel_count(subset) <= limit
            )
    # Simultaneous end and start are a continuation, not another aisle.
    assert parallel_count([Link(0, 0, 0, 10), Link(0, 12, 10, 20)]) == 1


def test_topology_changes_have_no_side_effect_and_deduplicate_reverse_edits():
    parent = RoadGraph.build(RING, [PORT])
    assert parent and parent.cycle_rank == 1
    chord = Link(0, 27, -20, 20)
    child = parent.edit(add=[chord])
    assert child.cycle_rank == 2 and len(child.links) == len(parent.links) + 3
    assert child.edit(remove=[chord]) == parent
    assert parent == RoadGraph.build(reversed(RING), [PORT])
    assert parent.edit(remove=[RING[-1]]) is None
    assert parent.edit(add=[Link(1, 10, 10, 23)]) is None
    assert parent.edit(add=[Link(1, 10, 10, 23)], trim=True) == parent
    assert parent.shifted(RING[-1], 6) is None
    moved = parent.shifted(RING[2], -14)
    assert moved and moved.cycle_rank == 1 and moved != parent
    assert parent.edit(add=[Link(0, 27, -20, 20), Link(1, -10, 10, 44)]).cycle_rank == 4
    with pytest.raises(ValueError, match="absent"):
        parent.edit(remove=[chord])


def test_ports_are_mandatory_and_directional():
    assert RoadGraph.build(RING, []) is None
    assert RoadGraph.build(RING, [replace(PORT, sign=-1)]) is None
    assert RoadGraph.build(RING, [replace(PORT, exit=False)]) is None
    assert RoadGraph.build(RING, [PORT, replace(PORT, id="other")]) is None
    assert RoadGraph.build(RING, [PORT, replace(PORT, id="other", position=(30, 40))], trim=True) is None
    with pytest.raises(ValueError):
        Link.between((0, 0), (1, 1))
    with pytest.raises(ValueError):
        Link(0, float("nan"), 2, 5)
    with pytest.raises(ValueError):
        Link(0, 1, 2, 2)


def test_split_and_coalesced_pavement_are_identical_inside_boundary():
    spec = site()
    domain = Domain.from_site(spec)
    graph = RoadGraph.build([*RING, Link(0, 27, -20, 20), Link(1, -10, 10, 44)], [PORT])
    deadline = time.perf_counter() + 5
    network = compile_network(spec, domain, graph, deadline)
    assert network and network.skeleton.family == "road_graph"
    assert not validate_skeleton(network.skeleton, site=spec)
    assert restore_graph(domain, network.record) == graph
    atom_area = union_all([derive_segment_polygon(edge) for edge in network.skeleton.segments])
    actual = union_all([Polygon(a.polygon) for a in network.aisles])
    assert atom_area.intersection(Polygon(spec.boundary)).symmetric_difference(actual).area < 1e-6
    for a, b in itertools.combinations(network.skeleton.segments, 2):
        if {a.start_node_id, a.end_node_id} & {b.start_node_id, b.end_node_id}:
            assert any(m.from_segment_id == a.id and m.to_segment_id == b.id
                       for m in network.skeleton.movements)
    assert sorted(e["id"] for e in network.record["edges"]) == sorted(
        e for group in network.record["runs"].values() for e in group)


def test_connecting_chords_and_removals_are_real_graph_operations():
    graph = RoadGraph.build(RING, [PORT])
    dom = Domain.from_site(site())
    deadline = time.perf_counter() + 5
    added = next(chords(dom, graph, deadline))
    assert added.graph.cycle_rank > graph.cycle_rank
    removed = list(reductions(added.graph, deadline))
    assert any(m.graph == graph for m in removed)
    assert all(m.graph.ports == graph.ports for m in removed)
    detoured = list(detours(Router(dom), graph, {}, deadline))
    assert detoured and all(m.graph != graph for m in detoured)


def test_visibility_routing_around_a_wall_and_across_a_blocked_gate():
    spec = site()
    spec = replace(spec, obstacles=[[(-0.0, 20), (39, 20), (39, 26), (0, 26)]], obstacle_specs=())
    domain = Domain.from_site(spec)
    path = Router(domain).path((0, 10), (0, 46), time.perf_counter() + 5)
    assert len(path) >= 3
    assert all(domain.centers.buffer(1e-6).covers(LineString(r.ends)) for r in path)
    assert all(hi <= 17 or lo >= 29 for lo, hi in crossing_windows(domain.centers, 0, -20, 20))
    blocked = replace(spec, obstacles=[[(0, 20), (60, 20), (60, 26), (0, 26)]])
    assert not Router(Domain.from_site(blocked)).path((0, 10), (0, 46), time.perf_counter() + 5)


def test_drive_regions_change_with_throats_bays_aisles_and_margins():
    from openparkcad.road_transitions import OccupancySet

    road = box(0, 0, 6, 25)
    scene = OccupancySet(box(-10, -10, 20, 30), road, Polygon(), {"bay": box(6, 3, 11, 5.5)},
                         {"road": road}, {"gate": box(0, -2, 6, 0)})
    allowed = scene.road_allowed()
    assert allowed is scene.road_allowed()
    scene.entrance_throats["gate"] = box(0, -4, 6, 0)
    assert scene.road_allowed().area > allowed.area
    first = scene.parking_allowed("bay", "road", margin=.3)
    assert first is scene.parking_allowed("bay", "road", margin=.3)
    assert scene.parking_allowed("bay", "road", margin=.7).area > first.area
    scene.stall_faces["bay"] = box(-5, 3, 0, 5.5)
    second = scene.parking_allowed("bay", "road", margin=.3)
    assert not second.equals(first)
    scene.aisle_polygons["road"] = box(0, 0, 6, 34)
    assert scene.parking_allowed("bay", "road", margin=.3).area > second.area
