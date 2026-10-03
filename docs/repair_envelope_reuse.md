# Exact envelope reuse within bounded repair

The 266-input straight-envelope optimization passes 216 targeted tests and four
physical probes, but the subsequent full 39-case measurement again returns
72 rather than 80 on clipped corner at the repair/search limits. That failure
is retained and prevents integration. A component microbenchmark speedup and
one successful physical run are not evidence of reliable deadline margin.

A new isolated 267-input descendant caches only immutable conservative envelope
geometry within one `repair_ladder_layout` invocation. Kinematic simulation and
every boundary/obstacle acceptance check still run. The cache key covers all body
geometry/validation parameters, the full sampled trajectory and construction
mode. Numeric values preserve their exact representation, including signed zero
and scalar type; unsupported scalar/object inputs take the original builder path.
Nothing is rounded or transformed to an approximate relative frame. Failed
geometry construction never enters the cache.

The invocation owns an LRU bounded to 1024 shapes. Nested scopes use independent
caches; leaving a scope or raising an exception restores the previous context.
There is no cached feasibility result or lifetime across repair invocations.
The intended reduction is repeated polygon hull/union construction, particularly
between parking prechecks, template construction and final full validation.
Whether those operations repeat enough to help must be measured.

Twelve new contracts are prepared for byte-identical repeated shapes, changed
boundaries/obstacles and holes, repeated simulation, body changes, trajectory
mutation, signed zero, construction modes, eviction, nested exceptions and repair
entry-point scope ownership. Syntax parses. Tests and measurements have not run.
A follow-on waits for the exact current corpus/admission process identities and
runs isolated contracts only after terminal audit. The active 266-input timed
source and all older results remain unchanged. Root still matches the qualified
250-input source; no new integration, commit or release is claimed.

A second follow-on is prepared and confirmed live. After contract success it
runs six serial full physical probes under unchanged budgets: clipped corner,
left-deeper step, both obstacle orientations, then clipped corner and left-deeper
step again. Preservation floors are 80/86/17/17/80/86. Only after all six pass
does it run a separate instrumented clipped-corner diagnostic. Its observer counts
shape-cache hits/misses/evictions without retaining cache or geometry objects.
Instrumented timing is explicitly diagnostic, not qualification evidence. No
speedup or restored capacity is yet claimed for this descendant.

The completed same-source clipped-corner outcomes now have an
[audited diagnostic extraction](verification/clipped_repeat_deadline_diagnosis_20261001.json).
Candidate order and available candidate geometry match, including the same
`spacing-bea314e89d4e71f0756b6f1e` candidate and the same removed stall
`S-PARK-1-P-031`. Both runs first check all 81 parking maneuvers, discover that
only 80 stalls have both road legs, remove that stall, and recheck 80 maneuvers.
The successful repair completes final full validation at 58.9739 seconds; the
failed repair reaches 60.0236 seconds with final road validation still incomplete.
Its candidate contains 80 stalls but is not accepted, so the site retains its
previous complete 72-stall result. This localizes the observed divergence to
post-pruning validation at the unchanged repair deadline. It does not identify
the environmental cause of timing variation or prove that envelope reuse helps.

The prepared raw-probe auditor verifies source lineage, exact input hashes,
unchanged budgets, all acceptance gates, per-stall road coverage, both critical
site repeats and the obstacle transform pair. A separate frozen follow-on waits
for the exact probe process identities before auditing; no unfinished result is
treated as terminal, and missing jobs do not trigger a restart.

Six additional prospective neighborhood inputs are now frozen in
`output/prospective-repair-neighborhood-20261001/manifest.json` before any solve.
Four change the observed clipped corner, stepped wing, wing obstacle and mixed
gate sites; two rigidly transform the new obstacle and mixed gate sites at 47 and
193 degrees with translations. Vehicle, parking, hard-obstacle permissions and
120/60-second, four-evaluation budgets remain unchanged. Static checks cover
finite positive oriented boundaries, gate spans on boundary edges and obstacle
vertices inside the site. These checks do not establish physical feasibility.

The prospective cohort is purpose-designed from observed development inputs,
not an independent field sample. After the required earlier tests and repeats,
serial paired measurement must preserve each positive fixed-root control count,
all physical acceptance gates and both transform count comparisons within each
lane. No optimum is predeclared and no capacity or runtime has been measured on
these six inputs. The existing timed run is not modified or overlapped with an
additional solve.

The full observed-corpus follow-on is now prepared separately at
`output/repair-envelope-corpus-20261001/run_after_probe_audit.py`. It waits for
the exact repeated-probe auditor processes and requires its terminal passed
receipt with unchanged artifact hashes. A failed probe or missing audited result
stops before any corpus solve. On success it runs all 39 cases serially, retains
the maximum historical/completed-source count floors, requires the original
secondary-only journey proofs and transform count comparisons, and executes a
separate terminal raw-result auditor. Source, cases, root baseline and its own
runner/auditor hashes are checked during the run. It performs no integration.
This is a guarded queue, not a claim that the corpus has run or passed.

The ongoing 266-input corpus also records a wide-wing rotation failure: the
original retains 42 stalls, while its 134-degree copy retains only 33. A
[separate raw-outcome diagnosis](verification/wing_rotation_deadline_diagnosis_20261001.json)
finds a 43-to-42 repair in both orientations, removing `S-PARK-1-P-025`. The
original finishes final validation at 58.1394 seconds; the rotated case reaches
60.0315 seconds with final road validation incomplete. This does not establish
equivalence of the entire candidate catalogs, but identifies a second observed
post-pruning deadline failure. The queued 267-input corpus already preserves
42-stall floors and transform comparison for both orientations. No failing
record is replaced, and the repeated four-site probes alone cannot admit it.

The 267-input targeted run now completes with **252 tests passed in 46.43 seconds**,
including all twelve new cache contracts. Raw XML contains no failures, errors
or skips, and every frozen source-input hash is rechecked after execution. The
serial physical probe manager has now started its first clipped-corner run.
Physical capacity, deadline margin, broader corpus and product qualification
remain unproven; the root implementation is not changed.

The first normal clipped-corner probe now completes with **72 stalls below its
80-stall floor**, taking 120.5488 seconds. Thus this descendant already fails
the repeated-probe admission regardless of later outcomes. The remaining five
normal probes continue serially for characterization. The existing raw-probe
auditor will retain this failure, and the queued full corpus will stop before
running cases. No source or active runner is modified to erase the result.

A separate failed-prototype diagnostic is now queued after the exact normal
probe auditor and full-corpus follow-on processes finish. It requires the failed
terminal probe receipt and the corpus queue's terminal no-solve state. Only then
does it run one instrumented clipped-corner solve, counting shape hits, misses,
evictions and construction calls plus nested envelope/resolve/builder durations.
Nested durations overlap and are explicitly diagnostic, not qualification or
paired speedup evidence. This measures whether exact shapes repeat enough to
help rather than assuming that passing cache contracts proves practical benefit.

All six normal probes now complete and their
[independent raw-probe audit](verification/repair_envelope_reuse_repeat_probes_20261001.json)
confirms four floor failures: clipped corner returns 72 in both repeats and
left-deeper returns 60 in both, against 80 and 86 floors respectively. The two
obstacle orientations retain 17 each. All 28 referenced artifact hashes are
rechecked. The full-corpus follow-on ends with zero cases run and no integration.
The separate failed-prototype instrumented diagnostic has started after the
normal runs and audited successors finish. Its measurements remain pending;
the 267-input descendant has no admission or performance success claim.
