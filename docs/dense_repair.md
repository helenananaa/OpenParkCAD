# Bounded occupied-stall conflict repair

Status: implemented and locally qualified on 2026-09-12. No human CAD reference
is available (confirmed by the user). This does not establish a
site-global optimum, a density improvement, or general vehicle-path planning.

## Supported computation

For a generated `parallel_ladder`, the engine diagnoses parking-motion envelope
collisions against the exact other occupied stall polygons. It records concrete
blocking stall IDs separately from hard obstacles, learns pairwise conflicts,
selects a compatible subset, and reruns diagnosis plus complete journey and
engineering checks. CP-SAT maximizes retained stall count in that learned graph;
greedy uses a deterministic low-degree heuristic. Solver provenance and bounds
refer only to these fixed-template conflicts.

The loop does not shrink vehicles, reduce margins, change road or stall geometry,
ignore occupied neighbors, or turn a failed check into a pass. Every removed
stall is listed with its reason and any retained conflicting objects. The caller's minimum count,
locks, quotas and all other active hard checks still apply. Static-obstacle,
unsupported-motion and shared road failures are not automatically "fixed" by
deleting arbitrary failed stalls. The narrow road-access rule below requires
graph evidence and complete revalidation.

The initial development rectangle keeps the original 2.5 × 5 m bays. All 30
generated stalls fail their parking motions when neighbors are occupied, while
all 30 pass in isolation. The learned graph has 45 conflicts; its CP-SAT optimum
retains 12. A source run verifies all 12 complete journeys. This trades 18 stalls
for access; it does not claim a capacity gain over a valid 30-stall design.

## Opt-in input

```json
{
  "constraints": {
    "road_traversal": {"enabled": true, "scope": "site_interior", "time_budget_seconds": 60}
  },
  "optimization": {
    "selector_backend": "cpsat",
    "promote_candidate_layout_preview": true,
    "road_network": {
      "enabled": true,
      "families": ["legacy", "parallel_ladder"],
      "refinement_budget_seconds": 60,
      "repair": {
        "enabled": true,
        "max_rounds": 3,
        "time_budget_seconds": 60,
        "min_retained_stalls": 10
      }
    }
  }
}
```

Repair defaults to disabled. Defaults when enabled: three diagnosis rounds,
30 seconds, and at least one retained stall. Explicit nulls, unknown options and
invalid numeric types are rejected. Repair requires requested interior road
traversal and a supported rigid vehicle. Its effective deadline is the earlier
of its own budget and the outer search deadline; final road checking also obeys
the road-validation budget. A late or incomplete result cannot be promoted.
These are cooperative in-process budgets, not preemption of arbitrary geometry
operations. The corpus runner also imposes a worker-process hard timeout.

`min_retained_stalls` limits repaired candidates, not every possible legacy
fallback. It is not a global project parking quota. An unrepaired baseline is
still assessed by the normal final gates, and reports remain explicit about
whether any repair was accepted or promoted.

Repair records live under each `layout_search.road_network_search.skeletons[]`
row, alongside original module-selector provenance and final geometry. The
repair graph optimizer has its own provenance; it does not replace the module
selection history. Project and review snapshots retain the search records.

## Reproduction and evidence

```powershell
.venv/Scripts/python.exe -m pytest tests/test_ladder_repair.py tests/test_ladder_journey_closure.py tests/test_road_network_project.py -q
.venv/Scripts/python.exe -m openparkcad solve tests/fixtures/dense_repair/rectangle.json --out output/dense-repair/layout.dxf --preview output/dense-repair/layout.svg --report output/dense-repair/report.json --review-bundle output/dense-repair/review.json --delivery-manifest output/dense-repair/manifest.json
# Requires a committed, clean source tree and a fresh output directory:
.venv/Scripts/python.exe tools/benchmark_dense_repair.py --out output/dense-repair-corpus
```

The frozen corpus contains a development rectangle, deeper rectangle, L-shaped
case and a negative retention-floor case, all synthetic. Each is evaluated with
repair off/on three times, with the same fixed ladder generation and 60-second
validation budget. The fixture manifest includes source hashes. "Accepted
stalls" means the count of a layout that passes all checks; a rejected layout
can still contain drawn stalls. Per-stall road coverage is reported separately.
These comparisons do not replace a whole-site search benchmark.

### 2026-09-27 bounded road-access pruning

Repair revision `ladder-conflict-repair-2` adds a narrow fallback after parking
motions pass but final road validation fails. It applies only when some stalls
already have complete journeys, every failed journey is proven by the sampled
pose graph to lack an entrance-side or exit-side road leg, and all other final
gates pass. It removes one such unlocked stall per round, respects the minimum
retained count, and reruns parking, road, engineering, lock and other final
checks on the remaining layout. A time or round limit cannot turn an
unvalidated subset into an accepted design. The CP-SAT optimum still describes
only the learned parking-conflict graph; road pruning is a separate bounded
heuristic, recorded in `repair.road_pruning` and each removed stall's reason.

A hand-built three-stall development layout had two fully reachable stalls and
one with no supported road approach. The prior repair rejected all three as a
layout; revision 2 retains two after complete revalidation. A frozen prior
source comparison over ten closely related two-stall variants checks the
behavior and its passing controls. These are development constructions, not
independent surveyed sites or evidence of global maximum capacity. See the
[repair receipt](verification/road_subset_repair_20260927.json).

Revision `ladder-conflict-repair-3` limits that fallback to layouts where the
number of already complete journeys is at least the number of failed
journeys. When most stalls lack a road leg, the failure is more likely shared
road geometry than an isolated bad stall. The repair report now gives the
entrance-side reachable count, exit-side reachable count and same-stall
intersection, plus `road_pruning_not_attempted` when failed stalls outnumber
complete journeys. It does not accept the candidate in that case.

Revision `ladder-conflict-repair-4` removes that numerical cutoff: it could
reject a valid subset simply because two failed stalls surrounded one fully
reachable stall. Each failed journey must still have a pose-graph-proven
missing road leg, all other final gates must pass, and locked stalls and the
retention floor remain binding. Repair deletes one failed stall per round to
allow other paths to recover. On the last available recheck opportunity, if
multiple such failed stalls remain and the already passing subset satisfies
the retention floor, it removes those failed stalls together and runs every
final check again. The report identifies these bulk removals and preserves
each round's road-validation counts. An exhausted budget or a failed recheck
never produces an accepted layout. The fixed-skeleton subset is not a proof
of maximum site capacity. The [revision 4 receipt](verification/road_bulk_repair_20260927.json)
compares archived v3 and current source on constructed and historical
experimental cases, then checks the full twelve-case synthetic search corpus.

### 2026-09-12 qualification

Runtime commit `ae4efc1`; corpus runner/check-out `bc4317b`. Full regression:
**570 passed in 1079.11 seconds**, combined coverage **84.11%**, unchanged minimum
**80%**. Ruff, wheel and sdist builds pass. A new external installed wheel under
`python -I` reproduces 12/12 journeys with real CP-SAT (objective/bound 12/12),
matching source modules, consistent report/review identities and verified output
hashes. Explicit greedy mode in that wheel also retains 12/12, reported as a
heuristic with no optimality bound.

The fixed corpus completed **24/24 executions with zero errors/timeouts**.

| Fixed ladder case | Candidate stalls | Road coverage without repair | Accepted stalls after repair | Repeated result |
| --- | ---: | ---: | ---: | --- |
| Development rectangle | 30 | 0/30 | 12, all journeys pass | 3/3 |
| Deeper rectangle | 50 | 0/50 | 20, all journeys pass | 3/3 |
| L-shaped case | 69 | 0/69 | 27, all journeys pass | 3/3 |
| Rectangle, minimum retained count 30 | 30 | 0/30 | Rejected; minimum not weakened | 3/3 |

Each case's repeated layout identities match. Repair medians were 20.19, 25.75,
37.01 and 3.89 seconds respectively; these are descriptive measurements on a
shared host, not isolated latency or whole-site solve guarantees. This is a
selection-for-feasibility result: fewer stalls are retained, with unchanged
dimensions and margins. The candidate counts are not valid parking capacities.

Evidence: [compact qualification receipt](verification/dense_repair_20260912.json),
`output/verification/dense-repair-20260912/corpus/summary.json`, individual cell
records in the same directory, `installed-wheel.json`, and `cli-check.json`.

Tests cover occupied-neighbor attribution, static obstacles, incompatible locks,
retention floor, expired time/round budgets, missing optimizer fallback, invalid
input, default-off behavior, and complete retained-stall journey validation.

The pre-existing v0.5 1152-cell matrix remains pinned to detached `9cca1da` and
its installed wheel. It is separate evidence and cannot qualify this new repair
implementation. Current runs share the host; timings are descriptive rather
than isolated-host latency claims.

## Next boundaries

This first loop only changes which fixed-geometry stalls are kept. Repositioning
roads or stalls, using alternative parking motions to avoid dropping stalls,
repairing road-junction failures, and testing against human layouts remain later
work. A learned conflict is evidence for the tested motion, not proof that every
possible motion between those stalls must fail.
