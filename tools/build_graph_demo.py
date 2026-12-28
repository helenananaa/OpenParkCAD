"""Refresh the offline Chinese walkthrough from reviewed road-graph artifacts."""
from __future__ import annotations

import argparse
import hashlib
import json
from math import hypot
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs/proposal.zh-CN.html"
RESULTS = ROOT / "docs/verification/road_graph_comparison.jsonl"


def read(path):
    return json.loads(path.read_bytes())


def polygon(ring):
    return [[round(x, 4), round(y, 4)] for x, y in ring]


def plan(candidate, trial, parent):
    geometry = candidate["geometry"]
    graph = candidate["road_graph"]
    nodes = {n["id"]: i for i, n in enumerate(graph["nodes"])}
    return {
        "op": trial["operator"], "before": trial["before_repair"], "count": trial["verified_stalls"],
        "decision": trial["decision"], "parent": parent, "cycles": graph["cycle_rank"],
        "nodes": polygon(n["point"] for n in graph["nodes"]),
        "edges": [[nodes[e["from"]], nodes[e["to"]]] for e in graph["edges"]],
        "roads": [polygon(obj["polygon"]) for obj in geometry["aisles"]],
        "bays": [polygon(obj["polygon"]) for obj in geometry["stalls"]],
    }


def sample_poses(trajectory):
    """Thin for display only, preserving both ends and changes of motion region."""
    kept = []
    last = None
    for i, p in enumerate(trajectory):
        if (last and i < len(trajectory) - 1 and last["region"] == p["region"] == trajectory[i + 1]["region"]
                and hypot(p["x"] - last["x"], p["y"] - last["y"]) < .8
                and abs(p["heading_degrees"] - last["heading_degrees"]) < 5):
            continue
        kept.append([round(100 * p["x"]), round(100 * p["y"]), round(10 * p["heading_degrees"]),
                     int(p["region"] == "parking")])
        last = p
    return kept


def demonstration(directory, row):
    source = directory / "site.json"
    if hashlib.sha256(source.read_bytes()).hexdigest() != row["input_sha256"]:
        raise ValueError(f"{directory}: input mismatch")
    bundle = read(directory / "review.json")
    vehicle = read(source)["vehicles"]["design_vehicle"]
    ref = row["joint"]
    if (bundle["official"]["layout_identity"] != ref["layout_identity"]
            or bundle["official"]["candidate_id"] != ref["winner"]):
        raise ValueError(f"{directory}: reviewed layout differs from experiment")
    by_id = {c["candidate_id"]: c for c in bundle["candidates"]}
    order = [t["id"] for t in ref["trials"]]
    winner = order.index(ref["winner"])
    steps = []
    for t in ref["trials"]:
        parent = order.index(t["parent"]) if t["parent"] else None
        c = by_id[t["id"]]
        if t["verified_stalls"] is not None and t["verified_stalls"] != len(c["geometry"]["stalls"]):
            raise ValueError(f"{directory}: candidate count mismatch")
        steps.append(plan(c, t, parent))
    trips = {j["stall_id"]: j for j in bundle["road_traversal"]["journeys"]}
    journeys = []
    for bay in by_id[ref["winner"]]["geometry"]["stalls"]:
        j = trips[bay["id"]]
        if j["valid"] is not True or not j["details"]["rechecked"]:
            raise ValueError(f"{directory}: unverified journey")
        journeys.append({
            "length": round(j["path_length"], 1), "reverse": round(j["reverse_distance"], 1),
            "entry": j["entrance_id"], "exit": j["exit_id"],
            "path": sample_poses(j["details"]["trajectory"]),
        })
    if len(trips) != len(journeys) or len(journeys) != ref["verified_stalls"]:
        raise ValueError(f"{directory}: journey coverage mismatch")
    old = read(directory / "reference-geometry.json") if row["previous"]["published"] else None
    if old and len(old["stalls"]) != row["previous"]["verified_stalls"]:
        raise ValueError(f"{directory}: old layout count mismatch")
    site = bundle["site"]
    area = bundle["search"]["road_network_search"]["space_use"]
    return {
        "id": row["site"], "outline": polygon(site["boundary"]),
        "obstacles": [polygon(p) for p in site["obstacles"]],
        "gates": polygon(e["center"] for e in site["entrances"]),
        "vehicle": [vehicle["length"], vehicle["width"], vehicle["rear_overhang"]],
        "previous": ({"roads": [polygon(p) for p in old["aisles"]],
                      "bays": [polygon(p) for p in old["stalls"]]} if old else None),
        "steps": steps, "winner": winner, "journeys": journeys, "graph": ref["graph"],
        "search": ref["graph_search"], "area": ref["geometry"]["stall_usable_area_m2"],
        "ratio": ref["geometry"]["stall_fraction"], "use": area,
    }


def compact(row):
    result = {"id": row["site"], "input": row["input"]}
    for name in ("previous", "seed_only", "joint"):
        if name in row:
            source = row[name]
            result[name] = source["verified_stalls"]
            result[name + "Time"] = round(source["elapsed_seconds"], 1)
            result[name + "Limit"] = any(r != "full_evaluation_limit" for r in source["budget"]["exhaustion_reasons"])
    result["evaluations"] = row["joint"]["budget"]["max_full_evaluations"]
    result["seconds"] = row["joint"]["budget"]["configured_seconds"]
    result["area"] = (row["joint"].get("geometry") or {}).get("stall_fraction")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Parent of the individual exported site folders")
    parser.add_argument("--cases", nargs="+", default=["rear_notch", "two_obstacles", "interior_obstacle",
                                                       "oblique_parcel", "dual_entrance_site"])
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--page", type=Path, default=PAGE)
    args = parser.parse_args()
    rows = {row["site"]: row for line in args.results.read_text(encoding="utf-8").splitlines()
            if line.strip() for row in [json.loads(line)]}
    data = {"results": [compact(r) for r in rows.values()],
            "examples": [demonstration(args.directory / n, rows[n]) for n in args.cases]}
    html = args.page.read_text(encoding="utf-8")
    marker = '<script type="application/json" id="evidence">'
    if html.count(marker) != 1:
        raise ValueError("one evidence slot required")
    prefix, remainder = html.split(marker)
    _, suffix = remainder.split("</script>", 1)
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    encoded = encoded.replace("<", "\\u003c").replace(">", "\\u003e")
    args.page.write_text(prefix + marker + encoded + "</script>" + suffix, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
