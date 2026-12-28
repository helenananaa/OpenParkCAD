# Generation quality characterization

Ten initial synthetic geometries frozen on 2026-09-26 before the next search changes.
They reuse the audited passenger-car and stall specifications, but change the
parcel geometry, entrance placement and obstacle arrangement. They are not
surveyed sites, human CAD comparisons, or independent samples of real demand.

| Split | Cases | Purpose |
| --- | --- | --- |
| Development | offset_left, clipped_corner, tapered, interior_obstacle | Diagnose failures and design improvements |
| Holdout | offset_right, rear_notch, two_obstacles, oblique_parcel | Evaluate the frozen change without tuning to these outcomes |
| Negative | too_narrow, gate_barrier | Retain rejection for insufficient ladder width and blocked entry to the interior |
| Holdout v2 | fresh_oblique47, fresh_taper113 | Frozen before the access-edge tie fix; new parcel dimensions, entrance positions and oblique headings |

Positive geometries are characterization cases: a rejected result is recorded,
not silently excluded or declared physically impossible. Holdouts are exhausted
as independent evaluation evidence if their results are used to tune subsequent
changes; new holdouts should then be frozen. The two negative controls concern
the supported ladder search, not a proof about every possible parking layout.

The initial `oblique_parcel` case was consumed for diagnosing an access-edge
roundoff defect. It is now a development regression for that change, even though
its frozen input and original split metadata retain their historical labels.
The two v2 cases were added before implementing that fix; they were not part of
the initial ten-cell baseline and have no measured pre-fix outcome. Do not report
them as paired before/after improvements.

All cases share a 120-second outer budget, 60-second repair/road budgets, four
full candidate evaluations, two shortlisted base skeletons, and three maximum
parallel aisles. Complete site-interior vehicle journeys, occupied-neighbor
repair and unchanged 2.5 by 5 metre stalls are required. The selector requests
CP-SAT; each candidate's actual backend and fallback remain in its report.
Spacing search continues within the budget rather than stopping at the first
improvement. Exact fixture bytes are pinned by the manifest SHA-256 hashes.

Run from the repository's editable environment:

```powershell
.venv/Scripts/python.exe tools/benchmark_generation_quality.py --out output/quality-run
```

`--case ID` selects a case (repeatable), and `--repeats 3` repeats each case.
The parent archives source and fixtures even for an uncommitted worktree, checks
their hashes before and after every isolated worker, and imposes a 180-second
hard worker timeout. Use a fresh output directory for each run. Do not edit the
archived computation sources or fixtures while a run is active.

`plan.json`, `source.zip`, cell reports, `progress.json` and `summary.json` retain
the evidence. Worker errors, timeouts, and negative-control violations make the
runner fail. A successful runner exit only means the characterization completed;
it does not mean every positive case produced a usable layout.

The measured scope is the parallel-ladder search with an empty incumbent and
complete vehicle checks. It deliberately excludes legacy generation and CLI
export time. Report this scope when comparing results. Shared-host times are
descriptive; repeated isolated runs are needed for a latency claim.
