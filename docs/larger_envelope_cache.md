# Larger finite repair envelope cache

The 4096-entry compact-key prototype completes six normal probes with
72/86/42/42/80/86 accepted stalls. The mixed clipped-corner outcome rejects its
admission; all failed outcomes remain retained. Its separate scoped diagnostic
is [independently audited](verification/compact_envelope_cache_failed_diagnostic_20261001.json).
Four repair scopes record peak entry counts 1740/1977/4096/3729. Only the third
scope evicts shapes: 6308 misses and 2212 evictions. The corresponding executed
repair reports are ordered 94→36, 72→72, 81→80 and 103→53 stalls. Scope counters
identify pressure concentrated in the difficult 81→80 repair, not uniformly
across the whole site. Aggregate hit rate is 48.98% on this instrumented run.
It processes a different number of requests from the older diagnostic, so this
is not a matched throughput or speedup comparison. Eviction does not establish
that every discarded shape would otherwise be reused.

The new separate snapshot retains 268 source inputs and changes only the two
default cache-capacity literals in production from 4096 to 8192. Its existing
bounded-capacity contract adjusts to the larger limit. Compact exact scalar
keys, simulations, acceptance checks, scope lifetime, candidate order and all
time budgets remain unchanged. This isolates the next capacity experiment from
the previous key-representation change. Shape count is bounded; variable shape
and key sizes mean resident memory is not a fixed byte quantity.

All **265 targeted tests pass in 33.68 seconds**. This is component/regression
coverage, not full product or installed delivery qualification. Six normal
original-budget probes are now started serially with floors 80/86/42/42/80/86,
including both wide-wing orientations and repeats of the two critical larger
sites. No physical result on this snapshot is yet available. It is not integrated;
root's qualified source and all prior receipts remain unchanged. All cases are
observed synthetic development inputs, without a real-site or human benchmark.

The first clipped-corner probe now retains 80 stalls at 106.5545 seconds. This
is one observed success, not repeat stability or a paired speedup measurement.
The remaining five probes continue serially on the same frozen source. A frozen
independent probe auditor waits for exact process identities and checks that
the production change is limited to the two default-capacity literals.

A separate full-corpus follow-on now waits for that probe auditor. Only an
audited passed six-probe receipt with unchanged artifact hashes permits its
39 serial cases to start. Historical capacities, all acceptance gates, the
secondary-only journey proofs and transform count comparisons remain required.
Any failed or missing audited probe result stops before corpus work. Runner and
auditor files are frozen for the queue; it performs no integration or release.
No broader regression or full product qualification has yet run for this version.

All six normal probes and their
[independent raw-result audit](verification/larger_envelope_cache_repeat_probes_20261001.json)
now pass with counts **80/86/42/42/80/86**, no retained-floor failures and matching
wide-wing transform counts. Clipped-corner repeats finish at 106.5545/106.9601
seconds; left-deeper repeats finish at 92.4727/88.6513 seconds. These two repeats
do not prove general latency stability or global capacity. Every referenced
artifact hash is rechecked after the terminal audit. The gated full 39-case
serial run has now started and completes offset rectangle at its 66-stall floor.
Broader admission and full product qualification remain pending; root is unchanged.

The subsequent six-input prospective neighborhood comparison is now prepared at
`output/larger-envelope-prospective-20261001`. Its control source copies all 250
qualified root inputs with exact hashes; the candidate remains the frozen 268
inputs. No prospective solve has run. A guarded follow-on waits for the exact
full-corpus processes, requires passed terminal admission with unchanged raw
artifacts, then measures twelve outcomes serially with alternating lane order.
It preserves the cohort's original predeclared policy: no loss of positive
control capacity, complete physical gates, and transform-count equality within
both lanes. Any control transform defect is retained as failed evidence rather
than silently exempted. The independent auditor recomputes every pair and gate.
Timing is descriptive, with one run per lane/case; these purpose-designed
derivatives are not independent field samples. No integration is performed.

A concrete 26-file review patch and product qualification requirements are now
prepared at `output/larger-envelope-qualification-20261001/integration-file-plan.json`.
Eight existing inputs change and eighteen are added, matching the frozen 268
source inputs. Expected full test count is 1056, with the existing combined
80% coverage floor. Sixteen source and sixteen installed CLI export cases retain
all previous floors and add the 134-degree wide-wing 42-stall case. Runtime
JS/CSS bytes are separately frozen. Passed observed and prospective admissions,
complete full tests, package/schema/asset byte checks, exact source/installed
count and layout identity, and a terminal independent audit remain required.
This preparation does not execute integration, the full suite, CLI deliveries
or a wheel build; root remains unchanged.

The qualification helpers are now concretely prepared and statically validated
in `output/larger-envelope-qualification-20261001/qualification-preflight.json`.
Their delivery case map and independent report-audit floors match the review plan;
all eight helper sources parse. Preparation rechecks the 250-input root baseline
and frozen review artifacts. No qualification or integration stage has executed.
The observed timed corpus has 26 of 39 outcomes completed without floor failures.

A separate terminal observer is prepared for a state-file lifecycle defect in the
frozen prospective runner. Its original auditor hashes pending state; the runner
subsequently writes terminal state. The observer waits for both exact manager
identities to stop, reconstructs the pending bytes to verify their original hash,
retains and verifies the original receipt and other artifacts, then repeats the
unchanged raw twelve-outcome audit against final state. Its own receipt references
the final immutable state. The predeclared policies remain unchanged; a failed
control transform still rejects admission. This observer is prepared, not run;
its passing terminal receipt is required by the new integration guard.

The terminal observer and a separate guarded qualification manager are now live
and waiting on exact preceding process identities. The latter freezes its helper
and preflight hashes, requires the passing immutable terminal prospective receipt,
then executes local integration, full qualification and the independent terminal
qualification audit sequentially. Any missing or failed predecessor, helper drift
or nonzero stage stops without restart. It performs no commit, push or publication.
At queue creation the observed corpus has 30 of 39 completed outcomes with no
floor failures; prospective measurement and every qualification stage remain
pending. Waiting processes do not prove any admission or full-product success.

On 2026-10-02 all 39 observed outcomes and their independent admission audit pass,
with no floor failures or transform differences and both secondary-only proofs
complete. The old manager handles are missing; their original states are retained.
The unstarted six-input paired cohort now runs from the separate
`output/larger-envelope-prospective-resumed-20261002` directory with unchanged
sources, budgets, order and strict policy. Its audit hashes immutable outcomes
separately from mutable manager state. Neither integration nor full product
qualification has started; the earlier waiting queues are historical records.

Fresh dated helpers at `output/larger-envelope-qualified-20261002` now preserve
the reviewed patch, 1056-test expectation and sixteen deliveries per lane. Their
static preflight checks the root baseline, helper syntax, delivery/report-audit
floor maps, original artifacts and live resumed predecessor identities. A new
frozen manager waits for those exact handles to stop and for passed resumed
admission, then runs integration, qualification and terminal audit sequentially.
This replaces the execution path, not the old frozen evidence. No stage beyond
preparation/waiting has run. The first new control result is 75 accepted stalls;
the paired candidate result and complete prospective admission remain pending.

The resumed six-pair admission now passes all twelve outcomes: control/candidate
counts 75/75, 54/89, 25/25, 0/19, 25/25 and 0/19. No positive control capacity is
lost; both transformed pairs match within both lanes. All accepted outputs have
complete physical gates. All 39 audit artifacts are rechecked. The guarded new
manager integrates exactly eight changed and eighteen added inputs, with all
268 root source hashes verified. Source CLI delivery qualification is running;
full tests and installed delivery remain pending. The old 927-test qualification
applies to the preceding root only. No commit or publication has occurred.

Current full regression now passes all 1056 tests without failures, errors or
skips, with 84.8133 percent combined coverage. Raw XML, coverage and all receipt
artifact hashes are independently rechecked. All 268 root inputs remain frozen.
The built/installed local wheel has 61 byte-matching package files and four
byte-matching schemas; existing development dependencies are reused. Installed
CLI qualification is running and the first case matches source at 41 stalls and
exact layout identity. Complete installed delivery and terminal audit remain
pending; no full product, field performance or publication claim is made.

Terminal local qualification has now completed. All sixteen installed CLI cases
match source capacity and layout identity. The independent terminal audit checks
32 raw reports, 1056 tests, 84.8133 percent combined coverage, 61 package files,
four schemas and two viewer assets. All 11 terminal artifact hashes, 32 report
hashes and 268 root input hashes were rechecked after termination. This is local
synthetic qualification with existing dependencies, not field or release proof.
No source changes, commits or publication follow this terminal audit.
