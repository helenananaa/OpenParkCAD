# Verified parking on a road graph

For an existing JSON site, run the following from the checkout.

```powershell
python -m openparkcad solve tests/fixtures/generation_quality/rear_notch.json --joint-search --compact-report `
  --out output/graph/layout.dxf --preview output/graph/layout.svg --report output/graph/report.json `
  --review-bundle output/graph/review.json --diagnostics output/graph/rejected.json `
  --delivery-manifest output/graph/delivery.json
python -m openparkcad view output/graph/review.json --out output/graph/explore.html
```

Keep the viewer with its adjacent `review.js` and `review.css`. The
[standalone walkthrough](proposal.zh-CN.html) includes its own data and script.
For a minimal graph input, see [entry_court.json](../examples/road_graph/entry_court.json).
On Windows, `python tools/run_openparkcad.py` can replace `python -m openparkcad`
when the installed interpreter matches the local project's dependency ABI.

## Selection and eligibility

An enabled `optimization.road_network` uses `road_graph` by default.
`--joint-search` enables feedback on an in-memory copy, including for older
input files that explicitly requested legacy families. `--maximize-parking`
keeps the seed-only control. See [effective defaults](road_network_input.md).

The graph search uses a selected 90-degree perpendicular stall type, a
two-way aisle width and a supported rigid design vehicle. Gates can face any
world direction as long as their headings are mutually parallel or orthogonal.
The search requires at least one allowed entry and one allowed exit. A shared
gate can serve both. Fixed-width streets, right-angle turns, a low-speed bicycle
model, finite forward driving maneuvers and reverse-in parking delimit what
the planner can validate.

## How the search works

1. Transform the parcel into a metric gate frame. Compute distinct driving,
   stall and swept-path exclusions. Erode the driving region by half a road
   width to derive possible centerlines.
2. Construct visible spans and crossings from gate, boundary, clearance and
   spacing events along both axes. Weighted interval selection proposes
   station sets. Direction-aware shortest paths connect gates or connect new
   service areas to existing streets. Split every crossing into incident links.
   Trim disconnected components and unsupported dangling ends without losing
   required gates.
3. Score candidate subgraphs, including removals from dense graphs. Compile
   chosen graphs to road polygons and a movement table. Merge collinear
   adjacent links only for continuous road sampling and curb placement. Retain
   the link-to-run mapping, so an interior junction is never lost.
4. Compute usable curb intervals per side, with independent parking activation
   subject to the simultaneous parallel-aisle limit. A min-cost flow selects
   weighted run intervals. A spatial index finds actual bay conflicts.
   Greedy selection works without OR-Tools. `cpsat` can solve a fixed conflict
   graph when installed. A solver bound is local to that conflict graph.
5. Validate parking, occupied-bay conflicts and site-interior driving. Build
   directed vehicle-pose connections from real adjacent roads, propagate
   reachability from entrances and back from exits, and attach each stall on
   a single consistent approach. An alternate approach must satisfy both
   directions. The rear-axle centerline rule, vehicle dimensions, steering,
   reverse limits, clearance and swept-body checks still apply. Repair can
   remove unpinned blocked stalls. Validate the resulting occupancy again.
6. A verified incumbent supplies road and curb counts. Edits include inserting,
   deleting, shifting or rerouting roads, adding connections to unused areas
   and repacking curbs. Every new graph rebuilds the stall catalog. A successful
   increase permits another edit, while a plateau returns priority to the seed
   queue. Seeds and edits share one clock and one attempt count.

## Reading the result

In Python call `openparkcad.publication.official_layout_valid(result)`
before using a result from `generate_layout` or `generate_capacity_layout`.
An empty rejected layout may still hold diagnostic information. The CLI
publishes DXF, SVG and JSON only after the final checks pass.

| Report location | Interpretation |
| --- | --- |
| `road_traversal_validation.journeys` | One passing, rechecked trajectory for every retained stall ID |
| `road_traversal_validation.parking_approaches` | Centerline rule, attempted contacts and alternate approaches |
| `layout_search.road_network_search.official_mapping.road_graph` | Nodes, atomic links, straight runs, permitted movements and independent cycle count |
| `…graph_search` | Initial subgraphs, edits screened, active feedback mode |
| `…joint_search.trace` | Parent, edit, decision, confirmed stall count and best-so-far ID per attempted design |
| `…skeletons` | Initial placement, removed stalls, per-road counts, failures, time limits and candidate geometry |
| `…space_use` | Parcel partition and display rings of the remaining parking-permitted land |
| `…budget` | Time and evaluation caps, elapsed time and stop reasons |

The unassigned area includes fragmented strips, inaccessible corners and
space that a future design may improve. Its area cannot be converted straight
to extra bays. A reached attempt cap is distinct from a time-interrupted trial.
A failed or incomplete trial cannot replace a previously verified result.

## Experimental scope

[Paired records](verification/road_graph_comparison.jsonl) include previous
outputs for historical context. The comparable arms are `seed_only` and
`joint`. They use the same new parking and driving checks. Older evidence
does not have the same parking-centerline audit. The [test inputs](../benchmarks/graph_sites/README.md)
are synthetic. The method has no global-optimality guarantee and does not
model street access outside the site, interactions among moving vehicles,
driver skill, local code compliance, grades or fire apparatus.
