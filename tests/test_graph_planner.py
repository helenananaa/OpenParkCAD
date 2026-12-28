"""End-to-end graph search, independent from the fixed-template implementations."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import time

import pytest
from jsonschema import Draft202012Validator
from shapely import Polygon, union_all
from shapely.affinity import affine_transform

from openparkcad import cli, generator, road_network_search
from openparkcad.models import site_from_dict
from openparkcad.planning.graph.search import GraphSpace
from openparkcad.project_model import load_project, save_project
from openparkcad.project_service import ProjectService
from openparkcad.publication import official_layout_valid
from openparkcad.review_bundle import build_review_bundle
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.topology_generators import parallel_ladder
from tests.test_ladder_rotation import _transform_site

ROOT = Path(__file__).parents[1]


def raw_site(name="clipped_corner", **parameters):
    data = json.loads((ROOT / f"tests/fixtures/generation_quality/{name}.json").read_bytes())
    data["optimization"]["road_network"].update(families=["road_graph"], **parameters)
    return data


def small():
    spec = raw_site(max_full_evaluations=1, max_skeletons=2)
    spec["site"]["boundary"]["points"] = [[0, 0], [42, 0], [42, 40], [0, 40]]
    spec["entrances"][0]["center"] = [21, 0]
    return spec


def test_json_schema_and_parser_explicit_graph_dispatch():
    schema = Draft202012Validator(json.loads((ROOT / "schema/openparkcad-input.schema.json").read_bytes()))
    raw = small()
    schema.validate(raw)
    implicit = deepcopy(raw)
    network = implicit["optimization"]["road_network"]
    del network["families"]
    schema.validate(implicit)
    assert parse_road_network_mapping(network).families == ("road_graph",)
    assert parse_road_network_mapping(network).graph_feedback
    network["graph_feedback"] = False
    schema.validate(implicit)
    assert not parse_road_network_mapping(network).graph_feedback
    for overrides in ({"families": ["road_graph", "parallel_ladder"]},
                      {"graph_feedback": "true"}, {"families": ["legacy"], "graph_feedback": False}):
        invalid = deepcopy(raw)
        invalid["optimization"]["road_network"].update(overrides)
        assert list(schema.iter_errors(invalid))
        with pytest.raises(ValueError):
            site_from_dict(invalid)


def forbid_templates(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("graph search called a fixed-template routine")

    for module, names in [
        (generator, ("generate_layout_legacy", "stream_phase1_candidates")),
        (parallel_ladder, ("generate_parallel_ladder_skeletons", "_build_one", "_build_side_wing_loops")),
        (road_network_search, ("generate_parallel_ladder_skeletons", "build_and_select_ladder_modules",
                               "layout_from_skeleton")),
    ]:
        for name in names:
            monkeypatch.setattr(module, name, forbidden, raising=False)


@pytest.fixture(scope="module")
def verified():
    with pytest.MonkeyPatch.context() as guard:
        forbid_templates(guard)
        raw = small()
        del raw["optimization"]["road_network"]["families"]
        result = generator.generate_layout(site_from_dict(raw))
    assert official_layout_valid(result)
    return result


def test_graph_solution_has_real_edges_movements_stalls_and_journeys(verified):
    result = verified
    report = result.layout_search["road_network_search"]
    assert result.generation_mode == "road_graph"
    assert report["graph_search"]["feedback"] is True
    assert report["counts"]["attempted_evaluations"] == 1
    mapping = report["official_mapping"]
    record = result.site.metadata["road_graph"]
    assert mapping["road_graph"] == record and mapping["family"] == "road_graph"
    assert record["cycle_rank"] == len(record["edges"]) - len(record["nodes"]) + 1
    assert record["cycle_rank"] > 0
    assert {"enter", "exit", "left", "right"} <= {m["kind"] for m in record["movements"]}
    assert {e["width"] for e in record["edges"]} == {result.site.aisle_width}
    ids = {e["id"] for e in record["edges"]}
    assert all(obj["source_segment_id"] in ids for obj in mapping["objects"].values())
    stall_shapes = [Polygon(stall.polygon) for stall in result.stalls]
    assert sum(s.area for s in stall_shapes) == pytest.approx(union_all(stall_shapes).area)
    assert union_all(stall_shapes).intersection(union_all([Polygon(a.polygon) for a in result.aisles])).area < 1e-6
    bundle = build_review_bundle(result)
    assert bundle["candidates"][0]["road_graph"] == record
    assert len(bundle["journeys"]) == len(result.stalls) > 0
    assert all(j["status"] == "passed" and j["trajectory"] for j in bundle["journeys"])


def test_space_use_counts_junctions_once_and_maps_the_remainder(verified):
    stats = verified.layout_search["road_network_search"]["space_use"]
    expected = Polygon(verified.site.boundary)
    paved = union_all([Polygon(a.polygon) for a in verified.aisles])
    parked = union_all([Polygon(s.polygon) for s in verified.stalls])
    assert stats["all_pavement_m2"] == pytest.approx(paved.area)
    assert stats["stalls_m2"] == pytest.approx(parked.area)
    assert sum(stats[k] for k in ("excluded_from_parking_m2", "pavement_in_permitted_area_m2",
                                  "stalls_m2", "unassigned_m2")) == pytest.approx(expected.area)
    free = union_all([Polygon(p["rings"][0], p["rings"][1:]) for p in stats["unassigned"]])
    assert free.symmetric_difference(expected.difference(parked.union(paved))).area < .005
    assert not stats["unassigned_is_additional_capacity"]


def test_translated_rotated_site_preserves_the_verified_rectangle(verified):
    source = site_from_dict(small())
    rotated, inverse = _transform_site(source, 73, offset=(441781.713, -555012.148))
    result = generator.generate_layout(rotated)
    assert official_layout_valid(result)
    expected = {s.id: Polygon(s.polygon) for s in verified.stalls}
    assert {s.id for s in result.stalls} == set(expected)
    for stall in result.stalls:
        recovered = affine_transform(Polygon(stall.polygon), inverse)
        assert expected[stall.id].hausdorff_distance(recovered) < 1e-6
    assert result.road_traversal_validation["stall_coverage"] == len(expected)


def test_stale_graph_or_partial_journey_rejected_even_if_summary_passed(verified):
    broken = deepcopy(verified.site.metadata)
    broken["road_graph"]["edges"].pop()
    site = replace(verified.site, metadata=broken)
    assert not official_layout_valid(replace(verified, site=site))
    evidence = deepcopy(verified.road_traversal_validation)
    evidence["journeys"][-1] = evidence["journeys"][0]
    assert not official_layout_valid(replace(verified, road_traversal_validation=evidence))
    evidence = deepcopy(verified.road_traversal_validation)
    evidence["journeys"][0]["details"].pop("trajectory")
    assert not official_layout_valid(replace(verified, road_traversal_validation=evidence))
    changed = replace(verified.site, constraints={**verified.site.constraints, "road_traversal": {"enabled": False}})
    assert not official_layout_valid(replace(verified, site=changed, road_traversal_validation={}))


def test_parking_side_and_both_reverse_limits_are_bound_to_the_evidence(verified):
    policy = verified.road_traversal_validation["parking_approaches"]
    assert policy["centerline_crossing"] == "forbidden"
    evidence = deepcopy(verified.road_traversal_validation)
    trip = evidence["journeys"][0]
    bay = next(s for s in verified.stalls if s.id == trip["stall_id"])
    road = next(a for a in verified.aisles if a.id == bay.served_by_aisle_id)
    # Reflect the target across the road center. A stale 'passed'
    # summary must not certify the altered parking motion.
    center = Polygon(road.polygon).centroid
    target = Polygon(bay.polygon).centroid
    position = next(p for p in trip["details"]["trajectory"] if p["region"] == "parking")
    position.update(x=2 * center.x - target.x, y=2 * center.y - target.y)
    assert not official_layout_valid(replace(verified, road_traversal_validation=evidence))
    settings = deepcopy(verified.site.constraints)
    settings["maneuvering"]["max_reverse_distance"] = 1
    constrained = replace(verified, site=replace(verified.site, constraints=settings))
    assert not official_layout_valid(constrained)
    from openparkcad.road_transitions import build_occupancy
    from openparkcad.road_traversal_models import parse_traversal_policy
    from openparkcad.parking_motion_adapter import parking_motion_for_stall

    vehicle_limited = replace(verified, site=replace(
        verified.site, vehicle=replace(verified.site.vehicle, max_reverse_distance=1)))
    for model, reason in ((constrained, "parking_reverse_distance_exceeded"),
                          (vehicle_limited, "maximum_reverse_distance_exceeded")):
        motion = parking_motion_for_stall(model, bay, build_occupancy(model), parse_traversal_policy(model.site),
                                          model.site.vehicle)
        assert not motion.valid and motion.reason == reason
    changed = replace(verified.site, aisle_classes=tuple(
        replace(c, centerline_crossing="allowed") for c in verified.site.aisle_classes))
    assert not official_layout_valid(replace(verified, site=changed))


def test_reachable_contacts_match_complete_enumeration_for_either_approach(verified):
    """Compare independent road legs per approach, never OR the legs separately."""
    from openparkcad import road_traversal as routing
    from openparkcad.parking_motion_adapter import parking_motion_for_stall, check_parking_approach
    from openparkcad.road_transitions import build_occupancy
    from openparkcad.road_traversal_models import parse_traversal_policy

    occupancy = build_occupancy(verified)
    policy = parse_traversal_policy(verified.site)
    vehicle = verified.site.vehicle
    variants = {}
    motions = {s.id: parking_motion_for_stall(verified, s, occupancy, policy, vehicle, alternatives=variants)
               for s in verified.stalls}
    opposite = {s.id: check_parking_approach(verified, s, occupancy, policy, vehicle, variants[s.id])
                for s in verified.stalls if s.id in variants}
    assert opposite
    memo = routing._ConnectionMemo(occupancy, vehicle, policy)

    def build(parking):
        return routing._build_pose_graph(verified, occupancy, policy, vehicle, parking, None, connection_memo=memo)

    def both(graph):
        return set(routing._pose_graph_reachability(graph)["stall_ids_with_both_road_legs"])

    expected = both(build(motions)) | both(build(opposite))
    actual = build({})
    retried, attempts = routing._attach_graph_parking(actual, verified, occupancy, policy, motions, variants, None)
    assert both(actual) == expected == {s.id for s in verified.stalls}
    assert attempts and retried.issubset(variants)
    evidence = verified.road_traversal_validation
    assert all(j["details"]["parking_approach"] == motions[j["stall_id"]].details["template_variant"]
               for j in evidence["journeys"])
    assert set(evidence["parking_approaches"]["second_direction_passed"]) <= retried


def test_cli_profile_overrides_old_input_without_fallback(monkeypatch, tmp_path):
    forbid_templates(monkeypatch)
    data = small()
    data["optimization"]["road_network"]["families"] = ["legacy", "parallel_ladder"]
    data["constraints"].pop("road_traversal")
    path = tmp_path / "site.json"
    path.write_text(json.dumps(data))
    args = ["solve", str(path), "--joint-search", "--compact-report", "--out", str(tmp_path / "plan.dxf"),
            "--report", str(tmp_path / "report.json"), "--preview", str(tmp_path / "preview.svg"),
            "--review-bundle", str(tmp_path / "review.json")]
    assert cli.main(args) == 0
    report = json.loads((tmp_path / "report.json").read_bytes())
    assert report["generation_mode"] == "road_graph"
    assert report["road_traversal_validation"]["stall_coverage"] == report["stall_count"] > 0
    assert json.loads(path.read_bytes()) == data


def test_project_roundtrip_and_lock_conflict(verified, tmp_path, monkeypatch):
    forbid_templates(monkeypatch)
    service = ProjectService()
    before_cli = small()
    before_cli["optimization"].pop("road_network")
    before_cli["constraints"].pop("road_traversal")
    service.accept_layout(verified, site=before_cli)
    road = next(a for a in verified.aisles if a.role == "main")
    lock = service.lock_main_aisle(road.id)
    assert lock.kind == "road"
    service.lock_stall_group([verified.stalls[0].id], lock_id="keep")
    save_project(service.state, tmp_path / "project.json")
    reopened = ProjectService(load_project(tmp_path / "project.json"))
    result = reopened.export_accepted()
    assert result.aisles == verified.aisles and result.stalls == verified.stalls
    assert result.road_traversal_validation["layout_identity"] == verified.road_traversal_validation["layout_identity"]
    task = reopened.regenerate()
    assert task.status == "accepted", (task.conflicts, task.error)
    assert task.layout.generation_mode == "road_graph"
    assert road in task.layout.aisles and lock.project_object_id == reopened.state.object_ids[road.id]
    previous = reopened.last_accepted
    reopened.add_obstacle([list(point) for point in road.polygon])
    assert reopened.regenerate().status == "conflict"
    assert reopened.last_accepted is previous


@pytest.mark.parametrize("angle", [17, 73, 149, 223, 315])
def test_structure_survives_rigid_transform_in_entrance_frame(angle):
    site = site_from_dict(raw_site("rear_notch"))
    cfg = parse_road_network_mapping(site.optimization["road_network"])
    rotated, _ = _transform_site(site, angle, offset=(2103, -1050))
    original = GraphSpace(site, cfg).seeds(time.perf_counter() + 10)
    moved = GraphSpace(rotated, cfg).seeds(time.perf_counter() + 10)
    assert original and [p.design.network.graph for p in original] == [p.design.network.graph for p in moved]


def test_graph_extension_adds_an_independent_cycle():
    site = site_from_dict(raw_site("rear_notch"))
    cfg = parse_road_network_mapping(site.optimization["road_network"])
    space = GraphSpace(site, cfg)
    seeds = space.seeds(time.perf_counter() + 30)
    seed = min(seeds, key=lambda s: s.design.network.graph.cycle_rank)
    from openparkcad.planning.graph.search import Feedback

    extended = [p for p in space.expand(seed, Feedback((), ()), time.perf_counter() + 30)
                if p.operator == "extend_network"]
    assert extended
    child = extended[0]
    assert child.design.network.graph.cycle_rank > seed.design.network.graph.cycle_rank
    assert child.design.move["added_links"] and child.parent == seed.key


def test_single_parallel_parking_slot_still_allows_transit_links():
    from openparkcad.planning.graph.allocation import parallel_count

    raw = small()
    raw["optimization"]["road_network"]["max_parallel_aisles"] = 1
    site = site_from_dict(raw)
    space = GraphSpace(site, parse_road_network_mapping(site.optimization["road_network"]))
    seeds = space.seeds(time.perf_counter() + 10)
    assert seeds
    for proposal in seeds:
        design = proposal.design
        assert design.network.graph.cycle_rank >= 1
        assert parallel_count(c.run for c in design.curbs) == 1
        assert len(design.placement()["parking_run_ids"]) < len(design.network.runs)


def test_graph_publication_rechecks_parallel_parking_limit(verified):
    network = {**verified.site.optimization["road_network"], "max_parallel_aisles": 1}
    tightened = replace(verified.site, optimization={**verified.site.optimization, "road_network": network})
    assert not official_layout_valid(replace(verified, site=tightened))


def test_two_distinct_ports_have_a_clear_routed_path():
    data = json.loads((ROOT / "examples/dual_entrance_site.json").read_bytes())
    data["optimization"]["road_network"] = {"enabled": True, "families": ["road_graph"],
                                             "max_full_evaluations": 1}
    layout = generator.generate_layout(site_from_dict(data))
    assert official_layout_valid(layout) and layout.site.metadata["road_graph"]["cycle_rank"] == 0
    assert {(j["entrance_id"], j["exit_id"]) for j in layout.road_traversal_validation["journeys"]} == {
        ("entry-gate", "exit-gate")
    }
