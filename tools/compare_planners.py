"""Pair verified-capacity and feedback searches on identical immutable inputs."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from openparkcad.generator import generate_capacity_layout  # noqa: E402
from openparkcad.models import site_from_dict  # noqa: E402
from openparkcad.publication import official_layout_valid  # noqa: E402
from openparkcad.road_network_search import _complete_journeys  # noqa: E402
from openparkcad.site_constraints import site_usable_area  # noqa: E402
from shapely import Polygon, union_all  # noqa: E402


def audit(result, site):
    """Check the published geometry independently of the proposal estimates."""
    if not _complete_journeys(result):
        raise RuntimeError("incomplete per-stall journey evidence")
    if (result.site.aisle_width, result.site.stall, result.site.vehicle) != (site.aisle_width, site.stall, site.vehicle):
        raise RuntimeError("design inputs changed")
    bays = [Polygon(s.polygon) for s in result.stalls]
    paved = union_all([Polygon(a.polygon) for a in result.aisles])
    placed = union_all(bays)
    usable = site_usable_area(site, "stall")
    if (any(abs(b.area - site.stall.width * site.stall.length) > 1e-4 for b in bays)
            or sum(b.area for b in bays) - placed.area > 1e-4 or placed.intersection(paved).area > 1e-4
            or placed.difference(usable).area > 1e-4):
        raise RuntimeError("unexpected bay area, overlap, or exclusion violation")
    return {
        "stall_area_m2": placed.area, "paved_area_m2": paved.area,
        "stall_usable_area_m2": usable.area, "stall_fraction": placed.area / usable.area,
        "gross_area_per_stall_m2": Polygon(site.boundary).area / result.stall_count,
    }


def measure(data: bytes, joint: bool) -> dict:
    site = site_from_dict(json.loads(data))
    start = time.perf_counter()
    result = generate_capacity_layout(site, joint_search=joint)
    elapsed = time.perf_counter() - start
    report = result.layout_search["road_network_search"]
    valid = official_layout_valid(result)
    graph = result.site.metadata.get("road_graph") if valid else None
    return {
        "published": valid, "verified_stalls": result.stall_count if valid else None,
        "geometry": audit(result, site) if valid else None,
        "generation_mode": result.generation_mode if valid else None,
        "graph": {"nodes": len(graph["nodes"]), "links": len(graph["edges"]),
                  "cycles": graph["cycle_rank"]} if graph else None,
        "graph_search": report.get("graph_search"),
        "winner": (report.get("joint_search") or {}).get("winner_id"),
        "journeys": result.road_traversal_validation.get("stall_coverage"),
        "layout_identity": result.road_traversal_validation.get("layout_identity"),
        "elapsed_seconds": elapsed, "budget": report["budget"], "counts": report["counts"],
        "trials": [{
            "id": row["candidate_id"], "operator": row.get("operator", "seed"),
            "parent": row.get("parent_candidate_id"), "attempted": row["attempted"],
            "verified_stalls": row["stall_count"] if row["valid"] else None,
            "before_repair": (row.get("repair") or {}).get("input_stall_count"),
            "decision": row["selected_reason"], "failure": row["failure_class"],
            "cycle_rank": (row.get("road_graph") or {}).get("cycle_rank"),
            "budget_reasons": row.get("budget_reasons", []),
            "backend": (row.get("selector") or {}).get("actual"),
        } for row in report["skeletons"]],
    }


def pair(path: Path, reverse: bool = False) -> dict:
    data = path.read_bytes()
    record = {"site": path.stem, "input_sha256": hashlib.sha256(data).hexdigest(),
              "order": ["joint", "capacity"] if reverse else ["capacity", "joint"]}
    for name in record["order"]:
        record[name] = measure(data, name == "joint")
    for field in ("max_full_evaluations", "configured_seconds"):
        if record["capacity"]["budget"][field] != record["joint"]["budget"][field]:
            raise RuntimeError("unmatched search budgets")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sites", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="New JSON Lines file. Never overwritten.")
    parser.add_argument("--reverse", action="store_true", help="Start with the feedback search.")
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as stream:
        for index, site in enumerate(args.sites):
            result = pair(site, args.reverse ^ bool(index % 2))
            print(json.dumps(result, ensure_ascii=False), file=stream, flush=True)
            print(site.name, result["capacity"]["verified_stalls"], result["joint"]["verified_stalls"], flush=True)


if __name__ == "__main__":
    main()
