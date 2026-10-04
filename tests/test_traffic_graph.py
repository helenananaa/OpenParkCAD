from dataclasses import replace

from openparkcad.generator import generate_layout
from openparkcad.models import AisleClassSpec, EntranceSpec, LayoutResult, ParkingAisle, ParkingStall, SiteSpec, StallSpec
from openparkcad.traffic_graph import build_traffic_graph, traffic_graph_report, validate_traffic_graph


def _site(**overrides) -> SiteSpec:
    data = {
        "name": "graph",
        "boundary": [(0, 0), (36, 0), (36, 38), (0, 38)],
        "stall": StallSpec(width=2.5, length=5.0, allowed_angles=(90.0,)),
        "aisle_width": 6.0,
        "margin": 0.0,
        "entrances": [
            EntranceSpec(
                id="main",
                mode="shared",
                center=(18, 0),
                width=8.0,
                heading_degrees=90.0,
            )
        ],
        "aisle_classes": [
            AisleClassSpec(
                id="wide-two-way-no-cross",
                width=6.0,
                capacity="two_vehicle",
                directionality="two_way",
            )
        ],
        "fixed_aisle_class": "wide-two-way-no-cross",
        "optimization": {"heading_deltas_degrees": [0], "entrance_offsets": [0], "enable_branches": False},
    }
    data.update(overrides)
    return SiteSpec(**data)


def test_traffic_graph_validates_phase1_main_aisle_layout():
    layout = generate_layout(_site())

    report = traffic_graph_report(layout)
    validation = report["validation"]

    assert validation["valid"] is True
    assert validation["reachable_aisles"] == ["A-MAIN", "A-TURNAROUND"]
    assert validation["unreachable_aisles"] == []
    assert validation["unreachable_stalls"] == []
    assert validation["stalls_without_exit_path"] == []
    assert report["nodes"]
    assert report["edges"]
    assert len(report["stall_access"]) == layout.stall_count
    assert validation["dead_ends"][0]["status"] == "allowed_with_turnaround"


def test_traffic_graph_validates_selected_branch_layout():
    site = _site(
        boundary=[(0, 0), (60, 0), (60, 50), (0, 50)],
        entrances=[
            EntranceSpec(
                id="main",
                mode="shared",
                center=(30, 0),
                width=8.0,
                heading_degrees=90.0,
            )
        ],
        optimization={"heading_deltas_degrees": [0], "entrance_offsets": [0], "branch_start_positions": [24]},
    )
    layout = generate_layout(site)

    validation = validate_traffic_graph(build_traffic_graph(layout), layout)

    assert validation["valid"] is True
    assert "A-BRANCH-001" in validation["reachable_aisles"]
    assert any(access.served_by_aisle_id == "A-BRANCH-001" for access in layout.stalls)
    assert {item["status"] for item in validation["dead_ends"]} == {"allowed_with_turnaround"}


def test_traffic_graph_reports_unreachable_aisle_fragment():
    layout = generate_layout(_site())
    orphan = ParkingAisle(
        id="A-ORPHAN",
        polygon=[(30, 30), (34, 30), (34, 34), (30, 34)],
        angle_degrees=0.0,
        role="branch",
        parent_aisle_id="A-MISSING",
    )
    broken = replace(layout, aisles=[*layout.aisles, orphan])

    validation = validate_traffic_graph(build_traffic_graph(broken), broken)

    assert validation["valid"] is False
    assert "edge_references_missing_node" in validation["errors"]
    assert "unreachable_aisles" in validation["errors"]
    assert validation["unreachable_aisles"] == ["A-ORPHAN"]


def test_traffic_graph_reports_stall_with_missing_aisle():
    layout = generate_layout(_site())
    bad_stall = ParkingStall(
        id="P-BAD",
        polygon=[(8, 8), (10, 8), (10, 13), (8, 13)],
        angle_degrees=90.0,
        served_by_aisle_id="A-MISSING",
        aisle_side="left",
    )
    broken = replace(layout, stalls=[*layout.stalls, bad_stall])

    validation = validate_traffic_graph(build_traffic_graph(broken), broken)

    assert validation["valid"] is False
    assert "stall_references_missing_aisle" in validation["errors"]
    assert validation["stalls_missing_aisles"] == ["P-BAD"]
    assert "P-BAD" in validation["unreachable_stalls"]


def test_traffic_graph_requires_exit_path_for_stalls():
    layout = generate_layout(_site())
    entry_only_site = replace(
        layout.site,
        entrances=[
            EntranceSpec(
                id="main",
                mode="entry_only",
                center=(18, 0),
                width=8.0,
                heading_degrees=90.0,
            )
        ],
    )
    broken = replace(layout, site=entry_only_site)

    validation = validate_traffic_graph(build_traffic_graph(broken), broken)

    assert validation["valid"] is False
    assert "stalls_without_exit_path" in validation["errors"]
    assert validation["stalls_without_exit_path"] == [stall.id for stall in broken.stalls]


def test_redundant_connection_and_reverse_arcs_cannot_hide_dead_end():
    site = _site(
        entrances=[EntranceSpec("gate", "shared", (0, 5), 6, 0)],
        constraints={"circulation": {"allow_dead_end_aisles": False}},
    )
    main = ParkingAisle("main", [(0, 2), (20, 2), (20, 8), (0, 8)], 0,
                        role="main", connected_to_entrance_id="gate")
    branch = ParkingAisle("branch", [(10, 8), (16, 8), (16, 20), (10, 20)], 90,
                          role="branch", parent_aisle_id="main")
    layout = LayoutResult(site, [], [main, branch])
    baseline = traffic_graph_report(layout)["validation"]
    redundant = replace(layout, aisles=[replace(main, connected_aisle_ids=("branch", "branch")), branch])
    graph = build_traffic_graph(redundant)
    # Additional directed reverse arcs are another representation of the same
    # one physical branch connection, not extra ways out of the branch.
    extra = [replace(edge, id=edge.id + "-reverse", from_node_id=edge.to_node_id,
                     to_node_id=edge.from_node_id, directionality="one_way")
             for edge in graph.edges if edge.role == "aisle_connection"]
    graph = replace(graph, edges=[*graph.edges, *extra])
    repeated = validate_traffic_graph(graph, redundant)
    assert baseline["valid"] is repeated["valid"] is False
    assert baseline["dead_ends"] == repeated["dead_ends"]
    assert repeated["dead_ends"] == [{
        "aisle_id": "branch", "node_id": "N-AISLE-branch", "parent_aisle_id": "main",
        "turnaround_present": False, "status": "dead_end_without_turnaround",
    }]
