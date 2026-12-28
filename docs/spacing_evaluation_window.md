# Bounded evaluation-window experiment

The shared-gate portfolio is not integrated. Its ten supplemental pairs
contain an observed `dual_exit_rotated113` regression from 74 to 70 accepted
stalls. The [failure receipt](verification/shared_gate_portfolio_deadline_regression_20260930.json)
retains identical candidate IDs, unchanged budgets, complete incumbent checks
and incomplete final-phase validation. The third dense seed spends roughly
15 seconds in validation before the fourth, higher-yield phase reaches the
120-second global deadline.

A separate 256-input fork is frozen in `output/spacing-window-20260930`.
The 250-input qualified main and the rejected 255-input ancestor remain
unchanged. No real-site or human-layout reference is available.

This experiment has now failed admission. Its
[failure receipt](verification/spacing_evaluation_window_failure_20260930.json)
preserves all 51 passing contracts and eight completed probes: the shared-gate
cases retain 72 stalls, but `clipped_corner` retains only 72 against the prior
observed 80-stall floor. The remaining left-deeper-step probe and the prepared
25-pair comparison have not run. Integration, full suite and delivery have
not started. The following describes the rejected experiment, not current
qualified main.

The experiment preserves the existing first two candidates and the exact
candidate set inside the configured full-evaluation cap. It only sorts the
remaining slots within that window by greedy raw module count. A cap of
three or less keeps the preceding order, including the second seed. The
remaining candidates outside the window also retain their preceding order.
This changes when a shortlisted candidate receives validation, without
expanding the shortlist or increasing the time or evaluation budgets.

Raw counts remain proposal-order hints. They do not establish feasibility
or authorize promotion; all existing geometry, vehicle, road, engineering,
operational and lock checks are still required. The search report records
the window's before/after identities and raw counts. Expiry during the new
estimate leaves the preceding ordering intact.

Four structural contracts and all 51 shared-gate/spacing contracts pass;
the latter includes complete physical spacing searches. Ruff passes on the
changed files. The sequential worker ran
an ABBA baseline/prototype sequence on the failing dual-exit input and
four preservation probes, then stopped on the clipped-corner failure.
Each physical probe uses the original 120-second
search, 60-second repair and four-evaluation limits. Prior observed capacities
are regression floors, not an optimum oracle. No runtime improvement,
stability, integration, full-suite or installed-delivery claim is made before
the results and their source/artifact hashes are audited.

The first three dual-exit probes all accept 74 stalls, including the
unchanged baseline. They finish in roughly 62–68 seconds, with substantially
more deadline headroom than the preceding 112–120-second failed comparison.
The new version verifies the 74-stall phase third, ahead of the 24-stall
second dense seed, and preserves the same four-candidate shortlist. This
confirms the ordering in an actual solve, but does not reproduce the
preceding deadline loss or prove that its stability problem is repaired.

The failure exposed a separate problem with blanket raw-count sorting.
It displaced an existing asymmetric-wing clearance phase (81 raw stalls)
with a dense grid (103 raw stalls). The dense grid exhausted its 60-second
repair budget, and the phase then ran out of global time. Raw density is
not a measure of accepted capacity or validation cost.

A new isolated 258-input fork, `output/spacing-dense-seed-20260930`, only
reorders the window when its third candidate is an unmodified dense seed.
It preserves existing spacing-first candidates, including the established
asymmetric-wing clearance phase. A new clipped-corner structural regression
checks this priority despite the dense grid's larger raw count; the five
ordering contracts, all 52 complete targeted contracts and Ruff pass.
A clipped-corner ABBA followed by six preservation probes has completed under
the original budgets. The rejected 256-input archive remains unchanged.
The [terminal probe audit](verification/spacing_dense_seed_probes_20260930.json)
verifies all 258 source/archive inputs, 52 contracts and ten physical results;
its artifact hashes were rechecked separately. All four clipped-corner runs
retain 80 stalls with the same layout identity, two dual-exit runs retain 74,
three shared-gate preservation cases retain 72 and left-deeper-step retains 86.
Every accepted result passes the required complete gates. These are reused,
algorithm-informed synthetic probes, not broad stability or optimality proof.

A fresh 25-pair comparison, including three side-dependent
shared-gate cases and separate secondary-only journey proofs, has completed.
The [batch audit](verification/spacing_dense_seed_comparison_20260930.json)
records eighteen accepted baseline cases and twenty accepted prototype cases,
without capacity regressions or observed-floor failures. Two side-dependent
cases improve from no accepted output to 62 stalls and pass separate
secondary-only entry/exit proofs. The thirteen-file
review patch and subsequent 949-test, four-source-CLI and eight-installed
delivery qualification scripts are prepared but have not been executed.

Six [prospective derived wing/shared-gate stress inputs](prospective_wing_shared_stress.md)
are now frozen before any cohort solve. They test whether optional connections
displace useful unequal-wing seeds under the unchanged two-seed cap. Their
serial comparison has completed after the 25 pairs and report-component checks,
but fails admission with five capacity regressions from 13 to 9 or 42 to 33.
The incumbent/connected pairing omits useful unequal-wing geometric seeds
under the two-base cap. The integration guard has stopped admission, and
949-test/source-CLI/installed qualification has not started. These are four
derived configurations and two transform controls, not independent real sites.
