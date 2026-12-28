# Narrow exit investigation

The next algorithm investigation should inspect the supported synthetic
`narrow_exit_rotated323` case. Its entry is 10 m wide and its exit 4 m wide.
The saved 268-input corpus result accepts no complete layout. This does not
prove the site is infeasible.

The [failure characterization](verification/narrow_exit_failure_characterization_20261002.json)
checks the exact case hash and raw saved result. Four attempted candidates retain
30, 72, 72 and 23 stalls after parking repair. All their retained stalls are
reachable from entry, but none is reachable to exit; all four fail full road and
engineering validation. Four other candidates have no evaluated stall count and
are omitted by the four-evaluation limit. They are unstarted, not four attempted
deadlines. The single observed solve takes 78.60 s; it is not a general benchmark.

After the current UX regression and delivery finish, reproduce this case alone
and inspect exit connector geometry, declared gate width, vehicle envelope and
failed road transitions. Compare rotations and a nearby gate-width sweep frozen
before results are observed. Determine whether the limitation is construction,
traversal support or actual clearance before changing search placement. Preserve
gate width, vehicle geometry, margins and hard checks. Do not turn a rejected
layout into an accepted layout by weakening those constraints.

This characterization runs no new solve and modifies no algorithm source.
It supplies a concrete next diagnostic target, not an admission for a change.

Read-only source tracing identifies a construction restriction in
`parallel_ladder._append_dedicated_exits`: `gate.width < aisle_width` skips
the exit entirely, and connected throats otherwise use the full aisle width.
Parsing the exact saved input gives a 6 m aisle and 4 m dedicated exit. Its
vehicle is 1.9 m wide with 0.3 m swept-path margin, so the existing
`road_transitions.entrance_inner_pose` necessary straight-width test requires
2.5 m. The gate passes that necessary condition but is excluded by the generator.
This source discrepancy explains why this generator cannot supply an exit
connector; it does not prove the complete site or its turns are feasible.

A candidate experiment can construct a narrower **one-way dedicated exit**
throat inside the actual gate width while keeping the existing shared/two-way
rules. It must retain actual gate width, vehicle parameters and all swept-path,
boundary, transition and engineering checks. The accepted output must have both
road legs for every stall. Gates below the vehicle-envelope width need negative
controls. Do not widen the input gate or infer feasibility from straight width.
No physical experiment has yet run for this hypothesis; an isolated preparation
is described below.

Eight input files are now frozen before implementation or new paired solves at
`output/narrow-exit-inputs-20261002/manifest.json`. Base orientation cases use
exit widths 2.4, 3, 4 and 6 m. The 4 m case also has 37, 134 and 323 degree
orientations; the 6 m control also has 323 degrees. The original observed 4 m/
323 degree input is preserved byte-for-byte. All eight pass the public schema,
retain the 6 m aisle, original vehicle/margin, 120 s search, 60 s repair and four
full evaluations; hashes are rechecked. The 2.4 m gate is a required rejection
control. Positive baseline capacities must be retained with complete physical
gates, and transformed counts must agree within both lanes. A proposal must
produce a fully accepted 4 m layout at both 0 and 323 degrees to be admitted.
The baseline and candidate source snapshots must be frozen before the first
paired solve. These are synthetic derivatives, not independent field samples.

The [input geometry audit](verification/narrow_exit_input_geometry_audit_20261002.json)
independently derives a local frame from each boundary's first edge and checks
all boundary points, gate positions and relative gate headings. Maximum local
coordinate difference is 1.4211e-14 m. After accounting for only intended width,
rigid rotation and name changes, every other field equals the original input.
The original 4 m/323-degree case remains byte-identical. This checks experimental
input equivalence; it is not an accepted layout or physical feasibility proof.

An isolated proposal is now prepared at `output/narrow-exit-proposal-20261002`.
Its control copies the frozen 269-input UX proposal; its candidate changes only
`parallel_ladder.py` and adds `test_narrow_dedicated_exit.py` (270 functional
inputs). A narrower dedicated one-way exit can use the actual gate width when
it accommodates the rigid vehicle width plus both margins. Shared/two-way gates
retain their existing width rule; narrow gates without a vehicle or with an
articulated vehicle are not inferred. The pavement's outside allowance uses the
actual narrower throat width. Wide gate construction remains unchanged.

Eight prepared structural contracts cover four rotations, two too-narrow gates,
a shared gate and a missing-vehicle case. Only syntax and source/hash preparation
have run; no tests or solves, physical feasibility or capacity results are claimed.
Current UX regression and installed delivery must finish before running this
experiment. Main and the running UX source snapshot remain unchanged.

`paired-protocol.json` now freezes both source manifests, worker bytes, eight
input identities, lane order, original budget and admission rules before tests
or new solves. It schedules sixteen serial outcomes, alternating which lane
runs first. It requires passing UX full regression, completed UX integration
and installed-viewer delivery, exact integrated-root/control-source identity,
and passing new/existing exit structural contracts before the first solve.
No comparison runner has started; these requirements are still pending.

The UX prerequisite has now completed: main's 269 functional inputs match the
frozen control lane; 1065 full tests, 15 installed review contracts and six installed
browser states pass the independent delivery audit. The frozen proposal's eight
new contracts and existing dedicated/shared exit contracts are now running at
`output/narrow-exit-proposal-20261002`. No paired solve has started and no narrower
gate physical feasibility or capacity gain is claimed. The prior pending UX
statements above are historical.

The first launch used the system interpreter without Shapely and stopped during
collection. The project-venv run then exposed incorrect tuple unpacking in the
new test; `output/narrow-exit-repaired-20261002` preserved that correction and
revealed a 1e-15 m coordinate equality difference. The final fresh snapshot at
`output/narrow-exit-tolerance-20261002` uses the existing rotated shared-port
contract's 1e-9 m absolute tolerance (zero relative tolerance). Original logs,
XML and source remain unchanged. No algorithm, gate, vehicle, pavement or
physical acceptance requirement was relaxed by either test repair.

All 24 structural contracts now pass in the project environment, including the
eight new cases; raw XML, artifact hashes, root/control identity and unchanged
proposed production bytes were independently checked. See the
[structural receipt](verification/narrow_exit_structural_contracts_20261002.json).
The refrozen eight-case protocol now runs sixteen serial paired solves, with
lane order alternating by case. The manager validates full physical gates on
every accepted output and retains rejected/incomplete outcomes. No completed
paired result or integration of the narrow-exit proposal is claimed yet.

The first completed pair is independently verified: both lanes return zero
complete accepted stalls for `exit_width_2p4_angle_0`, with unchanged site fields,
preserved metadata and matching input/source hashes. This establishes the
negative-control outcome for two of sixteen planned solves; positive capacity
and transform requirements remain pending. See the
[negative-pair receipt](verification/narrow_exit_negative_pair_20261002.json).
Input metadata scenario names are inherited from the observed base; each variant
is identified by the protocol case ID and exact input SHA, not that inherited name.

The 3 m proposal run also returns zero complete accepted stalls. Its four fully
evaluated candidates retain 13/21/19/20 stalls after repair and have declared
`east-exit` connections, but all have zero exit-reachable parking exits and zero
stalls with both road legs. Entry-reachable counts equal their retained counts;
none of these four rows is incomplete or budget-limited. The
[3 m diagnostic](verification/narrow_exit_three_meter_diagnostic_20261002.json)
independently verifies the saved raw result and input/source hashes. Thus the
proposed narrower pavement connects the topology but does not establish physical
exit feasibility for this input. The control also returns zero; the predeclared
4 m, wide-gate and transform comparisons continue unchanged. No speedup is
inferred from the shorter failed proposal run.

The first six outcomes are now independently audited, covering both lanes for
the 2.4/3/4 m gates at 0 degrees. All return zero accepted stalls. In the 4 m
proposal, all four fully evaluated connected candidates retain 13/21/19/20
stalls but have zero exit-reachable parking exits and zero stalls with both road
legs; no row is incomplete or budget-limited. This fails the frozen requirement
for a complete accepted 4 m layout at both 0 and 323 degrees. The remaining ten
outcomes continue unchanged to diagnose wide-gate and rotation behavior; the
candidate cannot be admitted under the original rule. See the
[first-six independent audit](verification/narrow_exit_first_six_audit_20261002.json).

A subsequent road-only diagnostic is prepared at
`output/narrow-exit-tolerance-20261002/diagnose_exit_road.py`; only its syntax has
been checked. It requires the completed sixteen-outcome receipt before running,
matches the exact first attempted 4/6 m skeleton and saved road polygons, removes
parked stalls explicitly, then traces the original motion and arc checks while
returning their results unchanged. It records exit-state incoming edges, road
stations, directed reachability and failed exit-turn motion samples. This will
distinguish empty-road failures from parked-stall conflicts in the finite graph;
it cannot establish general physical infeasibility or full layout acceptance.
No diagnostic execution, connector redesign or source integration is claimed yet.

The sixteen-outcome comparison has now terminated and passed an
[independent raw-result audit](verification/narrow_exit_paired_audit_20261002.json):
both lanes return zero on every 2.4/3/4 m input and 62 complete accepted stalls
on both 6 m orientations. All four accepted outputs pass every physical gate,
and accepted layout identities agree across lanes. No positive control regresses
and neither transformed group differs in count. Narrow-gate admission fails;
the isolated proposal is not integrated.

The prepared diagnostic has now executed. The exact first attempted 4 m road
polygons, with all parked stalls removed, have no entry-reachable exit state;
the 6 m road does have one. In an empty layout, use
`entry_reachable_exit_count` for this road-only observation: the existing
`entry_to_exit_reachable` field tests whether any stall has both road legs, so
it is false when there are no stalls. Four failed 4 m `exit_turn` evaluation
entries correspond to two unique arc geometries and fail
`swept_path_outside_boundary`, not an occupied-stall collision. See the
[matched-road diagnostic](verification/narrow_exit_empty_road_diagnostic_20261002.json).

The arcs were subsequently reconstructed with their original poses, vehicle,
3.9339 m radius, 0.3 m margin and sampling policy. Envelope areas and endpoint
poses match the traced failures. Both unique envelopes fit the site with zero
outside-site area, while each lacks approximately 1.932055 m2 of road pavement.
See the [boundary classification](verification/narrow_exit_sweep_boundary_classification_20261002.json).
All three new receipts and their artifact hashes were independently checked,
and main still matches all 269 frozen control input hashes. These are diagnostic
arcs without parked stalls, not proof that widening is feasible or that capacity
improves. The next proposed geometry is a wider internal turning approach with
a narrower straight throat at the unchanged real gate. It must pass new structural
contracts and the original full physical admission requirements before integration.

The flared proposal now exists in a fresh isolated snapshot at
`output/flared-exit-proposal-20261002`. Control remains the qualified 269-input
main; the candidate has 270 inputs, changing `parallel_ladder.py` and adding nine
structural tests. A narrow dedicated rigid exit uses a full-width internal
approach ending half an aisle width plus 0.05 m inside the gate, followed by a
straight one-way throat at actual gate width. Both centerline-buffered segments
must satisfy unchanged driveable geometry/exclusion checks; their real contacts,
straight continuation and outbound port movements are explicitly declared.
Wide/shared gate construction remains covered by existing contracts. No gate,
vehicle, margin or physical acceptance condition is relaxed.

All 25 new/existing structural tests pass, with nine new checks covering four
rotations, two below-envelope widths, shared-gate width, missing vehicle and
articulated-vehicle rejection. See the
[structural receipt](verification/flared_exit_structural_contracts_20261002.json).
The new candidate matches the prior attempted non-exit road polygons exactly;
four original failing trace entries (two unique arcs) now pass the unchanged
road sweep evaluation at the same poses/radius/vehicle/margin. See the
[sweep preflight](verification/flared_exit_sweep_preflight_20261002.json).
Both receipts, raw test XML, root/control identity and frozen sources were
independently checked before any new full solve.

The refrozen protocol now runs sixteen serial outcomes on the same eight known
development inputs, alternating lane order. The original 4 m acceptance,
negative rejection, positive-control retention and transform-consistency rules
remain, with 62-stall floors added before testing for both lanes of both 6 m
orientations. Passing the two known empty-road arcs does not establish parking
layout feasibility or capacity gain. No full paired outcome or integration is
claimed yet; main remains the audited 269-input product snapshot.

At three completed outcomes, the first full positive result is independently
verified: `exit_width_3_angle_0` in the flared proposal has 19 accepted stalls,
all physical gates true, full road coverage and 19 stalls with both road legs.
Actual site fields and input metadata are preserved, the input/source SHA checks
pass, and root remains identical to the 269-input control. See the
[first-positive audit](verification/flared_exit_first_positive_audit_20261002.json).
Both 2.4 m outcomes reject as required. The current 3 m control and complete
sixteen-outcome comparison remain pending at this observation. This is one known
synthetic development site, not a completed comparative gain, global capacity
optimum, field or release qualification. The earlier positive receipt is retained;
its pending-outcome denominator is clarified by the linked superseding audit.

At four completed outcomes, the paired 3 m control is also verified. It returns
zero accepted stalls against the proposal's 19, under the same frozen input and
declared search/repair budgets, with actual site fields/metadata preserved in both
lanes. The [first positive-pair audit](verification/flared_exit_first_positive_pair_20261002.json)
checks both raw outputs and current source/input hashes. This establishes a
19-stall improvement on this one synthetic development input only. Remaining
rotation/wide-gate cases, full regression and installed delivery qualification
are still required; no integration, global optimum or speedup is claimed.

The first eight raw outcomes have now been independently checked: 2.4 m rejects
in both lanes, 3/4 m at 0 degrees improve from zero to 19 complete accepted stalls,
and 6 m at 0 degrees retains 62 in both lanes with identical accepted layout
identity. Every accepted output has all physical gates true and both road legs
for every stall. At ten completed outcomes, 4 m at 37 degrees is also 0/19.
The 134/323-degree and remaining wide-gate results are still running; no complete
transform qualification is claimed from these partial observations.

`output/flared-exit-proposal-20261002/run_full_regression.py` is prepared and
syntax checked only. It requires an independently audited, admitted sixteen-outcome
comparison, no positive-control regression, no transform difference and no floor
failure before running the frozen 270-input candidate's expected 1074 tests.
It checks exact raw XML/no failures/errors/skips, all nine new flared contracts,
combined coverage at least 80 percent, frozen support resources and unchanged
269-input main. This runner has not started; broad-corpus and installed delivery
qualification will remain separate requirements even if the full suite passes.

The broader development corpus is now frozen at
`output/flared-exit-corpus-20261002/manifest.json`. Its 39 unchanged inputs,
historical raw results/receipts and preserved 268-input source were hash checked;
the new floors retain the maximum prior admitted observed count on every case,
including all 34 previously accepted cases. The candidate source is the current
frozen 270-input proposal. This corpus requires independent sixteen-outcome
admission and all 1074 full regression tests before any new solve. No broad
corpus run has started; these are previously observed synthetic development cases,
not fresh independent sites, a capacity oracle or a paired speed benchmark.

All sixteen flared paired outcomes have now completed and passed the
[independent admission audit](verification/flared_exit_paired_audit_20261002.json).
The 3 m case and all four 4 m orientations give 0/19 control/proposal accepted
counts; both 6 m orientations give 62/62 with matching accepted layout identities.
All nine accepted outputs pass all full physical gates and road coverage for
every stall. Both 2.4 m outcomes reject. No positive floor regresses and both
transformed groups agree in count. The admission result is therefore true under
the frozen rules; no field, global optimum or speed qualification follows.

The frozen isolated 270-input candidate's expected 1074-test full regression is
now running at `output/flared-exit-proposal-20261002`. It must finish with exact
raw XML/no failures/errors/skips and at least 80 percent combined coverage before
the broader 39-case corpus starts. Main remains the 269-input control; no
integration, updated installed algorithm qualification or release has occurred.
Earlier partial/pending comparison statements above are chronological history.

The original 1074-test full regression subsequently stopped with 210 passes and
one failure in `test_narrow_exits_before_usable_gate_preserve_the_same_road_geometry`.
The newly connectable narrow gates displaced the established wide-gate connection.
Raw XML, logs and frozen source were independently checked in
`verification/flared_exit_full_regression_failure_audit_20261002.json`. The 39-case
corpus and its automatic follow-on were never launched; its old manifest remains
held because it refers to this failed source.

The fresh `output/flared-exit-fallback-20261002` snapshot sorts wide gates first,
preserves their existing geometry whenever one connects, and considers narrow
gates only if none connects. The original exit-admission tests are unchanged.
One new test requires narrow fallback when a wide gate's ray cannot intersect
the roads. All 33 targeted tests pass (seven incumbent admission, ten flared,
sixteen dedicated/shared connections), with raw XML and source hashes checked
before starting the new 1075-test full regression. New paired solves, a fresh
39-case manifest, integration and installed delivery remain pending. Historical
0/19 capacity results do not establish this revised source's capacity.

The fallback follow-on has now been launched separately and is waiting for exact
regression PID, creation timestamp and command matches to disappear. It requires
the revised 1075-test passed receipt and raw XML before executing the new sweep
check, sixteen equal-budget paired solves and independent audit, all serially.
Its helpers and predecessor handles are frozen; observation errors wait on the
same handles and failed qualification stops without integration or restart.
The fresh broad corpus still requires the revised paired admission and a new
source-bound manifest. None of these pending stages establishes product release
or real-site performance.

The fresh fallback corpus has now been prepared at
`output/flared-exit-fallback-corpus-20261002` and independently checked in
`verification/flared_exit_fallback_corpus_preparation_audit_20261002.json`.
Its 39 inputs match the previous corpus byte for byte; all 34 positive capacity
floors and 120-second search/60-second repair/four-full-evaluation budgets remain.
The new wrapper is live, waiting for all six exact predecessor handles. Only
after passed full regression and independently admitted revised pairs will it
run the 39 solves and independent audit serially. Corpus solving remains pending,
and this existing development corpus is not a fresh independent holdout.

The fallback full regression has now completed: 1075 tests passed in 1788.81 s,
without failures/errors/skips. The independent terminal audit at
`verification/flared_exit_fallback_full_regression_audit_20261002.json` verifies
all raw XML cases, all ten new flared and seven incumbent admission cases,
270-source/269-root manifests and 19122/22531 combined covered/possible counts
(84.869735 percent). The fresh known-arc preflight also passes four trace entries
representing two unique paths with the original vehicle, margin and base roads.
The revised sixteen-outcome equal-budget comparison is now actually running;
its first active solve is the 2.4 m negative control. Revised capacity admission
and the 39-case corpus remain pending, and no algorithm integration or installed
delivery is claimed. Earlier pending full-regression statements are history.

The revised first four paired outcomes have now completed and been independently
audited in `verification/flared_exit_fallback_first_positive_pair_audit_20261002.json`:
the 2.4 m negative remains 0/0, while the 3 m case is 0/19 control/revision. The
nineteen returned stalls satisfy all complete physical gates, full road coverage
and both road legs under preserved metadata and budgets. The partial audit covers
4 of 16 planned outcomes; it does not establish the remaining four-metre cases,
wide-gate capacity floors, rigid-transform consistency or terminal admission.
The manager is still live and solving the 4 m control; the 39-case run remains
waiting. No speed or optimum claim follows from the observed durations.

The next partial audit, `verification/flared_exit_fallback_first_eight_audit_20261002.json`,
checks 8/16 raw outcomes. Counts are 0/0 at 2.4 m, 0/19 at both 3 m and 4 m,
and 62/62 at 6 m, all unrotated. All four accepted outputs satisfy complete
physical gates and full both-leg road coverage. The 6 m accepted layout identity
also matches across lanes, retaining the predeclared 62-stall incumbent floor.
Rotated pairs remain pending; the exact serial manager is now solving the
37-degree 4 m control. This is a partial comparison, not terminal admission.

All sixteen revised paired outcomes have now completed and passed the terminal
independent audit `verification/flared_exit_fallback_paired_audit_20261002.json`.
The 3 m case and all 0/37/134/323-degree 4 m cases give 0/19; both 6 m orientations
give 62/62 and retain identical accepted layout identities. The 2.4 m negative
remains 0/0. Nine accepted outputs pass complete physical gates and full both-leg
road coverage. No positive capacity floor regresses and both transformed groups
agree. A separate read-only recheck verified all sixteen raw results, input and
source hashes, original 120/60-second budgets and four full evaluations.

The fresh 39-case corpus has now actually started serially, first solving
`offset_rectangle`. Its process identities are saved at
`output/flared-exit-fallback-corpus-20261002/corpus-process-identities-start.json`.
Corpus terminal admission, integration and installed delivery remain pending;
synthetic paired admission does not establish field performance or optimum
capacity. Earlier partial and waiting statements are chronological history.

The original broad runner subsequently stopped with a verified `KeyError` for
`expected_infeasible_control`: 27 inherited manifest items omit this optional
field. The first thirteen raw results were independently checked, including
the 72-stall primary-shared case that triggered the bookkeeping failure. Twelve
accepted outputs satisfy complete physical gates; the blocked-gate negative
rejects. Their capacity floors, source and input bytes remain intact.

`verification/flared_exit_fallback_corpus_resume_preparation_20261002.json`
preserves the failure log, old helper hashes and all thirteen reused raw/log bytes.
The fresh manifest adds false only where the optional flag was absent and
preserves every existing explicit negative flag. Site inputs, algorithm source,
budgets and capacity floors do not change. The continuation at
`output/flared-exit-fallback-corpus-resumed-20261002` is now actually running,
revalidating the thirteen retained outcomes before twenty-six new serial solves
and a fresh terminal independent audit. No completed solve is rerun to change
its result, and no integration or installed qualification follows yet.

The next observation found all exact preceding continuation processes absent,
with no orphan workload process and no recorded exit reason. Thirty-five
complete outputs exist; the last 17-stall narrow-wing obstacle result was written
before the manager recorded its completion. All 35 raw results were independently
checked in `verification/flared_exit_fallback_corpus_final_resume_preparation_20261002.json`:
31 accepted layouts pass complete physical gates, four reject, capacity floors
remain and both secondary-only road proofs pass. This is process absence
evidence, not a restart caused by an expired observation or stale state file.

The fresh final continuation at
`output/flared-exit-fallback-corpus-final-resume-20261002` is actually running.
It retains the prior state and byte-identical raw/log outputs, revalidates all
35, then executes only four remaining solves and an independent terminal audit.
Source270/root269, inputs, flags, budgets, capacity floors and rules remain
unchanged. Full corpus admission, integration and installed delivery are pending.

The final continuation completed all 39 cases and the terminal independent audit
`verification/flared_exit_fallback_corpus_final_audit_20261002.json`: 35 accepted
layouts pass complete physical checks, four reject, capacity floors and all
transformed counts remain, and both shared-only road proofs pass. The previously
rejected narrow-exit corpus case now returns nineteen accepted stalls. This
increases accepted cases from the prior 34/39 to 35/39; these are known synthetic
development inputs, not independent field or optimum-capacity evidence.

The two-file qualified change has now been integrated under
`verification/flared_exit_fallback_integration_20261002.json`. Every root270
functional input matches the exact source that passed full1075, paired16 and
corpus39 qualification. The original production file and prior Git status were
saved; unrelated changes remain and no commit or publication occurred.

Installed delivery is underway. The first wheel attempt without isolation failed
with missing `setuptools.build_meta`; immutable failure logs remain. A fresh
isolated wheel build now runs at `output/flared-exit-wheel-20261002`, retaining
build-failure provenance before package/schema equality and 25 installed
exit/review contracts. Actual installed CLI capacity and export evidence remain
pending. Earlier source integration and corpus pending statements are history.

The isolated wheel build completed successfully. All 25 installed contracts pass
(ten flared exit, fifteen review/viewer). The independent package audit at
`verification/flared_exit_fallback_wheel_audit_20261002.json` checks raw XML and
exact root/wheel/installed bytes for 61 package files, four schemas and two assets.
Root270 remains the fully qualified source. Installed CLI capacity solves and
export verification still require new evidence; package equality and focused
contracts do not substitute for that delivery check or release qualification.

The actual CLI delivery check has now completed. The terminal independent audit
at `verification/flared_exit_actual_cli_delivery_audit_20261002.json` verifies
48 invocations (24 inputs through current source and the installed wheel), with
46 complete accepted/exported deliveries and two 2.4-metre negative rejections
without official files. All source/installed pairs match accepted capacity and
layout identity. The assessed 3/4-metre narrow exits deliver nineteen stalls;
the 6-metre controls retain sixty-two. Counts remain equal across the assessed
4-metre rotations and 6-metre rotation pair. Complete report gates and DXF/SVG
geometry/identity checks pass for every accepted delivery, using original input
bytes and budgets.

`verification/flared_exit_fallback_integrated_delivery_qualification_20261002.json`
joins the exact root270/archive source, full1075 regression, paired16 algorithm
comparison, corpus39, installed25 contracts and actual CLI48 evidence after
rechecking their artifact hashes. Earlier installed-CLI-pending statements above
are historical. This qualifies the frozen synthetic development and existing
runtime delivery scope; it does not establish a global capacity optimum,
real-site/human-CAD parity, clean-machine installation or release readiness.
The broader Goal continues with fourteen prospective synthetic inputs frozen
before schedule tuning; their current-source search-only baseline is running
serially after the audited CLI batch, with no outcome presumed from launch.
