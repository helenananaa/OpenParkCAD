# Shared secondary gate prototype

This change is isolated in `output/shared-gate-prototype-20260930` and has
not been integrated into qualified main. It addresses a concrete limitation:
changing a separate exit to a shared gate, while preserving exit permission,
previously removed that gate from the parallel-ladder generator's proposals.
The [initial evidence audit](verification/shared_gate_initial_20260930.json)
records the frozen source, original inputs and physical validation outcomes.

The prototype considers secondary gates marked `shared` that permit exit.
When a gate also permits entry, its connection is a two-way road with no
parking sides. The actual gate position receives an entrance port with
explicit enter and exit movements. Pavement contacts with existing roads
receive both outbound diverge and inbound merge movements. A shared gate
without entry permission retains an outward one-way proposal. A secondary
gate without exit permission receives no connection in this proposal family.
The existing exit-only construction remains unchanged.

Connections follow each gate's declared inward ray, testing existing road
centerlines nearest first. Gate width must accommodate the configured aisle.
The existing pavement and obstacle checks remain authoritative. Gates are
scanned by ID until two geometric connections succeed; narrow gates and
unconnectable rays do not consume that allowance. This proposes one bounded
connection set, not every gate combination or every primary entrance.

For the new two-way gate roads, heading comes from the ordered centerline
rather than edges introduced by clipping the pavement polygon. Source marker
`shared-gate-ray-1` and candidate field `connected_shared_gate_ids` identify
these proposals. They describe construction provenance, not proof that the
gate is driveable or that every input gate has been considered.

The prototype's eight new contracts and fifteen existing exit contracts
pass. Two unobstructed synthetic inputs, including a 37-degree rotation at
large coordinates, each yield 62 stalls through all original acceptance
gates, where frozen main yields no accepted layout. The obstructed input
still yields no accepted layout; bounded rejection does not prove physical
infeasibility. Earlier failed contract artifacts are preserved in the audit.

An additional road-validation pass keeps the accepted vehicle, roads and
stalls unchanged but makes the secondary shared gate the only active gate.
All 62 stalls pass both entry and exit journeys in each accepted case. This
is standalone road evidence under a separate 60-second validation cap, not
a replacement for original whole-layout checks or part of the search timing.

Before integration, the twelve preceding development cases have been
compared serially against frozen main at unchanged search/repair budgets.
The [paired regression audit](verification/shared_gate_comparison_20260930.json)
verifies all twelve identities match: both sources accept eleven cases and
reject the blocked-gate control, with no capacity gains or regressions.
Total solver time is 639.81 seconds for baseline and 661.10 for prototype
in this single comparison; no general timing benefit is established.
Ten further gate checks are frozen: five new multiple-shared-gate cases and
five reused dedicated-exit regressions. A shared primary can remain usable
when a secondary is narrow or obstructed, so those new cases carry no
physical-infeasibility expectation. Their serial paired evaluation has now
completed and the [supplemental audit](verification/shared_gate_supplemental_20260930.json)
records seven accepted cases in both sources but three capacity regressions:
shared primary plus side gate loses 72 to 62 stalls, and three shared gates
lose 72 to 52 in both original and rotated coordinates. Five reused
dedicated-exit pairs retain their preceding capacities and identities.
Current evidence does not establish broad stability, timing improvement,
capacity optimality, real-site design quality, full CLI behavior or installed
prototype delivery. Those qualifications remain separate requirements.

The first new multiple-shared-gate pair has now exposed a
[capacity regression](verification/shared_gate_first_regression_20260930.json):
with a shared primary and shared side gate, baseline accepts 72 stalls and
the prototype accepts 62. Both pass all complete gates. The prototype's
evaluated ladder candidates all include the side connection; it does not
retain the preceding unconnected ladder candidates. Both searches reach
the configured four-full-evaluation limit. This blocks integration. The
complete batch record is preserved. The following prototype assesses
existing and connected alternatives under the original limits rather than
always replacing existing road geometry.

The separate lane `output/shared-gate-portfolio-20260930` now retains the
first unconnected incumbent and the first connected alternative when the
primary gate permits exit. When the primary is entry-only, the connected
alternative is considered first. Both construction choices still propose
roads and require complete validation. Shared and dedicated exit connections
share the original two-successful-connection cap; retained seed count and
full-evaluation/time budgets remain unchanged. Spacing rebuilds preserve
each seed's actual optional-gate choice, including a shared gate with only
exit permission. No input SiteSpec gate list is removed or altered.

The new lane has 255 frozen source inputs and passes 65 targeted contracts
with five full-solve tests explicitly deselected from that targeted run.
These include nine new portfolio contracts plus updated shared-connection
contracts that examine all connected alternatives and distinguish retained
incumbents in rotation checks. Six reused key cases are now being solved
serially; observed retention floors detect the three regressions, and
separate secondary-only validation checks the two side-dependent successes.
The [six-case portfolio audit](verification/shared_gate_portfolio_initial_20260930.json)
verifies all three capacity regressions are recovered to 72 accepted stalls
with the exact preceding baseline layout identities. Both side-dependent
cases retain 62 accepted stalls and separate secondary-only journeys for
every stall. The obstructed case remains rejected without a physical
infeasibility claim. Source/archive bytes, original budgets, complete gates,
65 targeted contracts and prior reference artifacts are audited; main
remains unchanged at 250 inputs. The
[fresh twelve-pair regression](verification/shared_gate_portfolio_comparison_20260930.json)
has completed and passed its artifact audit: both sources accept eleven
cases and reject the blocked-gate control, without capacity regressions.
Ten identities match. The two increases are deadline-sensitive outcomes
discussed below, not attributed gate-admission gains. Total solver time is
763.60 versus 757.45 seconds in this single comparison, without a general
speed claim. The ten gate-check pairs have completed: nine layout identities
match, but `dual_exit_rotated113` regresses from 74 to 70 accepted stalls.
Its identical 74-stall proposal remains incomplete at the 120-second deadline.
The [supplemental audit](verification/shared_gate_portfolio_supplemental_20260930.json)
retains this failure. Integration has stopped; full suite, CLI and installed
delivery for this prototype have not started. Qualified main remains unchanged.

An interim [cut-corner comparison record](verification/shared_gate_portfolio_deadline_difference_20260930.json)
observes 72 accepted stalls on baseline versus 80 on portfolio. This input
has only one gate, and all eight candidate IDs match between sources.
Baseline leaves the 80-stall candidate incomplete near the 120-second
deadline; portfolio finishes its validation. The observed difference is
retained in the results but is not attributed to shared-gate search
expansion or treated as a general timing benefit. Whole-batch audit has completed.

A second [deadline-stability record](verification/shared_gate_portfolio_deadline_stability_20260930.json)
also retains left-deeper-step results: current baseline accepts 60 stalls
while portfolio accepts 86, with the same eight candidate IDs. The exact
unchanged 250-input baseline source accepted 86 in the preceding run.
Current baseline leaves later validations incomplete near the deadline;
portfolio completes four validations. This is evidence of deadline-sensitive
quality at unchanged source, not a gate-admission capacity improvement.
Even a comparison without capacity regressions cannot establish broad
stability from these single serial pairs.

The [evaluation-window experiment](spacing_evaluation_window.md) investigates
the failed supplemental dual-exit deadline in a new isolated 256-input fork.
It preserves the bounded shortlist and orders its later evaluations by raw
module count; complete acceptance checks and product budgets remain unchanged.
Its 51 contracts passed, but its clipped-corner probe failed admission at
72 versus the prior observed 80-stall floor. All failure evidence is retained.
A new 258-input fork preserves existing clearance-first spacing proposals
while reprioritizing only a dense third seed. All 52 targeted contracts
pass; all ten clipped-corner ABBA and preservation probes pass their
[source/artifact audit](verification/spacing_dense_seed_probes_20260930.json).
The new 25-pair comparison is running, including side-dependent gate proofs.
Neither fork is integrated or a qualified stability result.
