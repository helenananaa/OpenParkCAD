"""A frozen bundle must not retain mutable aliases into its source layout."""

from copy import deepcopy
from dataclasses import replace

import pytest

from openparkcad.review_bundle import build_review_bundle, snapshot_candidate_geometry
from tests.test_layout_search import _layout


def _annotated_layout():
    layout = _layout(score=10)
    metadata = {"cad_import": {"transform": {"origin": [10, 20], "scale": 1}}}
    geometry = snapshot_candidate_geometry(layout)
    road = {"requested": False, "status": "not_requested", "counts": {"passed": 0},
            "failures": [{"stall_id": "P-000", "reason": "blocked",
                          "collision_object": {"id": "wall", "polygon": [[1, 1], [2, 2]]}}],
            "journeys": [{"stall_id": "P-000", "status": "failed",
                          "details": {"trajectory": [[1, 2], [3, 4]]}}]}
    preview = {"aisles": [{"id": "PR-A", "role": "main", "geometry": [[1, 1], [2, 1], [2, 2]]}],
               "stalls": [{"id": "PR-P", "geometry": [[3, 1], [4, 1], [4, 2]],
                           "source": {"kind": "preview", "objects": ["PR-A"]}}],
               "validation": {"valid": True, "road_traversal_validation": {"counts": {"passed": 0}}},
               "score": {"total": 0}}
    alt = {"candidate_id": "alternative", "geometry": deepcopy(geometry), "valid": True,
           "checks": {"road_traversal": {"status": "passed", "counts": {"passed": 2}}},
           "budget_reasons": [{"reason": "none", "details": []}]}
    search = {"official_candidate_id": "stable-official", "budget": {"configured_seconds": 10},
              "candidates": [{"candidate_id": "stable-official", "geometry": geometry}, alt],
              "road_network_search": {"skeletons": [{"skeleton_id": "other", "geometry": deepcopy(geometry),
                                                      "gates": deepcopy(alt["checks"])}]}}
    return replace(layout, site=replace(layout.site, metadata=metadata), road_traversal_validation=road,
                   candidate_layout_preview=preview, layout_search=search)


def _mutable_ids(value):
    found = set()
    if isinstance(value, dict):
        found.add(id(value))
        for item in value.values():
            found.update(_mutable_ids(item))
    elif isinstance(value, list | tuple):
        if isinstance(value, list):
            found.add(id(value))
        for item in value:
            found.update(_mutable_ids(item))
    return found


@pytest.mark.parametrize("stale", [False, True])
def test_bundle_has_no_mutable_aliases_into_layout_inputs(stale):
    layout = _annotated_layout()
    source = [layout.site.metadata, layout.site.boundary, layout.site.obstacles, layout.score,
              layout.road_traversal_validation, layout.candidate_layout_preview, layout.layout_search,
              [item.polygon for item in layout.aisles + layout.stalls]]
    bundle = build_review_bundle(layout, stale=stale)
    assert not (_mutable_ids(source) & _mutable_ids(bundle))


def test_mutating_source_evidence_metadata_and_geometries_does_not_change_frozen_packet():
    layout = _annotated_layout()
    bundle = build_review_bundle(layout)
    before = deepcopy(bundle)
    layout.road_traversal_validation["counts"]["passed"] = 999
    layout.road_traversal_validation["failures"][0]["collision_object"]["polygon"][0][0] = 999
    layout.road_traversal_validation["journeys"][0]["details"]["trajectory"][0][0] = 999
    layout.site.metadata["cad_import"]["transform"]["origin"][0] = 999
    layout.layout_search["budget"]["configured_seconds"] = 999
    layout.layout_search["candidates"][0]["geometry"]["aisles"][0]["polygon"][0][0] = 999
    layout.layout_search["candidates"][1]["checks"]["road_traversal"]["counts"]["passed"] = 999
    layout.layout_search["road_network_search"]["skeletons"][0]["geometry"]["stalls"][0]["polygon"][0][0] = 999
    layout.candidate_layout_preview["aisles"][0]["geometry"][0][0] = 999
    layout.candidate_layout_preview["validation"]["road_traversal_validation"]["counts"]["passed"] = 999
    assert bundle == before


def test_mutating_returned_bundle_cannot_change_layout_or_a_second_bundle():
    layout = _annotated_layout()
    second = build_review_bundle(layout)
    first = build_review_bundle(layout)
    first["road_traversal"]["counts"]["passed"] = 999
    first["search"]["budget"]["configured_seconds"] = 999
    first["transform"]["origin"][0] = 999
    first["candidates"][0]["geometry"]["aisles"][0]["polygon"][0][0] = 999
    first["candidates"][1]["geometry"]["stalls"][0]["source"]["objects"].append("changed")
    first["candidates"][2]["road_traversal"]["counts"]["passed"] = 999
    first["journeys"][0]["trajectory"][0][0] = 999
    assert build_review_bundle(layout) == second

