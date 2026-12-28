"""A short parking-edge search may publish only fully checked journeys."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import openparkcad.road_traversal as road_traversal
from openparkcad.models import site_from_dict
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.topology_generators.ladder_layout import layout_from_skeleton
from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules
from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons


def test_local_parking_edges_verify_all_journeys_and_full_graph_recovers_when_needed(monkeypatch) -> None:
    fixture = Path(__file__).resolve().parent / "fixtures/generation_quality/offset_right.json"
    site = site_from_dict(json.loads(fixture.read_text()))
    constraints = dict(site.constraints)
    constraints["road_traversal"] = {**constraints["road_traversal"], "time_budget_seconds": 120}
    site = replace(site, constraints=constraints)
    config = parse_road_network_mapping(site.optimization["road_network"])
    generated = generate_parallel_ladder_skeletons(site)
    expanded, _ = expand_spacing_candidates(site, generated, config.spacing_search)
    candidate = expanded.candidates[1]
    catalog = build_and_select_ladder_modules(site, candidate.skeleton, backend="cpsat")
    layout = layout_from_skeleton(site, candidate.skeleton, catalog.selected_stalls)
    assert layout.stall_count == 48

    local = road_traversal.validate_road_traversal(layout)
    assert local["status"] == "passed" and local["stall_coverage"] == 48
    assert local["connection_search"]["used"] == "local_verified"
    assert all(row["status"] == "passed" and row["valid"] for row in local["journeys"])

    monkeypatch.setattr(road_traversal, "_LOCAL_PARKING_DISTANCE_M", 0.01)
    fallback = road_traversal.validate_road_traversal(layout)
    assert fallback["status"] == "passed" and fallback["stall_coverage"] == 48
    assert fallback["connection_search"]["used"] == "full_fallback"
    assert fallback["connection_search"]["local_attempt_status"] == "failed"
    assert fallback["layout_identity"] == local["layout_identity"]
    assert all(row["status"] == "passed" and row["valid"] for row in fallback["journeys"])
