# Generation quality evidence — 2026-09-29

The product-quality goal remains active. The exit-admission repair is
integrated and its current full regression and installed delivery have passed. The preceding
dedicated-exit connection snapshot passed full regression and installed delivery. The preceding
inward entry-station snapshot passed its full suite and installed delivery. The preceding
batch-geometry snapshot passed its full suite and installed delivery checks. All
available site evidence is synthetic; no human layout or real-site capacity
reference is available.

## Current qualification

The subsequent [occupancy-local geometry-check reuse](../geometry_check_reuse.md)
has a frozen profile and 229 complete targeted passes in an isolated 262-input
fork. Its [serial unchanged-budget clipped-corner ABBA](geometry_check_reuse_comparison_20260930.json)
completes with control capacities 80/72 and prototype capacities 80/80, equal
candidate order, and approximately 4.4% lower mean prototype time on this one
case. Large timing variation remains and prevents general stability claims.
The subsequent [31-pair reused synthetic comparison](geometry_check_reuse_site_comparison_20260930.json)
and [independent admission audit](geometry_check_reuse_site_admission_audit_20260930.json)
pass without capacity regressions, observed-floor failures or transform count
differences. Accepted cases rise from 23 to 26; five positive deltas include
two deadline-sensitive floors restored and three recovered feasible outputs.
Both shared-side outputs pass separate secondary-only both-leg checks. Main's 250
audited inputs remain unchanged; no product qualification is inferred from
these component contracts or one-case measurements.
Eight [additional prospective derived obstacle/wing/gate inputs](../prospective_wing_obstacle_stress.md)
were frozen and parsed before any cohort solve. Their sixteen serial outcomes
complete without pairwise capacity regression, but the obstacle rotation control
returns 12/17 stalls in both lanes. The independent admission audit fails,
blocking integration. A subsequent isolated 265-input rotation/fallback repair
passes twelve targeted contracts and both physical probes preserve 17 stalls
with independent audit. A serial 39-case synthetic corpus regression is now
running against historical capacity floors, without a paired timing claim.
These inputs are now observed development cases.
The nineteen-file review patch and
965-test/eleven-source-CLI/eleven-installed qualification are prepared but not
executed; main still retains the separate 927-test qualification.

The subsequent [geometric-seed repair](../geometric_seed_gate_choices.md)
remains isolated. Its 59 targeted contracts pass and eight physical probes
restore or preserve the expected wing/shared-gate capacities. The ninth probe
fails the clipped-corner floor, returning 72 after its 80-stall candidate hits
the original repair deadline. The
[failed admission audit](geometric_seed_gate_failed_probe_20260930.json)
preserves this result and verifies that all 250 main inputs remain unchanged.
The [matched diagnostic audit](geometric_seed_gate_timing_diagnostics_20260930.json)
records the same 72-stall deadline outcome on main and the prototype, equal
candidate order, and retained 86/74 stalls on the two remaining prototype
probes. Diagnostics do not erase failed admission; no 261-input full regression
or installed delivery is qualified.

The [exit-admission integration receipt](exit_gate_admission_integration_20260930.json)
records one production change, seven new tests and three fixtures, matching
all 250 inputs of the frozen prototype. Fifteen integrated targeted tests and
Ruff pass. Serial qualification has completed in
`output/exit-admission-qualified-20260930`: two full source CLI cases, all
927 tests with branch coverage and the unchanged 80% gate, followed by a
local wheel and six installed deliveries. The
[current full-suite receipt](exit_gate_admission_full_regression_20260930.json)
records 927 passes, zero failures/errors/skips and 84.69% combined line/branch
coverage, above the unchanged 80% gate. Raw XML suite time is 863.164 seconds.
XML counters, receipt artifact hashes and all 250 source inputs were
independently checked. The
[installed-wheel receipt](exit_gate_admission_wheel_20260930.json)
records 61 matching package files, four matching schemas and six verified
deliveries retaining 41, 17, 42, 58, 62 and 62 stalls. The
[independent terminal audit](exit_gate_admission_qualification_audit_20260930.json)
checks raw tests and coverage, source archive/bytes, wheel and installed
package/schema bytes, receipt artifact hashes, all two source and six
installed report gates, exact layout identities and per-stall entry/exit and
both-leg coverage. The wheel is local and unpublished and reuses development
dependencies; no human or real-site capacity reference is available. The preceding 246-input
qualification is retained as historical evidence.
Both full source CLI deliveries have completed with 62 stalls: the original
separate-entry/exit site and the usable-exit-third site. Export geometry and
identity audits pass; actual reports independently confirm all requested
gates, 62-stall road coverage and both-leg coverage. All 250 source inputs
still match the frozen manifest. The 927-test full regression has passed.

## Preceding dedicated-exit qualification

The [dedicated-exit integration receipt](dedicated_exit_connection_integration_20260930.json)
records three production changes, eight targeted tests and one fixture,
matching all 246 inputs of the audited frozen prototype. The eight tests and
Ruff checks pass on the integrated source. Serial qualification has completed in
`output/dedicated-exit-qualified-20260930`: source full CLI exit delivery,
all 920 tests with branch coverage and the unchanged 80% gate, followed by a
local wheel and five installed deliveries. The
[preceding full-suite receipt](dedicated_exit_connection_full_regression_20260930.json)
records all 920 tests passing, zero failures/errors/skips and 84.68% combined
line/branch coverage, above the unchanged 80% gate. The raw XML suite time is
874.273 seconds. XML counters, receipt artifact hashes and all 246 integrated
source inputs were independently checked. The
[installed-wheel receipt](dedicated_exit_connection_wheel_20260930.json)
records 61 matching package files, four matching schemas and five verified
deliveries with 41, 17, 42, 58 and 62 stalls. The
[independent terminal audit](dedicated_exit_connection_qualification_audit_20260930.json)
checks all 246 source inputs and their archive, raw XML and coverage,
receipt artifact hashes, wheel and installed package bytes, schemas, export
identities, and all source/installed report gates including per-stall entry,
exit and both-leg coverage. This is a local unpublished wheel reusing existing
development dependencies, with no human or real-site capacity reference.
Source full CLI exit delivery has completed with 62 stalls and matching road
coverage, exact accepted prototype identity, and verified export geometry.
All 246 integrated inputs still match the frozen qualification manifest.
The 920-test full regression has completed successfully.

Its [first audited paired result](dedicated_exit_connection_initial_20260930.json)
records zero accepted stalls for the 244-input baseline and 62 for the
246-input prototype on the development synthetic separate-entry/exit site.
All 62 stalls pass complete entry, parking and exit traversal, plus graph,
maneuver, site, engineering and operational gates. Vehicle and site inputs
remain unchanged. Thirty-five targeted contracts pass, including rotated
outward one-way direction and blocked-exit geometry. The prototype connects
declared exit-only gates to existing roads and derives one-way heading from
ordered centerlines rather than clipped polygon edges.

The [same 12 synthetic cases have completed serial comparison](dedicated_exit_connection_comparison_20260930.json)
at unchanged search/repair budgets against both frozen sources, under
`output/separate-exit-connection-20260930/comparison-results`.
All 24 worker exits pass. Accepted cases rise from 10 to 11; the sole
capacity gain is the separate-entry/exit site, zero to 62 stalls, with the
same accepted layout identity as its earlier isolated run. The other ten
accepted sites preserve capacity and exact layout identity, and both lanes
reject the blocked-entry control. Aggregate solver time is 437.14 versus
421.04 seconds in this single serial run, not a general speed claim.
The [34-site candidate inventory audit](dedicated_exit_connection_inventory_20260930.json)
confirms identical candidate IDs and order at 33 sites; only the site with
a dedicated exit changes its two retained skeletons as expected.
The initial result uses bounded road-network search from an empty layout;
full CLI, full regression and installed delivery have now qualified this
integrated snapshot within the recorded local scope. Neither the single result nor targeted contracts establish
optimal capacity, general speed or real-site quality. Main source retains
the archived preceding 244-input qualification as historical evidence.

Five further synthetic inputs are frozen before any solve in
`output/separate-exit-connection-20260930/exit-checks-manifest.json`.
They cover a 37-degree rotation at large coordinates, reversed gate order,
two exit-only gates, an obstacle separating the only exit, and a four-metre
exit narrower than the configured six-metre aisle. Input geometry, all gate
locations and unchanged budgets pass preflight. The
[five supplemental pairs have completed](dedicated_exit_connection_supplemental_20260930.json)
after the 12-pair comparison passed. Accepted cases rise from zero to three:
62 stalls at large coordinates with 37-degree rotation, 62 with reversed gate
order at 217 degrees, and 74 with two exit-only gates at 113 degrees. Every
accepted result passes all complete gates, with no capacity regressions.
Both lanes reject the blocked-exit and narrow-exit inputs. The narrow-exit case
is not labeled physically infeasible merely because this generator requires
an aisle of its configured width.

## Preceding inward entry-station qualification

The [integration receipt](inboard_entry_station_integration_20260930.json)
records three production changes plus the eight-test contract file and its
fixture, matching all 244 inputs of the audited isolated prototype. Full CLI
neck delivery runs first, followed by all 912 tests with branch coverage and
the unchanged 80% gate, then a local wheel and four installed deliveries.
The frozen source and logs are under `output/inboard-entry-qualified-20260930`.
The [preceding full-suite receipt](inboard_entry_station_full_regression_20260930.json)
records 912 passes, zero failures/errors/skips and 84.64% combined line/branch
coverage. The run took 1,644.75 seconds. The raw XML counters, receipt artifact
hashes and all 244 current source inputs were independently checked. Full CLI
neck delivery generated 58 stalls and verified export identity/geometry.
The [installed-wheel receipt](inboard_entry_station_wheel_20260930.json)
records 61 matching package files, four matching schemas, and all four
verified exports with 41, 17, 42 and 58 stalls, each matching source layout
identity and geometry. The wheel and every delivery artifact hash were
independently checked. This is a local unpublished wheel using development
dependencies; export audits are not human review or new feasibility proofs.
All 244 inputs remained unchanged throughout the serial qualification.

## Preceding batch-geometry qualification

Batch GEOS construction has been integrated byte-for-byte from the audited
prototype. The new source snapshot has 242 frozen inputs in
`output/batch-geometry-qualified-20260930`. The
[106 covered targeted tests](batched_sweep_geometry_targeted_20260929.json)
passed in 336.34 seconds, including every preceding failure case. All 242
inputs remain unchanged. The preceding full run stopped without a terminal
report when its processes disappeared; the
[interruption receipt](batched_sweep_geometry_interrupted_20260930.json)
preserves the original artifacts. The
[fresh full-suite receipt](batched_sweep_geometry_full_regression_20260930.json)
records 904 passes, zero failures/errors/skips and 84.59% combined line/branch
coverage, above the unchanged 80% gate. The suite took 2,126.31 seconds.
All 242 inputs were reverified unchanged. The
[installed-wheel receipt](batched_sweep_geometry_wheel_20260930.json)
records 61 matching package files, four matching schemas, and three matching
layout deliveries with 41, 17 and 42 stalls. The wheel and all 18 delivery
artifact hashes were independently checked. These checks establish installed
imports, layout identity and DXF/SVG geometry; they do not perform new
feasibility validation or human review. The local wheel reused development
dependencies and has not been published.
Full-suite failures stop immediately
and remain failures; no partial run qualifies the product. Test assertions,
vehicle geometry and product time budgets are unchanged.

The resumed qualifier verifies every artifact from the passing targeted
receipt and requires its complete source manifest to equal the current one.
It therefore reuses the completed targeted stage and runs the full suite,
followed by installed delivery. The unfamiliar-case runner now gates on the
2026-09-30 qualification; all 12 case hashes and both source snapshots passed
preflight again. Serial evaluation has completed: 12 frozen synthetic sites
against both the baseline and integrated snapshots, with unchanged product
budgets and physical validity gates. Results are written under
`output/synthetic-characterization-next-20260929/batch-results-20260930-v2`;
the [audited comparison](synthetic_characterization_comparison_20260930.json)
records all 24 successful worker exits and verifies every case, both source
snapshots and the current integrated source against their hashes. Both lanes
accepted nine sites; one capacity gain (72 to 80) and no capacity regressions
were observed. Aggregate solver time was 697.73 versus 528.46 seconds for this
single serial run. Both lanes rejected the narrow-neck and separate-entry/exit
sites, as well as the intended blocked-gate control. The nine accepted results
in each lane passed every complete gate. No infeasibility proof or universal
timing improvement is implied by this characterization.

The first runner stopped on its site-preservation assertion after the baseline
returned 66 stalls with every physical and complete-road gate passing. Its
whole-SiteSpec equality incorrectly rejected metadata added by
`layout_from_skeleton` (skeleton identity/family). The original failed record
and scripts remain in `batch-results-20260930`. The version-two runner compares
every non-metadata SiteSpec field exactly, preserves every input metadata
entry, and permits only the three documented derived metadata keys. Cases,
source snapshots, budgets and feasibility checks are unchanged; both lanes
are evaluated again into a distinct result directory.

The first two unfamiliar-case pairs supplied the following observations.
`offset_rectangle` returned
the identical complete 66-stall layout in both lanes (86.56 versus 60.84
seconds). `clipped_corner` returned 72 versus 80 complete stalls (120.25
versus 102.05 seconds). The same third candidate was attempted in both lanes:
its baseline repair hit the unchanged 60-second cap, while the integrated
repair completed in 45.55 seconds and promoted all 80 stalls. All preservation,
physical, lock and complete-road gates passed for each accepted layout.
This is an observed benefit under a time budget on one fresh synthetic case,
not new candidate generation, an isolated optimization attribution, repeated
timing stability, or a capacity optimum.

`entrance_neck` returned no accepted layout in either lane: all nine generated
candidate attempts failed prefiltering, including all four terminal fallback
attempts; no candidate reached complete evaluation. This identifies a
generation/admission gap to investigate next. It does not establish physical
infeasibility. The input remains frozen for the current comparison.

The post-comparison construction trace in
`output/inboard-entry-cross-20260930/entry-neck-construction.json` shows
the entry cross aisle is fixed at local depth 8.0839 m, inside a 14 m-wide
neck that does not widen into the 55 m-wide main site until depth 18 m.
The packed cross aisle fails construction at `parallel_ladder.py:508`;
shortening the rear terminal does not move that entry cross aisle. The next
prototype will explore bounded boundary-derived entry stations farther into
the site while retaining the vehicle tangent minimum and exact skeleton and
full-journey validation. This diagnosis supplies no accepted layout yet.

The targeted asymmetric-wing case took 100.21 seconds, rear-notch phase
promotion 74.15 seconds, and the courtyard cases at 0/23 degrees 62.56/60.96
seconds. They also passed in the full suite at 107.84, 108.17, 88.46 and 78.93
seconds respectively. These passes retain their original assertions and show
this snapshot passes the suite; they do not establish broader timing stability
or whole-product quality. Targeted coverage describes
only this test selection and does not replace the full-suite coverage gate.

## Inward entry-station prototype — 2026-09-30

The [initial prototype receipt](inboard_entry_station_initial_20260930.json)
records 27 passing targeted contracts and an isolated full search that accepts
58 stalls on `entrance_neck` in 34.96 seconds, against zero accepted stalls
from the qualified baseline. Every physical, preservation, lock and complete
ingress/egress gate passed. Boundary-derived entry stations move the cross
aisle to local depth 21 m while preserving the vehicle tangent minimum;
spacing variants retain that station and explicit provenance. Search and
repair budgets remain 120/60 seconds, with four full evaluations.

The isolated snapshot has 244 inputs; the main qualified 242-input source
remains unchanged. A 34-site exact-skeleton inventory preserves all previous
candidate identities and adds two only for the neck case. This inventory is
geometric evidence, not full physical qualification. The 12-site, two-lane
layout comparison has completed. The
[audited paired result](inboard_entry_station_comparison_20260930.json)
records nine accepted baseline sites versus ten accepted prototype sites,
with the additional 58-stall neck layout, identical to the initial accepted
neck layout. No capacity regression was observed; separate entry/exit and the
blocked control still have no accepted layout. All accepted results pass
every complete gate. Total solver time was 514.92 versus 553.01 seconds;
this slice expands supported geometry and supplies no general speedup claim.
Results are under `output/inboard-entry-cross-20260930/comparison-results`.
The change has been integrated byte-for-byte; its current full suite and four
installed deliveries have passed.
The neck case is now a tuning case; its gain is not independent field evidence.

Four additional neck shapes were frozen against this unchanged prototype
manifest before any layout evaluation: deeper necks with 12/14 m widths,
rotated wide-neck geometry, and a rotated blocked-neck control. Their case
hashes, schema/model parsing, boundary/obstacle geometry, gate position and
unchanged 120/60-second budgets passed preflight. They are stored in
`output/inboard-entry-cross-20260930/neck-checks`; their paired layout
evaluations have completed. The
[supplemental audited result](inboard_entry_station_neck_checks_20260930.json)
records three accepted prototype sites versus zero baseline sites, with
71, 32 and 72 stalls. The rotated blocked-neck control remains rejected.
They are algorithm-informed synthetic validation inputs with no capacity
oracle. Every accepted result passed the complete gates; this supplies no
capacity optimum, human approval or general speedup claim.

## Next generation gap: separate entry and exit

The completed prototype comparison's `separate_entry_exit` record remains
rejected. Its first fully evaluated candidate has 30 entry-reachable parking
starts, zero exit-reachable parking exits and zero complete road journeys;
repair ends with `full_layout_validation_failed`, rather than a search-timeout
qualification. The frozen site has a south entry-only gate and east exit-only
gate. `_build_one` currently creates only the first entrance port and puts only
that gate in `skeleton.entrance_ids`; side-wing variants preserve that list.
The next generation investigation will add a geometrically valid explicit
exit connection and then test complete occupied vehicle journeys. No new
solver or source modification runs alongside the current full qualification.
This diagnosis does not establish physical infeasibility or accepted capacity.

## Preceding road-connection qualification

The source/test/tool snapshot contains 241 frozen inputs in
`output/road-connection-qualified-20260929`. Its serial qualification stops
on a failed stage. The full suite has ended with one failure; all 241 inputs
were verified unchanged against that snapshot.

| Evidence | Observed result | Scope and limit |
| --- | --- | --- |
| [Integrated covered contracts](road_connection_reuse_targeted_20260929.json) | 42 passed, including the earlier asymmetric-wing failure case | Targeted branch-covered tests; does not replace the full-suite coverage gate |
| [Current full-suite failure](road_connection_reuse_failed_full_20260929.json) | 842 passed, 1 failed; branch coverage 84.63% | Rear-notch phase-promotion test returned a valid 18 stalls against the required 23; no passing qualification is claimed |
| Installed wheel and exported deliveries | Not started | Gated on the full suite; no current installed-package result exists |

The terminal report confirms the rear-notch phase-promotion failure. The
[exact serial diagnostics](road_connection_reuse_rear_notch_diagnostics_20260929.json)
returned 23 complete stalls both with branch coverage (120.41 seconds) and
without coverage (70.01 seconds), meeting the original phase, repair and
five-evaluation assertions. The covered run exhausted its search deadline.
These repeats do not establish the cause or fix of the full-suite 18-stall
result. No capacity assertion, phase requirement or validation gate has been
relaxed. The [profile and exact repetition measurement](road_connection_reuse_rear_notch_profile_20260929.json)
identify conservative sweep construction as a major remaining cost. Across
seven concrete road-validation invocations, 1,913 of 10,420 envelope calls
repeat exactly within their invocation, representing 65,277 of 404,925 sampled
footprints. A 2,048-entry bound would capture those observed envelope repeats.
All original computations were still executed during counting. This measures
an opportunity; it does not prove cache correctness or a speed improvement.

## Isolated sweep-envelope prototype

The [isolated prototype contracts](sweep_envelope_reuse_contracts_20260929.json)
passed 92 tests, including 16 new geometry/collision/scope contracts. The
baseline snapshot has 241 inputs; the prototype has 242, with changes confined
to `swept_path.py`, `road_traversal.py` and one new test module. Main source is
unchanged at this comparison stage. Ruff passed for the changed prototype files.

The prototype memo holds an exact IEEE sampled-pose key, optional rear
overhang and one strongly held vehicle object. A fresh context begins for
each concrete road validation and is restored on return, exception or nesting.
The memo bounds both entries (2,048) and total sampled poses (131,072). It
stores immutable envelope geometry only. All boundary, obstacle and complete
journey checks still execute. Tests compare full records and geometry bytes,
including passing, colliding and outside-boundary outcomes.

The [completed serial ABBA comparison](sweep_envelope_reuse_comparison_20260929.json)
used unchanged product budgets on the exact rear-notch five-evaluation
configuration and identical raw/retained stepped geometry. The identical
geometry's complete road evidence matches after excluding only timing fields.
Search road records also differ in the deadline-derived allocated road budget;
the receipt retains those values and states that additional comparison limit.
Search means were
65.68 seconds for baseline and 84.98 seconds for prototype. Raw41 road means
were 19.66 versus 24.84 seconds; retained40 means were 10.58 versus 11.23 seconds.
Despite 1,913 fewer envelope builds per search, this implementation is rejected
and has not been integrated. These used synthetic inputs do not establish
unfamiliar-site quality or current product qualification. This rejected cache
was never integrated into main source.

## Isolated batch-construction prototype

After rejecting the slower cache, a separate 242-input prototype batches GEOS
polygon construction and consecutive-pair hull operations. Scalar coordinate
arithmetic, sampled poses, conservative hulls and final union order are unchanged.
It adds no cache. Initial checks passed 89 tests, including 61 scalar-reference
envelope/error comparisons with exact geometry bytes, forward/reverse traces,
rotations and far coordinates. The [extended contracts](batched_sweep_geometry_contracts_20260929.json)
passed 137 tests. The scalar vertex validation/arithmetic helper matches the
original function body by AST except for deferring the polygon constructor.
Ruff passed. The [completed ABBA comparison](batched_sweep_geometry_comparison_20260929.json)
retains the same fully validated 23-stall identity across four searches. Mean
whole-search wall time was 74.18 seconds for baseline and 61.97 for prototype;
raw41 road means were 20.32 versus 18.89, retained40 means 9.29 versus 9.74.
Road timing directions are mixed, and two repeats on used geometry do not
establish a general speed guarantee. Complete fixed-geometry road records
match excluding only timing fields; whole-search road records also differ
in their deadline-derived allocated time budget, recorded in the receipt.
The batch implementation has now been integrated; the current frozen
full-suite qualification above passed; installed delivery and unfamiliar-case
evaluation are pending. No capacity gain or broad stability fix is claimed.

## Completed comparisons

| Evidence | Result | Interpretation |
| --- | --- | --- |
| [Unequal-wing admission comparison](unequal_wing_admission_search_20260928.json) | 28 used synthetic inputs: 3 gains, 21 unchanged identities, 4 rejected controls; no regression in that comparison | Earlier source-frozen comparison, not current whole-product qualification |
| [Connection reuse product-budget comparison](road_connection_reuse_comparison_20260929.json) | Same complete identities and counts on 3 used cases: 40, 17, 17 | Whole-search timing directions were mixed; no general speed gain was established |
| [Exact-geometry ABBA repeats](road_connection_reuse_repeat_20260929.json) | Complete road evidence matches after excluding only timing fields | Fallback validation mean wall time 38.54 → 27.09 seconds; single-attempt validation timing roughly unchanged; two repeats per lane on used synthetic geometry |

The integrated connection memo is local to one concrete occupancy validation.
It preserves distinct full states, connection options, vehicle and policy,
and does not cache across layouts or repair invocations. Every retained
stall's journey still undergoes the complete checks.

## Preserved failed qualifications

- [First integrated full-suite failure](unequal_wing_admission_failed_full_20260929.json):
  831 passed, one courtyard capacity assertion failed; source archive retained.
- [Second integrated full-suite failure](unequal_wing_admission_second_failed_full_20260929.json):
  831 passed, one asymmetric-wing capacity assertion failed; source archive retained.
- [Connection-reuse integrated full-suite failure](road_connection_reuse_failed_full_20260929.json):
  842 passed, one rear-notch phase-promotion capacity assertion failed; source archive retained.
- [Courtyard diagnostics](unequal_wing_admission_courtyard_deadline_20260929.json)
  and [stepped-site diagnostics](unequal_wing_admission_stepped_diagnostics_20260929.json)
  document complete retained outcomes and deadline rejection of incomplete
  candidates. A single passing repeat is not treated as a fix.

The [804-test obstacle-buffer qualification](motion_obstacle_reuse_full_regression_20260928.json)
belongs to an earlier source snapshot. It does not qualify the subsequent
admission or connection-reuse integration.

## Frozen unfamiliar inputs

[Twelve new inputs](synthetic_characterization_inputs_20260929.json) and their
[runner preflight](synthetic_characterization_preflight_20260929.json) are
historical pre-evaluation receipts. Those inputs have since been evaluated,
as recorded in the completed comparisons above. They are now development
and regression cases, rather than unfamiliar independent evaluation data.
Static schema, parsing and geometry checks alone establish input validity,
not generated-layout feasibility.

The [updated batch-source preflight](synthetic_characterization_batch_preflight_20260929.json)
checks those same unchanged 12 inputs against the preceding 240-input source
and the current 242-input archive. It uses a separate extracted source,
manager and result directory, preserving the original preflight. Actual
evaluation was gated on the passing full regression and installed deliveries.
That evaluation has completed; this preflight itself is not a solve receipt.

These are purpose-designed synthetic stress inputs, with the template, seed,
case hashes and algorithm snapshot recorded before evaluation and future
tuning. They are not independent field samples or unbiased population data.
The runner requires the current serial qualification to succeed, then compares
the same inputs and harness against the preceding frozen source at unchanged
120-second search and 60-second repair budgets. Rejections, incomplete results
and worker timeouts remain part of the record.

## Remaining work

Three subsequent shared-gate inputs were frozen before solve outcomes in
`output/shared-exit-inputs-20260930/manifest.json`. The schema permits mode
`shared`, but the current secondary-road helper selects only `exit_only`.
These cases retain the primary entry-only gate and change the secondary
gate to shared, adding entry permission without removing exit permission.
They include a rigid rotation at large coordinates and an obstructed exit.
The [current-source characterization](shared_exit_characterization_20260930.json)
completed with no accepted layout in all three cases. The
[isolated shared-gate prototype audit](shared_gate_initial_20260930.json)
verifies 254 archived inputs, three changed production files and 23 passing
related contracts. It accepts 62 stalls in each unobstructed case through
all original layout gates; the obstructed case still yields no accepted
layout, without claiming physical infeasibility. Separate road validation
with only the secondary shared gate active covers entry and exit journeys
for all 62 retained stalls in both accepted cases. This stricter proof
changes the active gate list for standalone validation, not the original
search inputs, budgets, vehicle or geometry. It is separate from the
original whole-layout qualification. Earlier failed contract artifacts are
retained, including the unsupported movement-kind correction and the new
port assertion's canonical coordinate-rounding correction.

Qualified main remains unchanged at 250 inputs. A fresh serial comparison
of the frozen main and prototype over the preceding twelve development
cases has completed in `output/shared-gate-prototype-20260930/comparison-state.json`.
The [paired regression audit](shared_gate_comparison_20260930.json) verifies
all twelve layout identities match, with both sources accepting eleven
cases and rejecting the blocked-gate control. There are no capacity gains
or regressions. Aggregate solver time is 639.81 versus 661.10 seconds in
this single serial comparison; no general speed improvement is established.
It uses the original 120/60-second budgets and complete gates. These are
reused regression cases, not independent holdouts. Multiple shared gates,
broader regression, full CLI and installed-artifact qualification remain
required before integration. No timing improvement is claimed from reused
baseline characterization.

Ten additional gate checks are now frozen and schema/geometry/budget
preflight passed in
`output/shared-gate-prototype-20260930/gate-checks-manifest.json`.
Five new purpose-designed cases cover shared primary and secondary gates,
a narrow secondary, an obstructed secondary, and three shared gates with
a large-coordinate rotation. Five preceding dedicated-exit checks are
copied unchanged as regressions. No capacity oracle or physical
infeasibility expectation is assigned to the new cases. A verified-process
waiter will audit the twelve-pair regression and, only after successful
completion without capacity regressions, run these ten pairs serially
against the same frozen 250/254-input sources. Any failure stops the chain
and preserves results. The twelve-pair manager has terminated and its
receipt artifact hashes were independently rechecked. The ten additional
pairs are now running serially, beginning with shared primary and side
gates; no comparison and supplemental solvers run concurrently.

The [first completed new gate pair](shared_gate_first_regression_20260930.json)
exposes a capacity regression: shared primary plus shared side gate yields
72 accepted stalls on baseline and 62 on prototype, through complete gates
in both lanes. Each reaches the original four-full-evaluation limit. The
prototype's evaluated candidates all include the added side connection;
preceding ladder geometry is not retained. Integration is therefore
blocked by observed quality loss, not missing field data. The batch remains
frozen and continues; after completion, investigate a separate candidate
portfolio that retains existing and connected alternatives without raising
budgets or relaxing checks. Qualified main remains unchanged.

The [complete supplemental audit](shared_gate_supplemental_20260930.json)
now confirms ten completed pairs, seven accepted cases in both sources,
and three capacity regressions (72 to 62, and 72 to 52 in two coordinate
frames). The five reused dedicated-exit pairs retain their capacities and
identities. The original prototype and all receipts remain preserved;
the follow-on process stops after recording the observed regressions.

A separate 255-input portfolio prototype is now frozen in
`output/shared-gate-portfolio-20260930`. It retains existing and connected
choices within the original seed cap and preserves those choices through
spacing rebuilds. Its targeted run passes 65 tests, with five full-solve
tests explicitly deselected. Six reused key cases are running serially at
the original product budgets. Three check recovery of observed capacity
losses, two retain standalone secondary-only road checks, and the remaining
obstructed case has no declared capacity optimum or physical-infeasibility
oracle. The [six-case portfolio audit](shared_gate_portfolio_initial_20260930.json)
now verifies three restored 72-stall layouts with the original baseline
identities, both retained 62-stall side-dependent layouts with complete
secondary-only journeys, and the unchanged obstructed rejection. Its source,
archive and reference artifact hashes were independently rechecked.
The [fresh serial twelve-pair regression](shared_gate_portfolio_comparison_20260930.json)
has completed and its artifact hashes were independently verified. Both
sources accept eleven cases and reject the blocked-gate control; no capacity
regressions are observed. Ten identities match. Two increases (72 to 80 and
60 to 86) occur with unchanged candidate portfolios near the validation
deadline, as retained in the
[deadline difference](shared_gate_portfolio_deadline_difference_20260930.json)
and [unchanged-source stability record](shared_gate_portfolio_deadline_stability_20260930.json).
They are not attributed shared-gate search improvements. Aggregate solver
time is 763.60 versus 757.45 seconds in this single comparison, with no
general speed claim. All ten gate-check pairs have completed, with one observed
regression: `dual_exit_rotated113` accepts 74 baseline stalls versus 70 on
portfolio. Identical candidates do not excuse an incomplete 74-stall validation
at the unchanged 120-second deadline. The
[supplemental audit](shared_gate_portfolio_supplemental_20260930.json) retains
the failure and integration has stopped. Prototype full-suite, CLI and installed
qualification have not started; qualified main
remains at 250 inputs. These comparisons do not establish broad stability.

Three subsequent gate-admission inputs are frozen without solve outcomes in
`output/exit-admission-inputs-20260930/manifest.json`. They investigate the
current rule that selects two exit gates by ID before rejecting gates narrower
than the configured aisle: the same geometry has its usable exit first or
third, followed by a case with that third exit obstructed. Geometry, gate
locations and unchanged 120/60-second budgets pass preflight. Alternative
narrow exits mean the obstructed case is not labeled physically infeasible.
The [serial current-source characterization](exit_gate_admission_characterization_20260930.json)
has completed after the independent terminal audit passed. The usable-exit
first case accepts 62 stalls, while the third case accepts none; the blocked
third case also rejects. The first and third inputs were independently checked
to differ only in gate IDs and descriptive metadata, preserving every other
input field. Receipt artifact hashes were independently checked.

An isolated 250-input prototype in `output/exit-admission-prototype-20260930`
changes the exit loop to count successful connections, rather than attempted
gates, toward the existing limit of two roads. Narrow gates and rays with no
geometric connection cannot consume that limit. The ray marker becomes
`dedicated-exit-ray-2`. Seven new geometry contracts and the preceding eight
dedicated-exit contracts pass, including four rigid transforms and the
unchanged two-connection cap. Ruff passes. The
[three complete vehicle-journey evaluations](exit_gate_admission_initial_20260930.json)
have completed and were independently audited: the usable exit first retains
62 stalls, the usable exit third improves from zero to 62, and the blocked
third exit still rejects. Both accepted outputs pass all complete gates and
per-stall both-leg coverage. Source/archive bytes and raw contract counters
were checked. Baseline characterization was reused, so these runs make no
paired timing claim. The
[preceding 12 synthetic-site pairs have completed](exit_gate_admission_comparison_20260930.json)
under `output/exit-admission-prototype-20260930/comparison-results`.
All 24 worker exits pass; both sources accept 11 sites, with equal capacity
and exact layout identity at every site. The blocked-entry control rejects
in both lanes. Aggregate solver time is 407.98 versus 411.45 seconds in this
single serial comparison, with no general timing claim.
Main remained at its qualified 246-input source during those comparisons.
The audited prototype is now integrated as 250 inputs, with current full
regression, full CLI and installed-delivery qualification pending.

The preceding five multi-gate/rotation/blocked-exit inputs have also been
copied byte-for-byte into the admission prototype's regression corpus and
passed preflight. They are reused development cases, not fresh holdouts.
A verified-process waiter runs comparison audit, candidate inventory and
these five serial pairs only after the current 12-pair manager terminates
successfully without observed capacity regressions. Failures stop the chain
and retain original records. The 12-pair audit and both candidate inventories
have completed. The
[five supplemental pairs have also completed](exit_gate_admission_supplemental_20260930.json),
with no capacity gains or regressions: both lanes accept three sites with
62, 62 and 74 stalls and reject the blocked and narrow exits. No concurrent
geometry solves were introduced.

The supplemental shared-gate assessment stopped admission on the observed
74-to-70 dual-exit deadline regression. A new isolated 256-input
[evaluation-window experiment](../spacing_evaluation_window.md) preserves
the same shortlisted candidates and reorders only later validation slots.
All 51 contracts passed, but the
[clipped-corner probe failed admission](spacing_evaluation_window_failure_20260930.json)
at 72 stalls against the previous observed 80. Raw-count sorting displaced
an existing clearance-first proposal with an expensive dense repair. A new
isolated 258-input fork preserves that spacing priority and reorders only
a dense third seed; all 52 targeted contracts and Ruff pass. All ten
[serial probes pass their source/artifact audit](spacing_dense_seed_probes_20260930.json):
four clipped-corner results retain 80, two dual-exit results retain 74,
three shared-gate cases retain 72 and left-deeper-step retains 86. The new
25-pair comparison has completed: baseline accepts eighteen cases and prototype
twenty, with no capacity regressions or observed-floor failures. Both side-only
shared-exit cases retain 62 stalls and pass separate secondary-only journeys.
The [batch receipt](spacing_dense_seed_comparison_20260930.json) is retained.
Subsequent 949-test/source-CLI/installed-delivery
qualification is prepared and not yet executed. Main remains qualified
at 250 inputs while the revised hypothesis is tested. Preserve all failures and
require audited comparison and delivery evidence before integration.

Six [prospective derived wing/shared-gate inputs](../prospective_wing_shared_stress.md)
are frozen and input-validated before first cohort solve. They keep the
original vehicle, parking dimensions, constraints and budgets while changing
two L-shaped boundaries and gate/role configurations, with two rigid-transform
controls. The [prospective comparison](prospective_wing_shared_comparison_20260930.json)
has completed and failed admission: five cases regress from 13 to 9 or 42
to 33, while the entry-only primary case improves from no accepted layout to
12. Transform counts match in both lanes. The two-base incumbent/connected
pairing omits useful unequal-wing seeds, despite completed physical checks
and sufficient time. Integration has stopped and full-suite/CLI/installed
qualification has not started. Main remains unchanged at 250 qualified inputs.
Whole-search stability, broader unfamiliar-site quality and the explainable
CLI/project/viewer workflow still require evidence. No global capacity optimum,
professional-design parity or release readiness is claimed.

## Saved-report classification gap

The [bundle characterization](review_budget_characterization_20260930.json)
reproduces two attempted but incomplete candidate validations labelled
`not_solved` by the current bundle builder. Saved elapsed times are 60.30
and 18.33 seconds with explicit repair/global deadline reasons. Never-evaluated
rows and attempted incomplete rows should remain distinguishable. An isolated
report-component repair is prepared in `output/review-budget-20260930`; its
[eight saved-row and two status controls pass](review_budget_component_20260930.json)
after the timed physical comparison, with schema compatibility and unchanged
main inputs verified. No main source change, rendered browser test or full UI
qualification is implied.
