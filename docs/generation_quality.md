# Verified generation improvements

Current evidence snapshot: [local closeout, 2026-10-03](verification/generation_quality_closeout_20261003.json).
The current 271-input source matches the frozen qualification with 1087 passing
tests, 84.88% combined coverage, 37 installed contracts and 76 actual source/wheel
CLI calls. All 70 accepted exports passed complete physical gates and independent
DXF/SVG/review/manifest verification; six rejected calls published no official
outputs. These retained results cover synthetic inputs, including rigid copies.
The closeout rechecks their hashes and test identities; it does not rerun the
whole corpus. Isolated lateral/viewer proposals remain incomplete and unintegrated.

The opt-in parallel-ladder search can now recover useful layouts on rear-notched
parcels and handle entrance connections that are slightly offset from a parking
aisle. Arbitrary-angle input no longer relies on a world-axis bounding rectangle.
These changes expand a bounded template search; they do not solve arbitrary road
networks or prove the maximum capacity of a site.

## What the search does

For each proposed axis, aisle count and cross-aisle policy, the generator tries
the full road depth first. If the skeleton fails validation, it tries up to four
shorter terminal stations derived from usable-boundary vertices, longest first.
It retains the first valid station for that combination. Full-depth candidates
are admitted before shorter fallback candidates so a high heuristic score cannot
displace an established full-depth seed before vehicle checks run.

Coincident throat/aisle junctions share a node. Offset overlapping pavements have
explicit merge/diverge movements; separated roads get no direct connection.
These graph declarations still require complete physical vehicle validation.
Spacing variants preserve a shortened terminal while keeping vehicle dimensions,
road widths, stall sizes, margins, hard exclusions and requested checks intact.

The search remains opt-in through `optimization.road_network`. See
[spacing search](spacing_search.md) for its input options and
[occupied-stall repair](dense_repair.md) for subset selection. Require
`constraints.road_traversal.enabled` for complete entrance/parking/exit evidence.
An accepted count describes only the retained stalls; unassessed candidates do
not establish an upper bound.

The spacing search also supports explicit stall-start phases, which shift the
parking-bay grid along an unchanged aisle by fractions of a stall width. The
initial implementation defaulted to zero phase; the latest default is
`[0, 0.5, 0.75]` when spacing search is enabled (see the latest qualification
at the end of this document). In five matched, previously used synthetic cases,
the opt-in phases increased fully checked accepted capacities from 18 to 23,
36 to 42, 50 to 56, 42 to 48, and 48 to 53 under identical seven-evaluation
and 180-second limits. Both negative controls remained rejected, and a separate
12-case default-configuration run retained prior official outcomes and layout
identities. See the [source-frozen phase receipt](verification/stall_phase_search_20260927.json).
This evidence does not establish a site-global optimum or real-site quality.
With raw-module-count candidate priority, the same five gains are now reached
within four full evaluations rather than needing five to seven. The explicit
zero-phase path retains its previous schedule and reproduced all twelve prior
official outcomes and identities. The [four-slot comparison](verification/phase_priority_search_20260927.json)
and [six pre-registered synthetic perturbations](verification/phase_priority_perturbations_20260927.json)
record four additional gains, two ties and no regressions in those perturbations.
Raw module counts only order candidates; complete checks still decide promotion.
The earlier phase-search source passed [736 full-suite tests](verification/stall_phase_full_regression_20260927.json)
with 84.45% combined coverage. Its [local development wheel](verification/stall_phase_wheel_20260927.json)
reproduced the 23-stall rear-notch phase result and its 23 complete journeys;
DXF/SVG/report consistency passed while human review remains `not_reviewed`.
The earlier priority-search [local wheel](verification/phase_priority_wheel_20260927.json)
matches 61 package files and four schemas, imports from an isolated target,
and reproduces the same 23-stall, 23-journey source result with consistent
DXF/SVG/report geometry.
The priority-search [full regression](verification/phase_priority_full_regression_20260927.json)
passed 737 tests with 84.49% combined line/branch coverage; 222 frozen inputs
matched after the run.
The later [module-side catalog audit](verification/module_side_split_catalog_20260927.json)
removed mixed left/right modules while retaining selected stall objects and
their historical order in 160 synthetic candidate/backend comparisons. The
[search comparison](verification/module_side_split_search_20260927.json)
preserves both negative rejections and eight positive official identities in
one bounded corpus run; two other positives hit the 120-second repair budget
and fell back to fewer stalls. Sequential old/new rechecks recovered their
prior capacities and identities, but this does not establish timing stability.
The [current full regression](verification/module_side_split_full_regression_20260927.json)
passed 738 tests with 84.48% combined line/branch coverage and 222 frozen
inputs unchanged. The [local installed wheel](verification/module_side_split_wheel_20260927.json)
matched 61 package files and four schemas and reproduced a 23-stall,
23-complete-journey source layout with consistent DXF/SVG/report geometry.

## Read the result

In `layout_search.road_network_search`, inspect:

- `counts.terminal_attempts`: shorter stations attempted during base generation;
- `counts.terminal_fallback_retained`: shortened base skeletons admitted after
  the base cap, before spacing expansion;
- each candidate's `terminal_u`: its shortened terminal position in metres along
  the candidate axis from the entrance origin, or null for the original depth;
- `counts.verified`, `counts.incomplete`, candidate repair/failure records and
  the configured time and full-evaluation limits.

`budget.exhausted` can mean a time limit, an evaluation-count limit, or incomplete
validation. A run that spends less than its configured seconds may still have
used every evaluation slot. More generated candidates do not automatically mean
a better result under the same budget.

`budget.exhaustion_reasons` now separates the causes (more than one can apply):

| Value | Meaning | Relevant next adjustment |
| --- | --- | --- |
| `full_evaluation_limit` | Remaining candidates were not started because every evaluation slot was used. | Increase `max_full_evaluations`. |
| `refinement_time_limit` | The outer search or spacing expansion reached its deadline. | Increase `refinement_budget_seconds`. |
| `repair_time_limit` | A candidate's repair reached its effective time limit. | Check both repair time and the outer deadline. |
| `repair_round_limit` | Repair exhausted its allowed conflict-learning rounds. | Increase repair `max_rounds`. |
| `road_traversal_incomplete` | Requested vehicle journeys were not completely assessed. | Inspect that candidate's road-validation budget and failure record. |
| `repair_incomplete` | Repair was unfinished without a recognized limit reason. | Inspect its recorded reason before changing settings. |

`counts.attempted_evaluations` counts started candidates, including unfinished
ones. `counts.fully_evaluated` excludes incomplete road checks and repair, and
excludes candidates skipped after the first improvement. Candidate rows carry
their own `budget_reasons`. Stopping after an improvement alone is not budget
exhaustion. Larger limits may help but do not guarantee a better layout; none of
these fields proves global optimality.

The separate `road_traversal_validation.pose_graph` describes the sampled,
directed vehicle-pose graph. When `entry_to_exit_reachable` is false, no stall
has a complete supported journey, even if the coarser traffic graph reports
connected pavement. A true value does not approve any stall; the individual
journeys and final layout gates remain authoritative.

The current pose-graph change passed 90 targeted road regressions, followed by
27 repair/report checks after adding the explanation to candidate records.
On the frozen `fresh_taper113` input, the accepted result remains 60 stalls with
60 complete journeys and the same layout identity; the blocked-gate control is
still rejected. See the [pose-graph receipt](verification/road_pose_reachability_20260927.json).
The earlier full-suite coverage and installed wheel predate this change.

Road-path search now excludes parking-motion edges for every stall. The target
stall's inbound parking and outbound parking motions are inserted exactly once
between its two road legs. This prevents a road route from taking a shortcut
through another occupied bay. Pose-graph diagnostics check an entrance approach
and an exit departure for the **same** stall; they do not substitute for its
complete journey. On fresh frozen runs, `rear_notch` (18), `oblique_parcel` (54)
and `fresh_taper113` (60) retained their previous fully checked capacities and
official object mappings, while their validation identities changed with the
template revision; `gate_barrier` stayed rejected. The
[road-route receipt](verification/road_route_separation_20260927.json) records
the exact source, tests and output hashes. Results are synthetic; there is no
matched runtime speedup claim.

The reporting change passes **56 search, spacing and repair regressions**, including
seven deterministic limit/counter cases. A fresh synthetic rear-notch run retains
the same 18-stall layout identity and reports `full_evaluation_limit` after four
attempts; the gate-barrier control remains unaccepted with no budget exhaustion.
See the [search-budget receipt](verification/road_search_budget_20260926.json).

## Synthetic evidence, 2026-09-26

Every count below has complete retained-stall journey coverage. Each latest case
has one recorded characterization run, not a repeated reliability estimate.

| Synthetic site | Earlier accepted stalls | Latest accepted stalls |
| --- | ---: | ---: |
| Entrance offset left | 21 | 42 |
| Clipped corner | 36 | 36 |
| Tapered parcel | 36 | 50 |
| Interior obstacle | 22 | 48 |
| Entrance offset right | 24 | 48 |
| Rear notch | 0 | 18 |
| Two obstacles | 39 | 39 |
| Oblique parcel | 0 | 54 |
| 47-degree oblique parcel | 36 | 36 |
| 113-degree tapered parcel | 28 | 60 |
| Too narrow / entrance barrier | Rejected | Rejected |

The first eight references and negative controls come from the initial
[baseline receipt](verification/generation_quality_20260926_baseline.json).
The two extra rotated references come from the later
[frontage receipt](verification/frontage_rotation_20260926.json). These compare
cumulative improvements, not isolated effects of a single algorithm change.

The latest evidence combines the complete twelve-case
[terminal run](verification/terminal_search_20260926_before_admission_fix.json)
with a [six-case corrective rerun](verification/terminal_search_20260926_admission_merge.json).
The other six have unchanged base and expanded candidate identities and order.
This is not a new twelve-case execution after the corrective changes. The first
terminal run exposed two regressions; both were fixed and retested. Cases used
to diagnose those regressions are development cases despite historical holdout
labels. There is no human CAD reference or surveyed-site qualification here.

Each case uses two base skeletons, at most four full evaluations, a 120-second
refinement budget and 60-second road/repair limits. Workers have a 180-second
outer timeout. Remaining incomplete candidates are disclosed; several runs
reach these limits. Shared-host timings are descriptive.

## Generate and inspect a complete delivery

With the optimizer extra installed, this complete synthetic input exercises the
new concave-parcel fallback:

```powershell
.venv/Scripts/python.exe -m openparkcad solve tests/fixtures/generation_quality/rear_notch.json --out output/notch/layout.dxf --preview output/notch/layout.svg --report output/notch/report.json --review-bundle output/notch/review.json --delivery-manifest output/notch/manifest.json
.venv/Scripts/python.exe tools/verify_generation_delivery.py --input tests/fixtures/generation_quality/rear_notch.json --manifest output/notch/manifest.json
```

The current CLI check produced 18 stalls with 18 complete journeys. Verification
matched all 24 DXF road/stall objects, DXF trajectories, SVG stalls and SVG
trajectories to the official review geometry. It also checked input/output hashes
and report identities. The verifier supports metre-coordinate output, not restored
source coordinates; it checks delivery consistency rather than rerunning vehicle
feasibility or granting human approval.

The pre-road-recheck-reuse milestone passed **705 tests in 1089.56 seconds**, with
**84.35% combined line/branch coverage** against the unchanged 80% requirement.
Ruff passes for the package, tests and tools. Tested code, test and fixture hashes
match the frozen snapshot. See the [full regression receipt](verification/generation_quality_final_20260926.json).
That milestone's [development wheel](verification/generation_quality_wheel_20260926.json) also
passes independent-directory import and a complete 18-stall solve/export check;
its layout identity matches the source CLI result. This is a local development
qualification, not a published release or a live browser-interaction signoff.
The later invocation-local road-check reuse change is characterized separately:
on one fixed synthetic 20-stall layout, three alternating fresh-process pairs
reduced median complete road-validation time from 8.19 to 6.91 seconds (15.7%).
The complete reports, including trajectories, match after excluding elapsed time.
Final road-piece checks fell from 544 to 125; all 40 parking-piece checks remained.
This measures full road validation, not an end-to-end layout search or general
real-site speedup. The earlier wheel does not contain this subsequent change.
All **88 targeted road, journey, constraint and export regressions pass** (84.10 s),
including five new reuse/isolation/differential cases. See the
[road-recheck receipt](verification/road_recheck_reuse_20260926.json) for exact
source hashes, raw timings and frozen artifacts. Full-suite coverage and wheel
qualification for this subsequent change have not been rerun.
See the [development record](product_quality_goal.md) for detailed results,
remaining work and explicit evidence boundaries.

The subsequent road-route refinement excludes all stall parking transitions
from both road legs. Only the target stall's own parking motion joins those
legs. The graph prefilter now asks whether the *same* stall has an approach
from an entrance and a departure to an exit, and the traversal template
revision was `orthogonal-tangents-scoped-exclusions-4`. Historical traversal
identities therefore cannot stand in for a check under that rule. See the
[road-route receipt](verification/road_route_separation_20260927.json) for the
current targeted regressions and frozen synthetic results. The older full-suite
and wheel evidence above predates this change. A current-source rear-notch CLI
delivery verified DXF/SVG/report consistency for all 18 stalls under the new
identity; its manifest still records human review as `not_reviewed`.

The 2026-09-27 revision, `orthogonal-tangents-scoped-exclusions-5`, also uses the
directed pose graph to skip per-stall shortest-path searches when that stall
lacks an entrance-side approach or exit-side departure. It lists the reachable
stall IDs in `road_traversal_validation.pose_graph`. This is a necessary
prefilter only; every eligible stall still runs complete path and swept-body
checks. See the [per-stall reachability receipt](verification/pose_per_stall_20260927.json).
The 117 targeted regressions pass. A frozen synthetic rerun retained 18/18,
54/54 and 60/60 accepted stalls/complete journeys on the three positive
cases, with the blocked-gate control rejected. The current-source 18-stall
CLI delivery also passes artifact consistency checks. The 113-degree case
still exhausted its 120-second budget; no end-to-end speedup is established.
The current working tree then passed **721 full-suite tests** with **84.45%
combined line/branch coverage** against the 80% project gate; 220 frozen
input hashes remained unchanged. See the
[current full-regression receipt](verification/pose_per_stall_full_regression_20260927.json).
The [current development wheel](verification/pose_per_stall_wheel_20260927.json)
matches 61 package files and four schemas, imports from an isolated install
target, and reproduces the source CLI's 18-stall delivery identity with DXF/SVG
verification. This is local development qualification using existing
dependencies, not a published release, clean-machine installation, real-site
qualification or human approval.

Repair revision `ladder-conflict-repair-2` can also salvage a fixed-skeleton
layout when only some stalls lack a proven entrance-side or exit-side road leg.
It drops one unlocked failed stall per round, respects the retention floor and
rechecks all final gates before acceptance. A constructed three-stall layout
recovers two completely checked stalls where the previous repair rejected the
whole layout. In the five-case frozen synthetic search rerun, existing accepted
capacities remained 18, 39, 54 and 60; the blocked-gate control stayed
rejected. The existing corpus triggered zero road-pruning events, so this is a
local repair capability without measured capacity lift in those search cases.
The 107 distinct targeted tests pass. See the
[road-subset repair receipt](verification/road_subset_repair_20260927.json).
The above full-suite and wheel qualification predate this repair change.

On an experimental 52-stall lateral translation of `two_obstacles`, parking
repair retained 20 stalls, but only three had both directed road legs.
Revision `ladder-conflict-repair-3` reports entrance reach (13), exit reach
(10) and same-stall overlap (3), and skips futile individual road pruning when
failed journeys outnumber complete journeys. The candidate remains rejected;
this diagnostic identifies a shared road-geometry bottleneck, not a capacity
gain. See the [shared-road diagnosis](verification/shared_road_diagnosis_20260927.json).
The current 109 targeted tests pass; a four-case frozen synthetic rerun keeps
official layouts at 18, 39 and 60 fully checked stalls with the blocked-gate
control rejected. No shifted candidate was promoted.
The current source then passed **727 full-suite tests** with **84.40% combined
line/branch coverage**, and all 220 frozen inputs matched after the run.
See the [full-regression receipt](verification/shared_road_full_regression_20260927.json).
The [local development wheel](verification/shared_road_wheel_20260927.json)
matches the current package and schemas, imports from an isolated target, and
reproduces the current source corpus's 18-stall `rear_notch` journey identity
with verified DXF/SVG/report geometry. These are local and synthetic checks;
real-site and human CAD qualification remain open.

The subsequent [short-terminal probe](verification/short_terminal_probe_20260927.json)
checked seven boundary-derived skeletons omitted after valid full-depth
seeds on two consumed synthetic fixtures. The best fully checked shorter
layouts had 8 versus 18 official stalls (`rear_notch`) and 11 versus 39
(`two_obstacles`). This does not support adding those extra candidates to
the bounded search on these fixtures; it does not rule out gains on other
sites.

The current [candidate-diversity revision](verification/search_diversity_20260927.json)
interleaves spacing trials across base skeletons under the unchanged full
evaluation cap. A constructed synthetic site and three previously frozen
positive sites each moved from one fully evaluated base to two without
changing their accepted layout identities or capacities; the blocked-gate
control remained rejected. This shows broader checked search coverage,
not a capacity lift or proof of a global optimum. A general-junction-turn
probe did not restore the known disconnected road candidate and was not
integrated.
Seven additional frozen synthetic sites were replayed against archived old
source and current source; all kept their accepted complete-journey capacities
and official layout identities. The full ten-positive, one-negative comparison
therefore shows no observed capacity regression or lift on that consumed
corpus, while independent real-site evaluation remains outstanding.
The current tree then passed [729 full-suite tests with 84.47% combined
coverage](verification/search_diversity_full_regression_20260927.json), with
222 frozen inputs unchanged. The [local development wheel](verification/search_diversity_wheel_20260927.json)
matches current package files and schemas, imports from an isolated target,
and produces a verified 18-stall `rear_notch` delivery. Neither check supplies
real-site or human CAD acceptance.

Repair [revision 4](verification/road_bulk_repair_20260927.json) can retain
a fully checked road-reachable subset even when failed stalls outnumber
passing journeys. It removes proven unreachable stalls together only on the
last available recheck opportunity, then runs every final gate again.
Constructed three-stall and historical experimental shifted layouts recover
1/1 and 3/3 complete journeys respectively. The shifted geometry is not in
default search. A twelve-case frozen synthetic rerun kept all ten official
positive capacities and identities, rejected both negative controls and
triggered no road pruning in evaluated search candidates. This demonstrates
local repair capability without a measured default-search capacity gain.
The current source passes [730 full-suite tests at 84.47% combined
coverage](verification/road_bulk_full_regression_20260927.json) with 222
frozen inputs unchanged. Its [local development wheel](verification/road_bulk_wheel_20260927.json)
matches current package files and schemas, imports from an isolated target,
and reproduces a verified 18-stall `rear_notch` delivery. Real-site and human
CAD qualification remain open.

The subsequent road-connection search revision first limits parking-to-road
pose connections to 12 m on ladders of at least 20 stalls. Complete journey
validation is still required for every stall; a failed or incomplete local
attempt falls back to the original 22 m connection graph within the same time
budget. The [synthetic comparison](verification/road_local_search_20260927.json)
retains all ten positive capacities and official identities against previously
verified results, with both negative controls rejected. A two-repeat ABBA
comparison shows a lower elapsed time for `offset_right` and two 60-stall
results for `fresh_taper113` where the old source produced 28 and 60. These
are bounded, shared-host observations; independent site quality and human CAD
acceptance remain unverified.

The current source passed [739 full-suite tests at 84.40% combined
coverage](verification/road_local_full_regression_20260927.json) with 223
frozen inputs unchanged. Its [local installed wheel](verification/road_local_wheel_20260927.json)
matches the source's 61 package files and four schemas and reproduces a
verified 23-stall, 23-complete-journey `rear_notch` delivery. This is still
local development and synthetic evidence, without human CAD approval.

The subsequent swept-obstacle broad phase skips exact obstacle buffering only
when tolerance-expanded axis-aligned bounds cannot intersect the conservative
vehicle envelope. The [frozen comparison](verification/swept_bounds_search_20260927.json)
keeps all twelve synthetic outcomes, ten positive capacities and identities,
and complete road coverage unchanged. A two-repeat 48-stall direct comparison
preserves the full pose graph and journey transition IDs while taking about
22–24 seconds versus 27–29 seconds before the change. These shared-host
timings are local evidence, not a general speed or real-site quality claim.

The current source passed [746 full-suite tests at 84.49% combined
coverage](verification/swept_bounds_full_regression_20260927.json), with 224
frozen inputs unchanged. Its [local installed wheel](verification/swept_bounds_wheel_20260927.json)
matches 61 package files and four schemas and reproduces a verified 23-stall,
23-complete-journey `rear_notch` delivery. Human CAD review remains open.

When spacing search is enabled and its phase list is omitted, the default
now proposes stall-grid phases `[0, 0.5, 0.75]`; explicit `[0]` keeps the
old zero-phase-only search. The [frozen twelve-case comparison](verification/phase_default_search_20260927.json)
found six positive capacity gains of 2–6 fully verified stalls, four ties and
two negative controls still rejected under the same four-evaluation,
120-second budget. Candidate ranking remains a heuristic, omitted variants
remain unassessed, and these used synthetic sites do not prove real-site
quality or global optimality.

The default-phase source passed [748 full-suite tests](verification/phase_default_full_regression_20260927.json)
on 2026-09-28 at 84.56% combined line/branch coverage, with 224 frozen inputs
unchanged. Both default phases and explicit `[0]` preserve the tested first-three
cross-skeleton candidate coverage. Its [local installed wheel](verification/phase_default_wheel_20260927.json)
matches 61 package files and four schemas and reproduces the 23-stall,
23-complete-journey rear-notch identity with consistent DXF/SVG/report geometry.
This is a local development qualification using existing dependencies;
human review remains `not_reviewed`.

## New synthetic shape characterization (2026-09-28)

The [v3 shape corpus](../tests/fixtures/generation_shapes_v3/README.md) adds eight
inputs frozen before measuring this iteration. The benchmark accepts `--manifest`
and archives custom manifests and referenced inputs, with drift detection before
and after each isolated worker. Twenty-four targeted corpus/tool regressions
passed, including changed-manifest and changed-input rejection during a worker.

Under the existing four-evaluation, 120-second budget, the results were:

| Synthetic shape | Fully checked retained stalls |
| --- | ---: |
| Left step | 12 |
| Right step (mirror) | 12 |
| Deep rear courtyard | No accepted layout |
| Central pillar | 22 |
| Offset neck | 36 |
| Rotated taper (23 degrees) | 50 |
| Narrow strip (negative control) | Rejected |
| Blocked gate (negative control) | Rejected |

All five accepted layouts have complete retained-stall journey coverage.
The courtyard rejection and the taper's 50-stall identity each reproduced once.
The courtyard's four assessed catalogs were empty, despite using less than one
second; this is a search/model limitation, not a time-budget result.

Six manually proposed courtyard diagnostics widened the inter-aisle gap to
6 or 8 metres, used three stall phases, and placed an entry-end terminal at
46 metres. All produced 22–24 raw bays with passing parking motions, but none
passed complete road traversal: zero bays had both road legs and the entrance
could not reach the exit through the supported directed pose graph. These
counts are not accepted capacities, and the diagnostics were not integrated.
The next algorithm work is supported turnaround geometry and directional road
connections in side-wing layouts, rather than simply adding raw bays.

See the [source/artifact receipt](verification/generation_shapes_v3_20260928.json).
All 64 runtime inputs still match the preceding full-regression snapshot; this
iteration changes the benchmark, fixtures and tests, and does not claim a fresh
full suite or a new wheel. These are correlated synthetic shapes with reused
vehicle/settings, no human CAD reference and no site-global capacity oracle.

## Paired side-wing circulation (2026-09-28)

The deep courtyard failure above prompted a concrete road-topology change.
When the retained shortened catalogs are empty, an additional bounded proposal
places two outside parking roads and two inside return lanes, with far-end
connections contained in the side wings. All roads retain the configured width.
The offsets use the usable boundary and resolved minimum rear-axle turning
radius, and parking-aisle and skeleton caps remain enforced. Existing nonempty
catalogs retain their candidates. Spacing variants rebuild the entire loop
topology and retain their phase/gap provenance.

The first source-frozen automatic run retained 17 courtyard stalls with 17
complete journeys under the unchanged four-evaluation/120-second budget.
A second prototype run matched that identity; its other 15 accepted synthetic
cases kept their prior identities and all four negative controls stayed rejected.
The final source subsequently added the one-parking-aisle cap guard. Its
[twenty-case comparison](verification/side_wing_loop_search_20260928.json)
reproduced the 17-stall courtyard recovery, all 15 other accepted identities,
and all four negative rejections.
Thirty-one targeted regressions passed after that guard, and a separate 23-degree
courtyard integration check passed complete vehicle validation. These are local
synthetic checks and do not establish a site-global optimum or field performance.

The final source passed [767 full-suite tests](verification/side_wing_loop_full_regression_20260928.json)
with 84.47% combined line/branch coverage against the 80% requirement; all 235
frozen inputs remained unchanged. Its [local installed wheel](verification/side_wing_loop_wheel_20260928.json)
matches 61 package files and four schemas and reproduces the source's 17-stall
courtyard identity with complete journeys. DXF, SVG, report and review geometry
agree; 25 DXF objects, 17 trajectory stalls and 17 SVG stalls were verified.
The [polygon comparison](../output/side-wing-loop-20260928/side-wing-comparison.png)
uses the archived earlier candidate and verified installed review geometry;
it is an illustration, not additional feasibility or human approval evidence.
Human review remains `not_reviewed`, and existing development dependencies were
reused rather than resolving a clean installation.

## Independent side-wing depths (2026-09-28)

The stepped mirror cases exposed a common-terminal limitation: a shallow wing
truncated the road in the deeper wing. `paired-side-wing-loops-2` tests up to
four boundary-derived stations separately for each side, checking the derived
pavement before composing the complete skeleton. A wider return road may also
serve parking; its role counts toward the configured parking-aisle cap. Exact
skeleton, occupied vehicle, road, site and engineering checks remain unchanged.
Reports expose both terminal stations, return offsets and parking-return IDs.

The shortlist retains its first nonempty incumbent, admits a loop only when its
greedy raw catalog is larger, and respects skeleton and parking-road caps.
Uniform valid loops retain their original geometry. For the asymmetric variant,
configured positive stall gaps and phases are first tested without moving the
road centers. Explicit phase `[0]` and disabled spacing remain respected.
This ordering matters under fixed budgets: the initial dense proposal retained
26 stalls, while a moving-road 40-stall proposal was correctly rejected when
its repair exceeded 60 seconds. The unchanged-road clearance proposal completes
all checks instead of turning an incomplete result into a capacity claim.

The final [source-frozen twenty-case comparison](verification/asymmetric_wing_search_20260928.json) uses the same four-evaluation,
120-second limits and unchanged fixtures. Both stepped mirrors improve from
12 to 40 accepted stalls, each with complete retained-stall journeys. Rear notch
improves from 23 to 24 using the existing uniform loop proposal. The other 13
accepted identities are unchanged, including the 17-stall courtyard, and all
four negative controls remain rejected. Seventeen targeted regressions cover
independent endpoints, mirrored rotations, spacing, explicit phase controls,
actual parking-road caps, incumbent preservation and complete vehicle checks.

These are correlated, previously used synthetic cases with no human reference.
The bounded station and return-lane search does not establish arbitrary road
topology coverage, field quality, statutory compliance or a global optimum.

Coverage tracing exhausted the original budgets in the new complete-journey
functional test, leaving its valid 12-stall incumbent. That test now uses
300-second search/180-second repair headroom for instrumentation. The source
corpus and installed delivery retain the unchanged 120-second search/60-second
repair budgets. Functional instrumentation and product timing evidence are
qualified separately; the development algorithm is sensitive to compute cost.

The [full regression](verification/asymmetric_wing_full_regression_20260928.json)
passed 784 tests with 84.65% combined line/branch coverage; all 236 frozen inputs
matched after the run. Existing phase and terminal assertions were updated to
check the verified 24-stall uniform-loop gain and distinguish its 54 m terminal
from the ordinary ladder's 35 m terminal. Complete coverage, declared movements,
road width and rigid-transform checks remain in place.
The [isolated installed wheel](verification/asymmetric_wing_wheel_20260928.json)
matches 61 package files and four schemas and reproduces the source's 40-stall
stepped-left identity. DXF geometry covers 48 formal objects and 40 trajectories;
SVG, report and review geometry agree. Human review remains `not_reviewed`.
The [before/after illustration](../output/asymmetric-wing-20260928/asymmetric-wing-comparison.png)
uses archived official geometry and adds no independent feasibility proof.

Eight further authored geometries are frozen in
`output/wing-generalization-v2-20260928/manifest.json`, with schema/model checks
and an identical-input checkpoint of the preceding verified source. Width,
depth, gate position and one stall-strip obstacle vary. These cases reuse the
vehicle/policy and have no human reference or capacity oracle. Source comparison
runs are qualified in the
[paired comparison receipt](verification/wing_generalization_20260928.json),
separate from the completed regression. Both source archives and every input
matched their frozen hashes; the preceding 235-file snapshot and current
236-file snapshot remain unchanged. An initial editable-install import failure
was rejected by the checkout guard before algorithm execution. The successful
runs use identical added import-isolation harnesses in both snapshots, preserving
the original benchmark and algorithm bytes.

| Further synthetic geometry | Previous retained stalls | Current retained stalls |
| --- | ---: | ---: |
| Narrower 52 m parcel | 8 | 28 |
| Wider/deeper 72 m parcel | 24 | 56 |
| Shallower 46 m parcel | 0 (not accepted) | 22 |
| Deeper 76 m parcel | 30 | 42 |
| Inboard gate at 16 m | 31 | 31 |
| Outboard gate at 26 m | 12 | 41 |
| Deep parking-strip obstacle | 12 | 40 |
| Skinny 24 m deep wing | 12 | 12 |

Five accepted cases improve, one previously unaccepted case now passes, and
two official identities remain unchanged; no regression or execution error was
observed. Every accepted current layout passes all feasibility gates and has
complete road legs for every retained stall. The same four-evaluation,
120-second search and 60-second repair limits apply to both versions.

All current cases reach the evaluation-count limit. The deeper-76 case rejects
an incomplete dense 66-stall proposal at the repair deadline and retains its
fully verified 42-stall layout. It takes 118.75 seconds; the outboard-gate case
takes 117.88 seconds on this shared host. These single-run timings reveal
budget sensitivity, not a latency guarantee. The skinny-wing result remains
12 and does not establish a capacity bound. These cases are now used evidence;
future changes must describe them as regression cases rather than fresh holdouts.

## Obstacle growth reuse and excluded-wing diagnostics (2026-09-28)

The current implementation reuses exact sagitta-expanded obstacle geometry
within one occupancy instance, retaining immutable geometry references and
separating every expansion radius. Each call snapshots its ordered obstacle
set; replacement and excluded-stall changes cannot use stale obstacles. Plain
sequences keep the original path. The
[full regression](verification/motion_obstacle_reuse_full_regression_20260928.json)
passes 804 tests without skips, failures or errors at 84.53% combined coverage,
with 237 frozen inputs unchanged. Twenty new tests cover exact cached/uncached
evidence, rotations, translations, indices, exclusions and changed radii.

The [eight-case audit](verification/motion_obstacle_reuse_search_20260928.json)
records one initial count difference (deeper-76, 42→65) and seven preserved
official identities at unchanged budgets. A subsequent uncached repeat also
retains 65, so the initial difference is not an established cache-attributable
capacity gain. The
[audited ABBA repeats](verification/motion_obstacle_reuse_followups_20260928.json)
preserve one identical 65-stall layout in all four runs. Uncached times are
84.35/81.14 seconds and cached times 63.12/62.13 seconds, with descriptive means
82.74→62.62 seconds (about 24.3% lower). Two repeats on this one used case and
shared host do not establish a general performance or latency guarantee.

The [installed wheel](verification/motion_obstacle_reuse_wheel_20260928.json)
matches all 61 package files and four schemas and reproduces the same 65-stall
identity with 65 complete journeys. DXF/SVG/report/review/manifest geometry
checks pass, including 73 formal DXF objects and all 65 stall trajectories.
This is local verification with existing development dependencies, no
published release or human approval.

The [manual skinny-wing audit](verification/skinny_wing_manual_feasibility_20260928.json)
finds an excluded .65 m gap/.75 phase loop with 17 fully checked stalls versus
the formal product's 12. Its dense 21-stall proposal retains only 10. These two
manual results pass engineering, unchanged geometry and both road legs for
every retained stall; they are not integrated output or global capacity bounds.
The subsequent [28-case admission comparison](verification/unequal_wing_admission_search_20260928.json)
finds improvements 31→41 (inboard gate), 12→17 (skinny wing), and 39→42 (two
obstacles), with 21 unchanged identities, four rejected controls and no
regressions. The comparison uses already-used synthetic cases and unchanged
budgets. Twenty-eight supplemental rotation/cap contracts also pass.

The rule was integrated on 2026-09-29, with 28 portable contracts passing and
repository lint clean. It admits nonempty unequal-wing circulation proposals
without treating raw catalog size as a feasibility oracle. The first incumbent
and configured caps stay enforced; a previous second seed may be replaced.
New full regression is running on 240 frozen inputs; installed delivery
qualification remains pending. Earlier
804-test/cache-wheel receipts describe their frozen historical checkpoint and
must not be presented as qualification of this new generator.

## Integrated full-suite failure (2026-09-29)

The [preserved failed full-suite receipt](verification/unequal_wing_admission_failed_full_20260929.json)
records 831 passes and one failure at 84.63% combined coverage. Deep rear court
at zero rotation retains 11 valid stalls instead of the test minimum 15; the
check ran for 120.493 seconds. All 240 frozen inputs still match. Installed
qualification did not start. A single-case coverage-instrumented diagnostic
now records full candidate budget/repair/road evidence at unchanged product
budgets before deciding whether this is a deadline or functional regression.
The failed artifacts are retained and no passing integrated qualification is claimed.

## Courtyard deadline diagnosis and renewed qualification (2026-09-29)

The [diagnostic audit](verification/unequal_wing_admission_courtyard_deadline_20260929.json)
reproduces the coverage-instrumented 120-second outcome: 11 complete stalls
retained, while the 17-stall final road recheck expires and is not promoted.
With 300-second search/180-second repair functional headroom, the same
instrumented code completes 17 stalls in 135.36 seconds, with every selected
gate and both road legs passing and the same identity as the uninstrumented
reference. Coverage timings are not product latency measurements.

Only `tests/test_side_wing_loops.py` changes from the failed 240-input archive.
Its two rigid-transform functional checks receive this headroom while preserving
all geometry, minimum-capacity, complete-journey, provenance and vehicle assertions.
Production sources and the 120/60-second product budgets are unchanged. A new
832-case full qualification began at 20:00 in
`output/unequal-wing-admission-final-20260929`, followed by installed deliveries
only after a passing suite. Failed artifacts remain in the preceding directory.
No new full-suite or installed passing result is claimed yet.

## Second integrated qualification failure (2026-09-29)

The [second failed-suite receipt](verification/unequal_wing_admission_second_failed_full_20260929.json)
records 831 passes, one failure and 84.67% combined coverage over 832 tests
in 2541.84 seconds. All 240 frozen inputs still match. The prior courtyard
checks pass; the unchanged stepped-left asymmetric-wing functional check
retains a valid 26-stall layout against its minimum 35. It already uses
300-second search and 180-second repair headroom and took 189.519 seconds.
The failed suite does not establish the cause of the missed capacity.

Both failed archives remain intact; installed qualification has not started.
Serial diagnostics under the same immutable inputs now record the complete
search, repair and road reports for covered 300/180-second headroom followed
by uninstrumented unchanged product budgets. No test minimum or production
budget has been changed for this failure; no passing integrated qualification
is claimed. The goal remains active.

## Stepped-site serial diagnostics (2026-09-29)

The [audited diagnostics](verification/unequal_wing_admission_stepped_diagnostics_20260929.json)
complete under the same unchanged 240 inputs. The covered 300/180-second
configuration returns 40 complete stalls in 163.54 seconds, against 26 in the
failed full suite. This single passing repeat does not establish the cause
of that failure. The separate uninstrumented 120/60-second product run returns
12 complete stalls in 120.20 seconds: the 40-stall candidate expires in final
road validation at the repair deadline and is correctly rejected; the 26-stall
candidate also expires at the outer deadline. These are synthetic development
results under wall-clock limits, not stable capacity guarantees.

No gate or product budget has changed. The next step is to profile repeated
motion and road-validation work and address the measured bottleneck before
another full qualification, rather than treating a single passing repeat as
a fix. Both failed full-suite archives and all diagnostic reports are retained.

## Road connection reuse prototype (2026-09-29)

The [profile and isolated contract audit](verification/road_connection_reuse_profile_contracts_20260929.json)
records a product-budget profile under unchanged source: graph construction
uses 62.70 cumulative seconds, including 57.46 seconds in connection attempts
over a 120.53-second instrumented run. These overlapping profile durations
identify a hotspot; they are not uninstrumented latency measurements.

An isolated source snapshot now memoizes exact connection results within one
concrete occupancy validation, including the local-to-full graph fallback.
It keeps full states, family hints and tangent mode distinct, rejects different
occupancy/vehicle/policy contexts, and preserves every graph edge and later
journey recheck. No cross-layout or cross-repair cache is introduced.
41 connection/traversal/reachability contracts pass in 27.29 seconds, and
static checks pass. Only the prototype road-traversal source and its new
contract tests differ from the 240-input baseline. Production is unchanged.

A serial three-case before/after synthetic comparison is running in
`output/road-connection-reuse-20260929`, with frozen baseline/prototype imports,
the same harness and unchanged 120/60-second product budgets. Integration,
full qualification and installed delivery remain pending.

## Three-case connection reuse comparison (2026-09-29)

The [completed product-budget comparison](verification/road_connection_reuse_comparison_20260929.json)
retains identical complete layouts in all three used synthetic cases: stepped
left 40, deep rear court 17, skinny deep wing 17. All retained stalls have
both road legs. Baseline/prototype elapsed seconds are respectively
104.81/120.26, 93.28/79.06 and 89.32/95.73. These single-pair results have
mixed timing directions and establish no general speed or capacity gain.

Integration is held. A serial ABBA repeat now tests identical raw 41-stall
and retained 40-stall stepped-site geometry, recording complete road evidence,
backend call counts, CPU time and wall time. This separates geometry/evidence
equivalence and duplicate-work reduction from whole-search deadline outcomes.
It is a used synthetic diagnostic, not a new field or global-optimum benchmark.
Production sources, gates and budgets remain unchanged.

## Audited fallback reuse and integration (2026-09-29)

The [completed ABBA audit](verification/road_connection_reuse_repeat_20260929.json)
checks both exact 41-stall raw geometry and the same 40-stall retained layout.
All four road reports for each geometry match after removing only elapsed
and duration fields; status, every journey, geometry identity, policy and
road evidence match. On the fallback geometry, mean wall time is
38.54/27.09 seconds (baseline/prototype), mean CPU time 37.80/26.61 seconds,
and direct connector calls drop from 12352 to 8846 while tangent calls drop
from 22376 to 11188. Two repeats per lane on one used synthetic geometry
are descriptive evidence of reduced fallback work, not a general speed claim.
The single-attempt retained geometry has the same call counts and roughly
unchanged mean time (13.18/13.35 seconds). Earlier whole-search timings remain
mixed and their retained layout identities unchanged.

The audited `road_traversal.py` prototype and its 11 new contract cases are
now integrated byte-for-byte. All preceding source/test inputs remain unchanged
except that source file, and static checks pass. Physics, sampling, full journey
rechecks, test minima, test headroom and all product budgets are unchanged.
Production inputs are frozen again (241 files) in
`output/road-connection-qualified-20260929`. A serial qualification started
at 21:18: 42 targeted tests under branch coverage, then 843 full-suite tests
with the existing 80% coverage gate, then wheel byte checks and three installed
deliveries. Every stage stops on failure. None of these new passing results
is claimed until its receipt exists. Both preceding failed archives remain.

## Integrated covered contracts passed; full qualification running (2026-09-29)

The [integrated targeted receipt](verification/road_connection_reuse_targeted_20260929.json)
records 42 passing tests under branch coverage in 237.14 seconds. This includes
the preceding failed asymmetric-wing full-search check with its original
minimum 35 stalls and complete-journey, provenance and vehicle assertions;
its existing search/repair headroom and 60-second road policy remain unchanged.
All 241 frozen inputs still match. The targeted run has no skipped cases
and is distinct from the whole-suite 80% coverage gate.

The same serial process started the 843-case full branch-covered suite at
21:22. Installed deliveries remain gated on its success. No new full-suite,
installed package, overall speed, timing-independent capacity or field
qualification is claimed from this targeted result.

## New frozen synthetic inputs prepared (2026-09-29)

A [new input-freeze receipt](verification/synthetic_characterization_inputs_20260929.json)
records 12 purpose-designed synthetic stress inputs, seed 2026092923, with
all schema, model-parse, valid-boundary and obstacle-containment checks passing.
They cover offset gates, a clipped corner, taper, unequal steps, a rear notch,
entrance neck, side bite, one/two islands, separate entry/exit and an intentionally
blocked gate. Two cases also use oblique headings and large translations.
The shared vehicle/configuration template is explicitly recorded. These
inputs are unfamiliar to runtime evaluation but are designed with knowledge
of the algorithm; they are not independent field or unbiased population samples.

Case bytes and the current 241 algorithm/test inputs are frozen before
evaluation and before future tuning. No generated capacity, accepted layout
or negative-control rejection is claimed yet. Evaluation will follow the
current serial qualification, using identical inputs/harness and unchanged
120/60-second budgets against the preceding frozen source. Timeouts and
rejections will be retained alongside complete feasible outcomes.

## New characterization runner preflight (2026-09-29)

The [runner preflight](verification/synthetic_characterization_preflight_20260929.json)
verifies the 12 case hashes, a 240-input pre-reuse source snapshot and the
241-input integrated source snapshot. The source-isolated worker records
accepted capacity only after all requested gates, locks, full road coverage
and both road legs pass; it also records rejected or incomplete outcomes,
CPU/wall time, identities and budget reasons. A blocked-gate acceptance
is an explicit failure. Both lanes share the harness and 120/60-second budgets.

The serial runner requires the current full regression and installed delivery
qualification to succeed before starting; no evaluation process was launched.
It has a 180-second outer worker cap and stops with a preserved failure/timeout
record. Preflight confirms byte guards and harness syntax, not solve success.

## Connection-reuse full qualification failed (2026-09-29)

The [terminal full-suite receipt](verification/road_connection_reuse_failed_full_20260929.json)
records 842 passes and one failure in 843 tests, with 84.63% branch coverage.
All 241 frozen inputs remain byte-identical. The rear-notch five-evaluation
phase-promotion test returned a valid 18-stall layout against its required 23.
The installed wheel stage was not started. Exact covered and ordinary serial
diagnostics retain the original 120/60-second product budgets and all assertions;
the cause is not inferred from the count alone.

## Batch sweep construction integrated, qualification pending (2026-09-29)

The slower exact-envelope cache was rejected and preserved in its
[ABBA receipt](verification/sweep_envelope_reuse_comparison_20260929.json).
The separate batch-construction implementation passed
[137 isolated contracts](verification/batched_sweep_geometry_contracts_20260929.json)
and [ABBA checks](verification/batched_sweep_geometry_comparison_20260929.json)
with the same fully validated search identity and exact fixed-geometry road
proofs. Whole-search mean on the used rear-notch input was 74.18 versus 61.97
seconds; standalone road timing directions were mixed. This is no general
performance or fresh-site quality guarantee.

Main `swept_path.py` and its 61-case test module now match that audited prototype.
The new 242-input archive in `output/batch-geometry-qualified-20260929` runs
106 covered targeted cases including prior failures, then the 904-test full
suite and installed deliveries. All assertions, physical checks and product
budgets are unchanged. Full-suite failures stop immediately without qualifying
partial results. Installed delivery and frozen unfamiliar inputs remain pending.

The [106 covered targeted tests](verification/batched_sweep_geometry_targeted_20260929.json)
have now passed in 336.34 seconds with all 242 inputs unchanged, including
the preceding failure cases and both courtyard orientations.
The 904-case full regression is running. These targeted passes do not yet
qualify the integrated product or prove timing stability.

The [2026-09-30 full-suite receipt](verification/batched_sweep_geometry_full_regression_20260930.json)
now records 904 passes, no failures/errors/skips, and 84.59% combined line/branch
coverage in 2,126.31 seconds. All 242 frozen inputs remain unchanged. Previous
failure cases also passed within this full run. Wheel construction and target
installation completed; all three installed deliveries are being checked.
Unfamiliar-case evaluation remains gated on that delivery stage. The broader
product goal and synthetic evidence limitations remain unchanged.

## Dedicated exits integrated and qualified (2026-09-30)

The [current evidence index](verification/generation_quality_status_20260929.md)
records the completed preceding 912-test qualification, the frozen synthetic
comparisons and the newly integrated 246-input exit-connection snapshot.
The [algorithm and its bounds](dedicated_exit_connections.md) describe actual
exit ports, outbound one-way roads, unchanged acceptance gates and search
limitations. Twelve paired cases show no capacity regression; the separate
entry/exit case improves from zero to 62 accepted stalls. Five supplemental
cases produce three complete accepted layouts and two rejected outputs.
Full source CLI delivery preserves the 62-stall identity and passes export
geometry checks. The new 920-test regression has passed with no failures,
errors or skips and 84.68% combined line/branch coverage. Raw XML and receipt
artifact hashes were checked; all 246 inputs remain unchanged. All five
installed deliveries pass, retaining 41, 17, 42, 58 and 62 stalls. The
[independent terminal audit](verification/dedicated_exit_connection_qualification_audit_20260930.json)
checks raw tests, coverage, source archive, package/schema bytes, receipt
artifact hashes and complete report gates for source and installed deliveries.
This is a local unpublished development wheel and synthetic evidence only.

## Exit admission repaired, current qualification running (2026-09-30)

The preceding 920-test/installed qualification belongs to its archived
246-input source. Gate IDs exposed a missed-feasibility defect when two
narrow exits preceded a usable one. The audited isolated repair scans until
two connections succeed, preserving the road cap and all physical gates.
It restores the development case from zero to 62 stalls and passes 15
targeted contracts. Twelve synthetic regression pairs preserve every layout
identity and capacity; five reused multi-gate pairs preserve the three
accepted capacities and two rejected outputs. The exact 250-input source is
now integrated. Two complete source CLI deliveries retain 62 stalls each and
pass export audits and report gates. The 927-test suite has passed with zero
failures/errors/skips and 84.69% combined line/branch coverage. Raw XML,
receipt artifact hashes and all 250 frozen inputs were checked. Six installed
deliveries have passed, retaining 41, 17, 42, 58, 62 and 62 stalls. The
[terminal audit](verification/exit_gate_admission_qualification_audit_20260930.json)
independently checks source/archive and package/schema bytes, raw tests and
coverage, artifact hashes and all two source/six installed report gates.
This is a local unpublished development wheel with synthetic evidence only.
