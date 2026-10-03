"""Frozen synthetic ladder characterization; isolated workers and source snapshots.

This measures the ladder search, not the legacy baseline or the full CLI latency.
It intentionally accepts a dirty worktree and archives the exact computation inputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import zipfile


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tests/fixtures/generation_quality/manifest.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source_files(manifest_path=MANIFEST):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    paths = [ROOT / "pyproject.toml", Path(__file__).resolve(), manifest_path]
    for folder, pattern in (("openparkcad", "*.py"), ("schema", "*.json"),
                            ("tests/fixtures/generation_quality", "*.json")):
        paths.extend((ROOT / folder).rglob(pattern))
    paths.extend(ROOT / case["path"] for case in manifest["cases"])
    return {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in sorted(set(paths))}


def source_identity(files):
    return {path: digest(data) for path, data in files.items()}


def run_cell(path):
    import openparkcad
    from openparkcad.generator import _layout_valid
    from openparkcad.models import LayoutResult, site_from_dict
    from openparkcad.road_network_search import apply_road_network_search

    if Path(openparkcad.__file__).resolve().parent != ROOT / "openparkcad":
        raise RuntimeError("Worker imported a different OpenParkCAD checkout")
    site = site_from_dict(json.loads(path.read_text(encoding="utf-8")))
    started = time.perf_counter()
    layout = apply_road_network_search(site, LayoutResult(site=site, stalls=[]))
    elapsed = time.perf_counter() - started
    search = layout.layout_search["road_network_search"]
    road = layout.road_traversal_validation or {}
    valid = _layout_valid(layout)
    if valid and (road.get("status") != "passed" or road.get("stall_coverage") != layout.stall_count):
        raise RuntimeError("Accepted result lacks complete journey evidence")
    return {
        "outcome": "valid" if valid else "not_accepted",
        "accepted_stalls": layout.stall_count if valid else 0,
        "road_status": road.get("status"), "road_coverage": road.get("stall_coverage", 0),
        "layout_identity": road.get("layout_identity"), "elapsed_seconds": elapsed,
        "search": search,
    }


def run_worker(path, target, timeout):
    started = time.perf_counter()
    command = [sys.executable, "-I", str(Path(__file__).resolve()),
               "--worker-input", str(path), "--out", str(target)]
    try:
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        # subprocess.run kills and reaps its direct worker on timeout. Workers do not spawn children.
        return {"outcome": "timeout", "accepted_stalls": 0, "elapsed_seconds": time.perf_counter() - started}
    if result.returncode != 0 or not target.is_file():
        return {"outcome": "error", "accepted_stalls": 0, "error": result.stderr[-12000:],
                "stdout": result.stdout[-4000:], "elapsed_seconds": time.perf_counter() - started}
    return json.loads(target.read_text(encoding="utf-8"))


def compact(row):
    search = row.get("search", {})
    failures = {}
    for candidate in search.get("skeletons", []):
        reason = (candidate.get("repair") or {}).get("reason") or candidate.get("failure_class")
        if reason:
            failures[reason] = failures.get(reason, 0) + 1
    return {**{k: row.get(k) for k in ("case_id", "split", "repeat", "outcome", "accepted_stalls",
                                      "road_status", "road_coverage", "layout_identity", "elapsed_seconds")},
            "counts": search.get("counts"), "budget": search.get("budget"), "failures": failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--worker-input", type=Path)
    parser.add_argument("--manifest", type=Path, default=MANIFEST,
                        help="Frozen corpus manifest within this checkout; its inputs are archived and drift-checked")
    parser.add_argument("--case", action="append", dest="case_ids")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=180)
    args = parser.parse_args()
    if args.worker_input:
        args.out.write_text(json.dumps(run_cell(args.worker_input), indent=2), encoding="utf-8")
        return
    if args.repeats < 1 or not 0 < args.timeout < float("inf"):
        parser.error("repeats and finite timeout must be positive")
    manifest_path = args.manifest.resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cases = manifest["cases"]
    if args.case_ids:
        unknown = set(args.case_ids) - {c["id"] for c in cases}
        if unknown:
            parser.error(f"Unknown cases: {sorted(unknown)}")
        cases = [c for c in cases if c["id"] in args.case_ids]
    for case in cases:
        if digest((ROOT / case["path"]).read_bytes()) != case["sha256"]:
            raise ValueError(f"Frozen fixture changed: {case['id']}")
    args.out.mkdir(parents=True, exist_ok=False)
    files = source_files(manifest_path)
    identity = source_identity(files)
    with zipfile.ZipFile(args.out / "source.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    plan = {"source_hashes": identity, "manifest": manifest_path.relative_to(ROOT).as_posix(),
            "python": sys.version, "executable": sys.executable,
            "scope": manifest["scope"], "human_reference": "not_available", "source": "synthetic",
            "case_ids": [c["id"] for c in cases], "repeats": args.repeats, "worker_timeout": args.timeout,
            "timing_scope": "shared_host_descriptive", "source_archive_sha256": digest((args.out / "source.zip").read_bytes())}
    (args.out / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    rows = []
    for case in cases:
        for repeat in range(1, args.repeats + 1):
            if source_identity(source_files(manifest_path)) != identity:
                raise RuntimeError("Source changed during characterization")
            target = args.out / f"{case['id']}-{repeat}.json"
            row = run_worker(ROOT / case["path"], target, args.timeout)
            if source_identity(source_files(manifest_path)) != identity:
                raise RuntimeError("Source changed during worker execution; result is not comparable")
            row.update(case_id=case["id"], split=case["split"], repeat=repeat)
            row["negative_control_failed"] = case["expectation"] == "reject" and row["outcome"] == "valid"
            target.write_text(json.dumps(row, indent=2), encoding="utf-8")
            rows.append(row)
            progress = {"done": len(rows), "total": len(cases) * args.repeats, "last": compact(row)}
            (args.out / "progress.json").write_text(json.dumps(progress, indent=2), encoding="utf-8")
            print(json.dumps(progress), flush=True)
    summary = {"scope": manifest["scope"], "source": "synthetic", "human_reference": "not_available",
               "cells": len(rows), "execution_errors": sum(r["outcome"] in {"error", "timeout"} for r in rows),
               "negative_control_failures": sum(r["negative_control_failed"] for r in rows),
               "results": [compact(r) for r in rows]}
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    if summary["execution_errors"] or summary["negative_control_failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
