"""Versioned official object to skeleton source mapping."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from shapely.geometry import LineString, Polygon

from openparkcad.models import LayoutResult
from openparkcad.road_skeleton import ROAD_SKELETON_VERSION


def official_skeleton_mapping(layout: LayoutResult) -> dict[str, Any]:
    meta = layout.site.metadata if isinstance(layout.site.metadata, dict) else {}
    graph = meta.get("road_graph") if layout.generation_mode == "road_graph" else None
    lines = {}
    if graph:
        points = {n["id"]: n["point"] for n in graph["nodes"]}
        lines = {e["id"]: LineString((points[e["from"]], points[e["to"]])) for e in graph["edges"]}
    objects: dict[str, dict[str, Any]] = {}
    for aisle in layout.aisles:
        objects[aisle.id] = {
            "kind": "aisle",
            "role": aisle.role,
            "directionality": aisle.directionality,
            "source_segment_id": aisle.id,
        }
        if graph:
            ids = graph["runs"][aisle.id]
            objects[aisle.id].update(source_segment_ids=list(ids), source_segment_id=ids[0])
    for stall in layout.stalls:
        objects[stall.id] = {
            "kind": "stall",
            "served_by_aisle_id": stall.served_by_aisle_id,
            "source_segment_id": stall.served_by_aisle_id,
        }
        if graph:
            ids = graph["runs"][stall.served_by_aisle_id]
            center = Polygon(stall.polygon).centroid
            objects[stall.id]["source_segment_id"] = min(ids, key=lambda k: lines[k].distance(center))
    return {
        **({"road_graph": deepcopy(graph), "graph_placement": deepcopy(meta.get("graph_placement"))}
           if graph else {}),
        **({"spacing_candidate_id": meta["spacing_candidate_id"]} if meta.get("spacing_candidate_id") else {}),
        "version": "skeleton-object-mapping-1",
        "skeleton_version": ROAD_SKELETON_VERSION,
        "skeleton_id": meta.get("skeleton_id"),
        "family": meta.get("skeleton_family"),
        "generation_mode": layout.generation_mode,
        "objects": objects,
    }
