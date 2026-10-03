# Product quality goal

Current evidence snapshot: [2026-10-03 closeout](verification/generation_quality_closeout_20261003.json).
The qualified root still matches all 271 frozen inputs from the completed
adaptive-order qualification: 1087 passing full-regression tests, 84.88%
combined line/branch coverage, 37 installed contracts and 76 actual CLI calls.
The full suite is retained hash-verified evidence, not a new run on October 3.

The isolated lateral-placement comparison completed its 30-cell development
gate, but the subsequent 44-cell new-case comparison stopped after 29 recorded
cells. The controller records a nonzero worker exit; the cause is not established.
Its 47-case incumbent and combined 1102-test gates did not run. The separate
viewer revision and lateral prototype remain unintegrated, and the queued
whole-CLI profiler produced no solve timings. These are incomplete experiments;
all original snapshots, partial results and failure records remain under output/.
No qualification processes were found at closeout. The broader product-quality
goal remains unfinished; the following iteration notes are historical records.

Activated on 2026-09-26. The priority is useful, verifiable parking-layout
generation on unfamiliar sites. This is an active development goal, not a
release acceptance statement.

## Working sequence

1. Eliminate representation-dependent failures. A rigid rotation or translation
   of a supported site must not destroy its feasible road and parking geometry.
   Cover geometric equivalence and at least one complete vehicle journey case.
2. Freeze a broader synthetic development and holdout corpus before tuning new
   search rules: oblique boundaries, entrance offsets, concavities, obstacle
   placements, and infeasible controls. Record accepted capacity, complete
   journey coverage, failure class, elapsed time, and candidate-budget usage.
   Transformed copies are robustness tests, not independent real-site samples.
3. Use observed failure cases to expand bounded road placement and local repair.
   Compare equal-budget baseline and proposed searches, including rejected and
   timed-out cases. Preserve vehicle geometry, margins, locks, and hard gates.
4. Reduce repeated geometric/vehicle work where profiling demonstrates cost.
   Cache identity must include all inputs that affect validity. Verify complete
   solve latency, not just an isolated helper.
5. Make results understandable in the supported CLI/project/viewer workflow:
   which checks ran, why candidates failed, which layout owns the evidence,
   and whether search stopped early. Verify saved/exported geometry matches the
   accepted candidate.

Real survey and human-CAD comparisons require actual permissioned inputs. Until
available, report synthetic evidence and do not equate a discrete-model optimum
with whole-site capacity or claim professional-design parity.

## Iteration 1: oblique ladder geometry

Reproduction on the existing rectangle: at 0 and 90 degrees, one base skeleton
and four spacing variants were generated; at 17, 37, 143 and 217 degrees the
same site produced no geometric corridor. Transforming the world-aligned
bounding box inflated the local extent and pushed roads beyond the site.

The generator now takes bounds after projecting the usable geometry into its
entrance-aligned frame. The cross-aisle span sampler uses that same frame.
This corrects candidate construction without weakening geometry or vehicle
checks. The broader dominant-axis selection heuristic remains separate work;
this iteration does not claim arbitrary search-wide rotational invariance.

Regression coverage lives in `tests/test_ladder_rotation.py`: three existing
synthetic geometries at five oblique headings, inverse-transformed road/stall
comparisons, and a 37-degree rectangle with all 24 retained journeys verified.

Verified on the local working tree based on `12630c5`:

- New rotation suite: 16 passed in 42.86 seconds.
- Existing parallel-ladder generation, search, integration, road traversal and
  spacing suites: 51 passed in 192.88 seconds.
- Repository Ruff check and `git diff --check`: passed.
- Real `python -m openparkcad solve` on the 37-degree rectangle: 24 stalls,
  road traversal passed with coverage 24, and engineering valid. DXF, SVG,
  report, review bundle and manifest were written under
  `output/goal-quality-20260926/`. The four manifest output hashes were checked;
  report and review official layout identities agree.

These are focused checks, not a rerun of the complete historical qualification.
Test durations include shared-host activity and are not a performance benchmark.
The goal remains active; the next iteration is broader synthetic characterization.

## Iteration 2: frozen unfamiliar synthetic sites

`tests/fixtures/generation_quality/manifest.json` freezes ten new geometries:
four development, four holdout and two negative controls. Public-schema,
fixture-hash, active-vehicle-check and split checks pass (11 tests). The corpus
protocol and limitations are in its README.

`tools/benchmark_generation_quality.py` runs isolated, time-limited workers and
archives exact computation sources, including dirty worktree changes, before
execution. It rejects source drift and counts errors/timeouts separately from
layouts that were assessed but not accepted. This is ladder-search evaluation,
not complete CLI latency or real-site validation.

The initial run completed all ten cells in
`output/generation-quality-20260926-baseline/`, with zero worker errors or hard
timeouts and both negative controls rejected. It produced accepted layouts on
six of eight positive geometries:

| Split | Case | Verified stalls |
| --- | --- | ---: |
| Development | offset_left | 21 |
| Development | clipped_corner | 36 |
| Development | tapered | 36 |
| Development | interior_obstacle | 22 |
| Holdout | offset_right | 24 |
| Holdout | rear_notch | 0 (no generated corridor) |
| Holdout | two_obstacles | 39 |
| Holdout | oblique_parcel | 0 (validation failure and incomplete candidates) |

Several searches hit the evaluation-count or time budget. The zeroes do not
prove physical infeasibility. The receipt is
`docs/verification/generation_quality_20260926_baseline.json`; it pins source
hashes and the archived source, Python/dependency versions and cell outcomes.
It predates the scoped-exclusions fix below and is baseline characterization,
not qualification of later source or an estimate of real-site capacity.

## Iteration 3: consistent vehicle exclusion semantics

Road occupancy previously used raw `site.obstacles` only. Reproduction showed a
complete journey passing through a hard swept-path-only reserved barrier;
reserved areas, features, routes and declared clearances could be omitted.
Advisory obstacles could also be incorrectly treated as hard. Journey identity
did not change when those declarations changed.

Road occupancy now uses the same swept-path exclusion resolver as the site
constraint layer. Requested journey identities include normalized effective
exclusion geometry and a new template revision, so earlier evidence cannot be
silently reused. Hard physical obstacles preserve their existing all-scope
contract; scoped restrictions on other declarations and advisory status are
respected.

The added regressions exercise actual motion and complete journeys, plus stale
evidence rejection. Core motion, traversal, contract, site-constraint and parking
adapter suites: **71 passed in 17.45 seconds**. Integration/export/project/repair
and rotation suites: **64 passed in 130.79 seconds**. Repository Ruff and diff
whitespace checks pass. This focused verification does not replace a full
release qualification.

Next diagnostic lead: the oblique holdout's first repair retained 24 stalls,
but finalization dropped one via `perpendicular_90_proxy`, leaving 23 journeys
that individually passed. The fixed-geometry repair guard correctly rejected
the altered layout. Replaying its learned conflict graph identifies
`S-PARK-2-P-014` with `access_envelope_not_in_drivable_aisle`; investigate access
edge selection and rotation sensitivity rather than weakening the guard. Using
this case for tuning consumes it as a holdout; a fresh holdout must be frozen
for evaluating that next change.

## Iteration 4: stable frontage selection

The generated oblique stall's true 2.5 m frontage was 2.48e-15 m from its aisle,
while a 5 m side touched the aisle at a corner with computed distance zero.
Distance-first sorting selected the side. Candidate edges already accepted by
the existing 1e-5 m contact tolerance now tie on distance and use frontage-width
fit to choose the entry edge. Geometry, contact tolerance, validation thresholds
and fixed-geometry repair guards remain unchanged.

Access-rotation, existing maneuver and expanded corpus checks: 48 passed in
6.13 seconds; Ruff and whitespace checks pass. Two fresh synthetic holdouts were
frozen before implementation. Full search completed in
`output/generation-quality-20260926-frontage/`: oblique_parcel now accepts 24
stalls (previous baseline: zero), fresh_oblique47 accepts 36 and fresh_taper113
accepts 28. All retained stalls have complete passing journeys and the selected
repair geometries are preserved. The v2 holdouts have no measured pre-fix baseline.

Spacing, repair and ladder-rotation suites: 56 passed in 313.84 seconds, for
104 focused tests this iteration. The source/fixture hashes still match the
run's archived snapshot. Receipt: `docs/verification/frontage_rotation_20260926.json`.
All three searches exhausted the 120-second budget; this is functional recovery,
not a capacity optimum or isolated latency result. Regression tests overlapped
the shared-host characterization.

Next: profile complete candidate validation on a fixed supported case, identify
repeated geometry/vehicle computations, and measure any optimization with equal
inputs and full retained-layout checks. Also retain the rear-notch topology gap
as outstanding generation work; performance improvements alone do not close it.

## Iteration 5: remove redundant swept-geometry work

A complete rectangle spacing search under cProfile made 192,444 footprint
constructions and 194,601 geometric unions. Vehicle footprints consumed 25.54 s
and conservative swept envelopes 43.31 s cumulatively (overlapping totals).
The search took 59.85 s and retained 24 fully verified stalls.

The footprint constructor now transforms its four vertices directly using the
same rotation convention, rather than creating a polygon and two transformed
copies. Between-sample envelopes take the convex hull of the two-footprint
collection directly: it has the same convex hull as their union. The final
union of all slabs remains. No sampling, vehicle margin, collision threshold,
validation gate or motion template was relaxed.

Differential tests compare the prior affine-transform/union construction across
432 poses, 20 sampled-path configurations and 400 obstacle placements; exact
contact is also covered. Together with existing envelope, kinematic and scoped
exclusion checks, 78 tests pass. The profiled after-run takes 40.81 s with the
same 24-stall layout identity and journey coverage. Profile overhead means these
figures alone are not an ordinary search-latency claim.

Unprofiled before/after comparisons completed as six sequential fresh processes,
alternating execution order, with frozen source trees and identical input under
`output/performance-20260926/`. No agent-started regression run overlapped these
measurements. Before runs took 52.82 / 53.86 / 45.97 s; after runs took
24.08 / 30.39 / 26.03 s. Median search time decreased from 52.82 to 26.03 s
(50.7%), with identical layout identities and 24/24 journey coverage in all six
runs. These are shared-host measurements of this one complete bounded ladder
spacing search, excluding legacy generation and CLI exports; not a general
all-site or isolated-host latency guarantee.

Receipt: `docs/verification/swept_geometry_performance_20260926.json` includes
both source trees' hashes, dependency versions, profile counts, and each measured
result. The same-budget oblique search completed under
`output/generation-quality-20260926-geometry-speed/`: it still accepts 24 stalls
within 120 seconds. The first valid candidate completed in 29.90 s, but the
54-stall candidate remains incomplete at its 60-second repair/road limit
(33 journeys covered). This does not establish improved capacity on that case.

Full regression with branch coverage completed: 682 passed and one stale template
revision assertion failed, in 1,250.48 s, with 84.25% total coverage. Its artifacts
are `output/performance-20260926/full-tests.xml` and `full-coverage.json`.
This result predates terminal-search integration and is not a clean full-suite pass.
Further work must address dense-candidate validation cost as well as the still
unsupported rear-notch road topology.

The running full suite exposed a stale literal in
`test_generated_ladder_all_retained_stalls_have_complete_journeys`: it expected
the previous template revision, despite the intentional scoped-exclusion
revision above. The assertion now expects the new revision, and all three tests
in `test_ladder_journey_closure.py` pass (9.72 s). The already-collected full run
still contains the old assertion; its eventual result must be reported with
this distinction, not relabeled as a clean full-suite pass.

## Next experiment: bounded terminal stations for concave parcels

A read-only prototype on `rear_notch` explains its empty candidate set: the
generator extends every parking aisle to the parcel's maximum local depth,
placing the far connection across the notch. Stopping the road centerlines at
35 m instead of 57 m yields a valid two-aisle skeleton. With the existing 0.65 m
spacing, CP-SAT packing and the unchanged complete repair/validation gates,
the prototype retains 12 stalls, with 12 complete journeys and valid engineering
checks. Evidence is in `output/performance-20260926/notch-prototype.json` and
`notch-prototype-journeys.json`. This is not integrated generation or an
independent holdout result; the case is now used for development.

The planned search change is a bounded set of terminal stations derived from
usable-boundary vertices in the entrance coordinate frame. Existing full-depth
candidates should remain first, and fallback stations must survive spacing
candidate reconstruction. Regressions must cover rotation, unchanged rectangle
geometry, negative cases, and final full-journey acceptance. Vehicle dimensions,
sampling and safety margins remain unchanged.

The three-aisle prototype additionally exposes an undeclared connection between
the entrance throat and the collinear middle parking aisle. Their physical
junction currently has two node IDs. This must be resolved explicitly in the
graph and validated, rather than suppressing the intersection check. Production
sources remain unchanged during the full regression run.

The isolated follow-up prototype now derives its terminal station from boundary
vertex depths (longest first, at most five stations including full depth),
merges a coincident parking-aisle start node into `N-GATE`, and explicitly adds
the two directed straight movements between throat and parking aisle. The
three-aisle skeleton then has no validation issues and retains **18 stalls with
18 complete journeys**, geometry preserved and engineering checks passed. The
two-aisle result remains 12/12. No intersection validator is suppressed.

Inverse-transform comparisons at 17, 37, 143, 217 and 323 degrees preserve every
road to within 1.1e-9 m. Both `too_narrow` and `gate_barrier` still yield zero
prototype candidates. These checks establish prototype geometry consistency,
not complete journeys at every rotation or integrated search behavior. Scripts
and results are under `output/performance-20260926/`:
`probe_terminal_candidates.py`, `check_terminal_rotation.py`,
`notch-terminal-graph-prototype.json`, and `notch-terminal-rotation.json`.
Production integration must still preserve explicit terminal provenance across
spacing variants and bound candidate enumeration within the search budget.

## Iteration 6: integrate bounded terminal fallback (in progress)

The production ladder generator now tries the existing full-depth construction
first. If it fails complete skeleton validation, it tries at most four shorter
terminal stations derived from usable-boundary vertex depths, longest first,
and retains the first valid station for that axis/policy/aisle-count combination.
This is a bounded fallback, not an exhaustive search of shorter road lengths.
Retained fallback skeletons carry `terminal_u`; spacing reconstruction passes
this station through explicitly. Reports count terminal attempts and retained
fallback candidates. Existing full-depth valid geometry remains preferred.

Coincident throat and central parking-aisle junctions share `N-GATE` and declare
both directed straight movements. All candidate skeleton validation issues now
cause rejection; no undeclared-intersection exemption is used. Vehicle and stall
dimensions, swept checks, margins, repair gates and final validation are unchanged.

Before production integration, the isolated implementation passed 31 focused
geometry/generator/rotation tests and the official-search rear-notch test
(at least 18 retained stalls with complete journey coverage). New tests in
`test_ladder_terminal_search.py` first reproduced the production empty candidate
set, then passed against the isolated implementation. A further 16 checks passed
after adding terminal-attempt accounting. Production integration is now complete;
the broader related regression passed **83 tests in 306.98 s**, with its result
saved at `output/terminal-search-staging/integration-tests.xml`. This run covers
terminal generation, existing generators, rotation, spacing, journey closure,
integration, search and reports. It was collected before the follow-up report
fields below; those are being checked separately. Same-budget corpus
characterization and exported-artifact checks remain to be completed.

Follow-up inspection found that the outer report selected a fixed set of counts,
so generator terminal counters were not yet visible to users. The search report
now includes `terminal_attempts` and `terminal_fallback_retained` (base skeletons
retained after the cap), and every evaluated or unfinished candidate row includes
`terminal_u` (metres along the entrance-aligned local axis, or null for the
original full-depth construction). The complete terminal test file then passed
**10 tests in 77.13 s**, verifying accepted-result reporting as well as incomplete
rows; receipt: `output/terminal-search-staging/terminal-report-tests.xml`.

The full 12-case frozen synthetic corpus is now running at
`output/generation-quality-20260926-terminal/`, with the existing per-case
120-second refinement and 60-second repair limits, four full evaluations and
two base skeletons. Each worker has a 180-second hard outer timeout. The run
started after the long integration tests ended; brief structural/report checks
and delivery-file verification subsequently overlapped it. Timing remains a
shared-host description, not an isolated-host speed claim. The runner snapshots runtime
sources and checks their hashes before and after every worker. The original
baseline includes earlier code changes as well, so a comparison is cumulative
product progress, not isolated attribution to terminal fallback alone.

Early characterization exposes a regression that blocks acceptance of this
iteration: `clipped_corner` drops from 36 to 24 verified stalls. Its shortened
three-aisle alternatives have higher prefilter scores and consume the capped
base-candidate slots/evaluation budget. All four evaluated candidates are valid,
but four other spacing candidates are not evaluated. `offset_left` remains
21/21. Finish the frozen run, then revise candidate admission and evaluation
allocation so expanded search does not crowd out established full-depth
solutions. Do not describe this iteration as an across-site capacity gain.

An uncapped candidate audit confirms the old two-aisle full-depth skeleton still
exists (score 49.49) but is ranked behind two shortened three-aisle skeletons
(57.20 and 51.41), which occupy both base slots. The new crowding regression test
fails against production. In the isolated staging module, sorting full-depth
seeds before fallback seeds restores admission while retaining a fallback in
the second slot; ten fast structural/report checks pass. This ranking change
is not yet in production and does not yet establish restored 36-stall capacity.
Audit: `output/terminal-search-staging/candidate-admission-audit.json`.

The fourth completed corpus case, `interior_obstacle`, retains 48 verified stalls
versus 22 in the original baseline. Full corpus results remain pending.

Cases five and six retain 24/24 for `offset_right` (unchanged) and 18/18 for
`rear_notch` (previously no accepted layout). The latter confirms the integrated
fallback under the frozen runner rather than only the targeted test.

The 12-case run completed without worker errors or hard timeouts. Both negative
controls rejected correctly. `two_obstacles` remains 39, `oblique_parcel` retains
24, and `fresh_oblique47` remains 36. However, `fresh_taper113` regresses from its
previous 28 accepted stalls to zero: all four candidates finish and fail final
validation, rather than timing out. Consequently this iteration is not accepted.
The complete source-pinned receipt is
`docs/verification/terminal_search_20260926_before_admission_fix.json`.

Inspection of the missing previously accepted skeleton reveals an undeclared
intersection between the throat and middle parking aisle, whose centerlines are
offset by approximately 1 m. Their distinct nodes must not be merged. The
generator now declares a junction in the shared pavement with directed
merge/diverge movements when the entrance and parking bands overlap; complete
skeleton and vehicle validation still apply. The full-depth-first admission
change has also been integrated. `test_ladder_terminal_search.py` now checks the
offset connection and complete official-search floors of 18 (`rear_notch`),
28 (`fresh_taper113`) and 36 (`clipped_corner`). All **14 tests passed in
277.51 s**, restoring those verified minimum capacities. Receipt:
`output/terminal-search-staging/admission-merge-tests.xml`.

A comparison against the prior frozen source archive checks both capped base
skeleton IDs and every expanded spacing-candidate ID, in order. Six cases change:
`offset_left`, `clipped_corner`, `offset_right`, `oblique_parcel`,
`fresh_oblique47`, and `fresh_taper113`. The other six have identical candidate
identities and order. The audit is
`output/terminal-search-staging/admission-spacing-impact.json`; this supports
scoping the next same-budget run to the six changed cases, not claiming a fresh
full-corpus execution. That run is active at
`output/generation-quality-20260926-admission-merge/` with fresh source snapshots.

Eight additional fast geometry checks pass for entrance offsets 1.0, 3.0, 5.9
and 6.1 m at 0 and 37 degrees. They verify the declared junction belongs to both
actual pavement polygons, and separated pavement receives no direct merge.
These brief tests overlapped the shared-host characterization; they are not
extra capacity searches. Its first result improves `offset_left` from 21 to
42 fully verified stalls. Remaining affected cases are still pending.

The next affected-case results are `clipped_corner` 36 (restored),
`offset_right` 48 (previously 24), and `oblique_parcel` 54 (previously 24 after
the frontage fix). All retained stalls have complete journey coverage. The
oblique search still reaches its time budget; its capacity is not an optimum.

The six-case rerun completed: offset-left 42, clipped-corner 36, offset-right 48,
oblique-parcel 54, fresh-oblique47 36, and fresh-taper113 60. Every retained stall
has complete journey coverage; no worker errors or outer timeouts occurred.
Source-pinned receipt: `docs/verification/terminal_search_20260926_admission_merge.json`.
The unchanged six cases retain their prior evidence through the candidate
identity audit, not a newly executed twelve-case run. The 113-degree case was
examined to fix the offset junction and is now a development regression despite
its historical `holdout_v2` fixture label; it is not independent evidence of
generalization after that fix. Timed-out/unassessed candidates remain disclosed.

A full CLI solve/export of `rear_notch` completed at
`output/goal-terminal-delivery-20260926/` with 18 stalls and 18 complete journeys.
The DXF, SVG, report, review bundle and manifest passed the delivery consistency
verifier: 24 DXF road/stall objects and 18 matching DXF/SVG trajectories. Current
computation-source hashes match the six-case characterization. The checked-in
receipt is `docs/verification/terminal_delivery_20260926.json`.

The current-version full regression completed: **705 passed in 1089.56 s**, with
**84.35% combined line/branch coverage** against the unchanged 80% requirement. A
281-file source/fixture snapshot is saved under `output/generation-quality-final-20260926/`.
Authoritative result paths are `tests.xml` and `coverage.json`. Code, tests,
fixtures and tooling were verified unchanged against the snapshot at completion.
Only documentation and delivery receipts were updated during the run.
The earlier 682-pass/one-stale-assertion run remains historical evidence.
User-facing behavior, results, limits and reproduction commands are summarized
in `docs/generation_quality.md` and linked from the main README.
Current acceptance receipt: `docs/verification/generation_quality_final_20260926.json`.
Ruff passed across `openparkcad`, `tests` and `tools`.

The offline viewer was generated successfully at
`output/goal-terminal-delivery-20260926/review.html`. Live browser interaction
could not be verified: the browser tool's security policy rejected local
`file://` navigation (only HTTP/HTTPS allowed) and explicitly forbade workarounds.
No alternative transport or browser was used to bypass that restriction. The
empty temporary tab was closed. Export/data consistency results do not stand in
for a live viewer-interaction test.

## Development-wheel verification

The initial no-isolation build failed because the local environment lacks
`setuptools.build_meta`. The standard isolated build then succeeded with
setuptools 84.0.0 and wheel 0.48.0; test-environment dependencies were unchanged.
The wheel is under `output/generation-quality-final-20260926/dist/`. Its 61 Python
modules and viewer assets match the source byte for byte, with no missing or
extra packaged modules/assets.

A `--no-deps --target` install into a fresh output directory succeeds. A process
started outside the repository with `-I` verifies the resolved imported package
path points to that installation, then renders the same review bundle. The
installed and source HTML outputs are byte-identical. The path assertion accounts
for the H: workspace alias resolving to E:; its first unnormalized comparison
was a harness error, not a package defect. Runtime dependencies are reused from
the test environment; a completely fresh dependency installation and full
installed-wheel solve were initially pending. The installed-wheel solve has now
completed successfully with 18 stalls and 18 complete journeys. All imported
OpenParkCAD modules were asserted to reside under the installation directory.
Its DXF/SVG/report/review/manifest pass delivery consistency verification, and
the layout identity exactly matches the source CLI result. This functional run
overlapped source regression and is not a latency comparison. A completely fresh
dependency installation remains unverified. Receipt:
`docs/verification/generation_quality_wheel_20260926.json`. This is a local
development artifact with version 0.3.0, not a tagged or published release.

## Remaining validation-cost investigation

Read-only inspection of the existing after-optimization profile shows
`evaluate_motion` at 30.10 s cumulative across 3,133 calls and final journey
rechecks at 9.33 s across 36 calls. Totals overlap. In contrast, repeated
`road_allowed` geometry unions consume 0.49 s, so adding an occupancy cache is
not the next priority on this evidence.

The earlier 37-degree delivery uses 679 road-transition references across 24
journeys, with 134 unique transition IDs. This suggests an experiment in reusing
identical road-piece checks within one immutable validation invocation, but
transition IDs alone do not prove cache safety or speedup. Any future experiment
must bind vehicle, policy, start pose, motion and the full occupancy snapshot,
exclude stall-dependent parking checks, and retain every journey's continuity
and coverage checks. No such cache has been implemented or claimed validated.

## Delivery consistency verifier

`tools/verify_generation_delivery.py` verifies the input and four output hashes,
report/review/manifest identity, full recorded journey coverage, geometry digest,
and DXF object IDs and polygons against the official review geometry. Every DXF
trajectory must match the review's sampled coordinates and layout identity.
SVG verification also compares the boundary transform, each official stall
polygon and every trajectory to the review, allowing only the exporter's
millimetre rounding. An altered SVG stall is rejected even when its file hash
is updated. No generated layout or original delivery file is modified by these
negative probes.
It supports metre-coordinate exports, not source-coordinate restoration, and
does not rerun physical feasibility or approve a design.

The prior 37-degree CLI delivery passes with 24 stalls, 29 DXF road/stall objects
and 24 matching trajectories. A copied DXF with one stall vertex moved by 0.2 m
is rejected even when its manifest file hash is updated; originals are preserved.
The negative probe is in `output/delivery-verifier-negative/`. This checks the
verifier against existing artifacts. Terminal-search CLI export verification was
subsequently completed, as recorded above and in `terminal_delivery_20260926.json`.

## Subsequent iteration: invocation-local final road checks

After the 705-test milestone, `road_traversal.py` now reuses final road-piece
checks within a single validation call. Exact immutable pose and motion tuples
are the keys; the closure binds the fixed vehicle, policy and road occupancy.
No entry survives a validation invocation, and no parking piece uses this cache.
Per-journey continuity, parking containment and complete trajectory assembly
remain unchanged. Failed piece results are reused only in the same context.

On `parallel_ladder_traversable_site.json`, three alternating fresh-process
before/after pairs all pass 20/20 journeys and produce identical complete JSON
records after removing only elapsed time. Median full road-validation latency
is 8.191 -> 6.908 seconds (15.7% reduction). Final road checks fall from 544 to
125, while all 40 parking checks remain. This is a fixed synthetic layout,
not an end-to-end search, a real-site benchmark or a statistical speed guarantee.
No agent-launched tests overlapped these timings.

Five new cases cover successful/blocked full-record equivalence, nanometre-scale
key changes, changed vehicle/policy/obstacle contexts, continuity rejection on
cached journeys, and shared-road reduction with exact trajectory preservation.
The targeted road/journey/constraint/export suite passes **88 tests in 84.10 s**;
whole-repository Ruff and whitespace checks pass. A first test assumption that
two stalls necessarily share exact road pieces was disproved; the small-layout
check now requires equivalence, while the 20-stall ladder establishes reuse.

`docs/verification/road_recheck_reuse_20260926.json` records source hashes,
six raw timing rows, regression results and artifact hashes. Reproducible local
artifacts, the previous module and source archive are under
`output/road-recheck-20260926/`. The previous full-suite coverage result and
installed wheel predate this change; neither is claimed as current qualification.
Goal remains active: real-site quality evidence and broader search capability
are still outstanding.

## Subsequent iteration: explain search limits and correct completion counts

`road_network_search.py` now records additive `budget.exhaustion_reasons`,
candidate-level `budget_reasons` and `counts.attempted_evaluations`. It distinguishes
the full-evaluation cap, refinement deadline, repair deadline, repair round cap
and unfinished requested road validation. Simultaneous limits remain visible.
The legacy aggregate exhausted flag and report version remain compatible.

The audit found unfinished requested road checks previously counted as fully
evaluated unless another deadline or repair status marked them incomplete. They
now remain incomplete, are excluded from verified/full counts and cannot be
promoted. A first-improvement stop remains distinct from exhaustion. No geometry,
candidate ordering or configured limit is relaxed.

Seven deterministic report cases and the existing search, spacing and repair
suite pass: **56 tests in 159.76 s**. Whole-repository Ruff and whitespace checks
pass. Fresh frozen-corpus runs retain 18/18 verified journeys and the previous
official identity on `rear_notch`, with four attempted/full evaluations and
`full_evaluation_limit` explaining the remaining four candidates. `gate_barrier`
remains unaccepted, correctly without budget exhaustion. These runs overlapped
regression tests, so their elapsed times are not performance evidence.

Evidence: `docs/verification/road_search_budget_20260926.json`, with runtime source
archive, input hashes and detailed outputs under `output/road-search-budget-20260926/`.
The original holdout label on the notch case is historical; it has been consumed
for development. Full-suite and wheel qualification still refer to the earlier
milestone. The readable field guide is in `docs/generation_quality.md`; no live
browser-interaction verification is claimed.

## Subsequent investigation: alternative perpendicular approach directions

An isolated research probe tried the default reverse-in motion, then both
opposite aisle-approach directions for stalls whose default motion hit occupied
neighbor stalls. It kept the existing vehicle model, margin, geometry,
obstacles, repair selector and complete final checks. No runtime source was
changed by this probe.

On the 30-stall dense rectangle, the default repair and approach probe both
retained 12 stalls with 12 complete journeys. The probe made 60 extra direction
attempts across 30 initial failures, recovered no valid motion, and learned the
same 45 pair conflicts. On a derived 20-stall configuration with every third
catalog stall omitted, both modes retained 11 stalls with 11 complete journeys;
36 extra direction attempts recovered no motion and learned the same 17
conflicts. In each pair the final layout identity and road record match after
excluding elapsed time and the remaining time budget. The second case is a
development perturbation of the first synthetic fixture, not independent data.

The direction-only fallback is therefore not integrated. These cases do not
prove it can never help on other geometry. The next algorithm question is whether
alternative turn placement, or joint choice of parking motions and retained
stalls, can reduce actual occupied-neighbor conflicts while preserving every
check. The probe, frozen source and four full result records are under
`output/parking-alternatives-20260926/`; the compact receipt is
`docs/verification/parking_approach_probe_20260926.json`.

## Subsequent investigation: full-evaluation cap sensitivity

The prior rear-notch result ended after four verified candidates because of the
configured `max_full_evaluations: 4`, despite remaining outer time. An isolated
run changed only that input option to eight. All eight shortlisted candidates
passed their complete road checks, but the best official layout remained the
same 18-stall, 18-journey layout with the same identity. The additional candidate
stall counts were 6, 12, 9 and 8. The larger cap used 62.5 seconds within the
120-second outer budget, with no incomplete rows.

This is one already-consumed synthetic case, so it neither establishes that a
four-candidate cap is generally sufficient nor a performance comparison between
runs under different host load. The result directs the next search iteration
toward stronger geometric candidate generation, especially terminal depth and
stall arrangement, rather than simply raising this case's evaluation count.
The full eight-candidate rows, frozen source and comparison receipt are under
`output/search-cap-20260927/` and
`docs/verification/search_cap_probe_20260927.json`.

## Subsequent investigation: terminal and lateral candidate diversity

The rear-notch case has only one valid boundary-derived terminal station (35 m)
for each admitted aisle count. Enumerating shorter vertex stations did not add
another valid skeleton there. The two-obstacle case has several valid shortened
stations, but the shorter skeletons have fewer initial stalls. This narrows the
rear-notch bottleneck to other geometry choices; simply keeping more terminal
stations does not help that case.

An isolated local-frame translation of the aisle pack increased initial selected
stalls in some cases, for example 47 to 52 on `two_obstacles` and 68 to 70 on
`oblique_parcel`. Initial counts were misleading: after configured spacing,
CP-SAT repair and complete final checks, the best translated results were
respectively rejected, 54, 18, 42 and 36 stalls for `two_obstacles`,
`oblique_parcel`, `rear_notch`, `offset_left` and `clipped_corner`. Their prior
accepted capacities were 39, 54, 18, 42 and 36. The candidate with 52 initial
stalls failed engineering/road validation after repair; it cannot be reported
as an improvement.

The two temporary generation-source changes used for the experiment were
reverted exactly; the current `parallel_ladder.py` and `ladder_spacing.py`
SHA-256 values match the pre-experiment frozen source. The experimental source
snapshot, probes and result records remain under `output/lateral-shift-20260927/`
and `output/terminal-diversity-20260927/`. The checked-in receipt is
`docs/verification/lateral_terminal_probe_20260927.json`. These are five
synthetic cases and bounded shift/terminal grids, not a general impossibility
proof. Future work should alter the layout and route jointly, then measure
fully checked quality; raw packing counts do not justify new defaults.

## Subsequent iteration: distinguish pavement connectivity from vehicle routes

An existing two-aisle `fresh_taper113` skeleton exposed a concrete diagnostic
gap. After parking-conflict repair, the coarse traffic graph was connected and
20 retained stalls had valid local parking motions, but all 20 complete journeys
failed. Directed vehicle-pose graph inspection found entrance access to six
parking starts and **no reachable exit pose**. Removing individual stalls would
not address this shared road-path failure.

The road validator now summarizes directed reachability over its already checked
sampled poses and transitions. If no exit pose is reachable from any entrance,
it rejects the affected journeys without repeating per-stall shortest paths.
Unsupported parking and time-budget statuses remain separate. It still runs
each full journey whenever an exit is reachable; graph reachability alone never
accepts a stall. The repair and search candidate records expose the necessary
entry-to-exit reachability flag, so this failure can be traced to topology or
turning feasibility rather than being mistaken for a capacity result.

The natural failure and a passing through-site form a regression pair. A broad
targeted road suite passed **90 tests in 79.14 s**; after the report-field edits,
repair/report tests passed **27 tests in 39.46 s**. Whole-repository Ruff passed.
A fresh frozen-corpus run retained the prior `fresh_taper113` official identity,
**60 accepted stalls and 60 complete journeys**; `gate_barrier` remained
unaccepted. Some later candidates hit the 120-second limit, so the run is not a
latency improvement claim or a proof of global optimality.

Source snapshot, JUnit outputs and corpus rows are under `output/road-pose-20260927/`;
the checked-in receipt is `docs/verification/road_pose_reachability_20260927.json`.
Real-site evidence, current-wheel qualification and live browser interaction
remain outstanding. The earlier 705-test full-suite result predates these later
changes.

## Subsequent iteration: keep road routes out of occupied parking bays

The pose graph includes parking transitions so it can verify each target stall's
inbound and outbound maneuver. A shortest road approach could previously treat
another stall's parking-in and parking-out as a cheap road shortcut. That route
would enter an occupied bay and could hide a usable road-only alternative when
the final journey check rejected the selected shortcut.

Road-leg searches now exclude every stall's parking transitions. The validated
parking motion of the target stall is joined between its road approach and road
departure exactly once. The graph prefilter pairs the *same stall's* reachable
parking start and parking exit; a direct road-only entrance-to-exit connection
is no longer incorrectly required. An abstract graph regression proves a
cheaper route through another bay is skipped while the valid road route is
found, and a disconnected variant is rejected.

Because this changes what a passing route means, the traversal template
revision advanced to `orthogonal-tangents-scoped-exclusions-4`. Prior layout
identities intentionally differ. The current targeted suite, frozen synthetic
cases, source snapshot and limits are recorded in
`docs/verification/road_route_separation_20260927.json` and
`output/road-route-separation-v4-20260927/`. The prior full-suite coverage and
wheel qualification predate this change. Real-site and live review evidence
remain outstanding.

The current source CLI also produced the rear-notch 18-stall DXF, SVG, report,
review bundle and delivery manifest. The delivery verifier matched 24 DXF
road/stall objects and all 18 trajectories and SVG stalls; its report identity
matches the frozen search result. This verifies artifact consistency, not a
second independent feasibility run. The manifest explicitly records human
review as `not_reviewed`.

## Subsequent iteration: per-stall directed reachability

The road validator already computes entrance-side and exit-side reachability
on its validated pose graph. When at least one stall had both road legs, it
still ran shortest-path searches for other stalls that the same graph proved
unreachable. The pose-graph report now lists the reachable stall IDs and skips
those futile per-stall searches. This leaves complete journey checks in place
for every stall with both road legs.

A two-stall test first establishes that both stalls pass on the unmodified
layout. It then removes only the second stall's approach edges: the first
still passes, the second fails with a specific prefilter record, and only the
first receives inbound and outbound shortest-path calls. The template revision
advanced to `orthogonal-tangents-scoped-exclusions-5` so earlier traversal
evidence cannot be reused as if it covered this behavior. Targeted tests and
the frozen synthetic characterization are recorded in
`docs/verification/pose_per_stall_20260927.json`. This is a bounded search
avoidance, not a measured end-to-end generation speedup or a capacity gain.

All **117 targeted road, repair and reporting regressions passed**. A frozen
current-source run kept `rear_notch` at 18/18, `oblique_parcel` at 54/54 and
`fresh_taper113` at 60/60 accepted stalls/complete journeys; `gate_barrier`
remained unaccepted. Each positive case retained its previous official
candidate and object mapping. Validation identities changed with revision 5.
The 113-degree case still reached the 120-second refinement budget, so these
runs provide no latency-improvement claim. A current-source CLI rear-notch
delivery again verified 24 DXF objects and 18 DXF/SVG trajectories against
the official report; human review remains `not_reviewed`.

The current working tree subsequently passed the **full 721-test suite** with
**84.45% combined line/branch coverage**, above the configured 80% requirement.
All 220 frozen source, test, fixture, tool and example input hashes matched
after the run. The full JUnit, coverage JSON and source snapshot are under
`output/pose-per-stall-20260927/`, with the checked-in receipt at
`docs/verification/pose_per_stall_full_regression_20260927.json`.
This establishes a local full regression for revision 5, not a real-site
qualification. Live browser checks remain unverified.

A local development wheel was built from the same current source. Its 61
package modules/assets and four schema files match the working tree byte for
byte. An isolated target-directory import ran a complete rear-notch solve;
the independent delivery verifier checked 24 DXF road/stall objects, 18
DXF/SVG trajectories and the report identity. The installed result's layout
identity matches the source CLI result. The wheel and hashes are under
`output/pose-per-stall-20260927/`; the checked-in receipt is
`docs/verification/pose_per_stall_wheel_20260927.json`. Dependencies came
from the existing development environment, so clean-machine installation,
real-site suitability and human review remain unproven.

## Subsequent iteration: bounded road-failure subset repair

The fixed-skeleton repairer previously stopped when parking motions all passed
but one stall's road journey did not. A complete constructed layout exposed
this: two valid parking motions, one complete vehicle journey, and a final
rejection. Removing only the unreachable stall and rerunning every final gate
accepts the remaining stall without altering geometry, vehicle parameters or
validation thresholds.

Repair revision `ladder-conflict-repair-2` now performs that conservative step
inside its existing round and time budgets. It acts only on a failed stall
whose missing road leg is proven by the validated pose graph, only when other
stalls already have complete journeys and all non-road gates pass. It cannot
remove a locked stall or cross the minimum retention floor. One stall is
removed per round; the next round recomputes parking motions and the complete
layout. Road-pruned stalls have a distinct reason in the repair report, while
CP-SAT bounds continue to describe parking-conflict selection alone.

In a ten-cell development sweep of one physical layout, the frozen previous
repair accepted two passing controls and rejected eight near-exit variants;
the new repair preserved the controls and accepted one fully checked stall in
each of the eight previously rejected variants. A three-stall case retains two
after full revalidation. These highly related synthetic layouts prove the
specific gap and fix, not independent-site capacity gains. Targeted regression,
frozen corpus and source comparison are recorded in
`docs/verification/road_subset_repair_20260927.json`. Broader geometric
search, real-site comparisons and human review remain open.

The two current targeted groups pass **107 distinct tests**. The five-case
frozen search rerun retains prior accepted counts of 18, 39, 54 and 60, with
the negative case rejected and zero execution errors. It records **zero road
pruning events** in those existing search candidates. The new repair therefore
has a demonstrated local effect but no observed capacity lift in that consumed
corpus. The 721-test full regression and installed wheel above predate this
repair change.

## Subsequent investigation: shared road-path failures need a geometry change

A historical lateral translation on the synthetic `two_obstacles` site was
replayed with current validation. It had 52 initially selected stalls; parking
conflict repair retained 20. The pose graph could approach 13 of those stalls
from the entrance and depart from 10 toward the exit, but only **three** had
both road legs, so just 3/20 complete journeys passed. The prior road-pruning
rule spent two rounds deleting individual failed stalls and ended incomplete.
Another translation had 20 retained stalls and zero complete journeys.

Repair revision `ladder-conflict-repair-3` now abstains from stall-by-stall road
pruning when failed stalls outnumber complete journeys. The report records the
separate approach, departure and overlap counts, along with the reason it
skipped pruning. Candidate search rows surface the same counts. On the
52-stall translation, repair now returns a failed, unaccepted result at 20
stalls rather than spending two futile rounds and returning incomplete. The
next quality bottleneck is the road geometry or turn-template connectivity:
deleting occupied bays cannot explain the low overlap. The translated layout
is an experimental synthetic candidate, not a surveyed site or an accepted
capacity improvement. The source-bound probe and current corpus receipt are
under `output/generation-trigger-20260927/` and
`docs/verification/shared_road_diagnosis_20260927.json`.

The current targeted set passed **109 tests**. A source-frozen rerun kept the
previous official identities and fully checked counts for `rear_notch` (18),
`two_obstacles` (39) and `fresh_taper113` (60); `gate_barrier` remained
rejected. It does not include a newly accepted shifted candidate. The current
source, including repair revision 3 and candidate-report diagnostics,
subsequently passed **727 full-suite tests** in 1220.99 seconds with **84.40%
combined line/branch coverage** against the 80% gate. The 220 frozen source
and test inputs matched after the run. See
`docs/verification/shared_road_full_regression_20260927.json`. A current local
development wheel matched 61 package files and four schemas, imported from an
isolated target and reproduced the current source corpus's 18-stall journey
identity on `rear_notch`; DXF/SVG/report geometry checks passed. See
`docs/verification/shared_road_wheel_20260927.json`. This does not establish
real-site performance, clean-machine dependency installation or human CAD
approval.

An additional source-bound probe tested boundary-derived shorter terminals
that current generation omits after a valid full-depth seed. On the same
consumed synthetic `rear_notch` and `two_obstacles` fixtures, seven shorter
geometries were available. Five yielded fully checked layouts, but their best
capacities were 8 versus the current official 18, and 11 versus 39;
two produced empty stall catalogs. Thus simply admitting these extra
geometries has no demonstrated capacity benefit on these fixtures. The probe
script, output and hashes are recorded in
`docs/verification/short_terminal_probe_20260927.json`. It does not rule out
benefit on other sites, and the individual runs did not share the normal
candidate budget.

## Candidate diversity under the full-evaluation cap

The shared-road diagnosis did not justify simply relaxing junction templates.
On the failing second `fresh_taper113` skeleton, allowing all checked
straight/arc/straight joins still produced zero complete journeys and left
entrance-to-exit reachability false; one local run took 28.15 seconds versus
10.89 seconds with exact-tangent joins. These are shared-host observations,
not a general speed comparison. The experiment was not integrated.

The next change addresses a distinct search-budget problem. Spacing candidates
were grouped by base skeleton, so a four-evaluation cap could spend every
complete check on one base while other geometrically valid bases were never
tested. The spacing expansion now schedules one original candidate and its
first spacing variant per base, then interleaves remaining variants. The
report exposes `candidate_schedule`; neither the candidate set nor the full
evaluation and time limits are enlarged.

A new synthetic side-obstacle construction demonstrates the effect: under
the same four-evaluation cap, the old source checked one base and the new
source checked two. Both accepted the same fully checked 24-stall layout.
Three previously frozen positive sites kept their official layout identities
and 18, 39 and 60 complete journeys while moving from one evaluated base to
two; the blocked-gate control remained rejected. Thus the measured gain is
search coverage, not accepted capacity. The 62 relevant targeted tests pass.
The source-bound comparison and limits are in
`docs/verification/search_diversity_20260927.json`. The constructed site was
designed to expose this scheduling gap, and the frozen corpus has been used
before; neither is independent real-site evidence.

The old-source archive and current source were then replayed on seven more
previously frozen synthetic sites. Both versions accepted complete journeys
with the same official layout identity and capacity in every case:
`offset_left` 42, `clipped_corner` 36, `tapered` 50,
`interior_obstacle` 48, `offset_right` 48, `oblique_parcel` 54 and
`fresh_oblique47` 36. Across the ten positive cases and one negative control
checked this turn, no capacity regression was observed; neither was a capacity
increase. This broader consumed corpus improves regression confidence but
does not substitute for independent surveyed sites or designer comparison.

The source-frozen current tree then passed **729 full-suite tests** in
1437.96 seconds with **84.47% combined line/branch coverage** against the
80% project gate; all 222 frozen inputs matched after the run. See
`docs/verification/search_diversity_full_regression_20260927.json`. A local
development wheel matched 61 package files and four schemas, imported from
an isolated target, and reproduced the current source corpus's 18-stall
journey identity on `rear_notch`. DXF/SVG/report geometry checks passed;
human review remains `not_reviewed`. See
`docs/verification/search_diversity_wheel_20260927.json`. This is local
development qualification, not a published release or a real-site review.

## Bounded bulk recovery for missing road legs

The previous `ladder-conflict-repair-3` guard rejected a three-stall fixed
skeleton with one complete journey and two stalls whose road legs were proven
unreachable, solely because failed stalls outnumbered passing journeys.
Repair revision 4 removes that cutoff. It still requires all other gates to
pass, preserves locked stalls and the minimum retained count, and normally
removes one failed stall at a time so other routes can recover. If multiple
proven failures remain on the last available recheck opportunity and the
already passing subset satisfies the retention floor, it removes those failed
stalls together, then reruns all parking and complete road journeys before
acceptance. The report records bulk removals and each round's road counts.

The archived v3 source rejects the constructed three-stall layout; v4 accepts
one retained stall with one fully checked journey under the same two-round
limit. On a historical experimental lateral translation of `two_obstacles`,
v3 rejected 20 retained stalls with only 3 complete journeys; v4 removes the
17 road-inaccessible stalls and accepts 3/3, with all final gates passing.
That translation is not part of current default search. In the full twelve-
case frozen synthetic search rerun, ten official positive layout identities
and capacities remained unchanged, both negative cases remained rejected,
and evaluated candidates triggered zero road-pruning events. The local
recovery is real but no official capacity lift is observed in that consumed
corpus. The source-bound comparison and limitations are recorded in
`docs/verification/road_bulk_repair_20260927.json`.

The current revision then passed **730 full-suite tests** in 1272.90 seconds
with **84.47% combined line/branch coverage** against the 80% project gate;
all 222 frozen code, test and fixture inputs matched after the run. See
`docs/verification/road_bulk_full_regression_20260927.json`. The current
local development wheel matched 61 package files and four schemas, imported
from an isolated target, and produced a consistent 18-stall, 18-journey
`rear_notch` DXF/SVG/report delivery. See
`docs/verification/road_bulk_wheel_20260927.json`. Human review remains
`not_reviewed`; these local synthetic results do not certify real sites.

## Parking-grid phase search

The prior spacing search fixed the first bay at the start of every parking
aisle. A quarter-width translation increased raw selected stalls on several
synthetic bases, but complete vehicle checks removed those extras. On the
spaced road/stall arrangements, half- and three-quarter-width translations
instead produced additional *fully checked* stalls. The new opt-in
`spacing_search.stall_start_phases` searches these longitudinal placements
without moving roads, changing stall dimensions or relaxing any final gate.
Candidate IDs distinguish arrangements sharing the same road skeleton; the
initial default zero phase preserved old results; the later default-phase
qualification below records the changed default. The existing base/first-variant
schedule still exposes multiple base skeletons before later phases.

Five source-frozen paired synthetic searches used identical seven-evaluation
and 180-second limits with phases disabled/enabled. Accepted stalls and
complete journeys rose: `rear_notch` 18→23, `fresh_oblique47` 36→42,
`tapered` 50→56, `offset_left` 42→48, and `offset_right` 48→53. Both negative
controls remained rejected. A separate twelve-case run with default phase
settings preserved all ten prior positive official layout identities and
capacities plus both negative rejections. See
`docs/verification/stall_phase_search_20260927.json` for source/input hashes,
candidate provenance and budget records. These fixtures have been used during
development; one run per paired cell cannot establish reliability on new
sites, superiority to human CAD designs, legal compliance or global optimality.

The current source then passed **736 full-suite tests** in 1353.95 seconds
with **84.45% combined line/branch coverage** against the 80% requirement;
all 222 frozen code, test and fixture inputs matched after the run. See
`docs/verification/stall_phase_full_regression_20260927.json`. The local
development wheel matches all 61 package files and four schemas, imports from
an isolated install target, and reproduces the source's 23-stall phase-search
identity on `rear_notch`. The 23 journeys and DXF/SVG/report geometry agree;
human review is `not_reviewed`. See
`docs/verification/stall_phase_wheel_20260927.json`. This is local development
qualification using existing dependencies, not a published release, clean-
machine installation or real-site signoff.

The next iteration keeps the same candidate set and dimensions but spends a
small greedy module-selection pass to order the later nonzero-phase candidates.
It retains the first three candidates from the existing schedule, including a
second road skeleton when one is present. The estimate is reported explicitly
as raw selected stalls, never as verified capacity. Five source-frozen paired
searches under four full evaluations and 180 seconds reached the same improved
layouts previously reached after five to seven evaluations. Controls accepted
18, 36, 50, 42 and 48 stalls; prioritized phases accepted 23, 42, 56, 48 and
53, all with complete journeys. Both negative controls remained rejected. The
12-case default-configuration rerun preserved prior official identities and
capacities. See `docs/verification/phase_priority_search_20260927.json`.

Six geometry perturbations were generated with seed 20260927 and archived with
their inputs before the paired solves. They yielded four gains, two ties and
no regressions in accepted capacity, all with complete retained-stall journeys.
See `docs/verification/phase_priority_perturbations_20260927.json`. These are
derived synthetic neighbors of known fixtures. They broaden local regression
coverage but do not supply an independent surveyed parcel or a human CAD
reference. The ranking heuristic is not an admissible bound; an unassessed
candidate may still be better.

The current priority-search source passed 737 full-suite tests in 2068.14
seconds with 84.49% combined line/branch coverage against the 80% gate;
all 222 frozen inputs matched after the run. See
`docs/verification/phase_priority_full_regression_20260927.json`.
The local development wheel matches all 61 package files and four schemas,
imports from an isolated target, and reproduces the source's 23-stall,
23-complete-journey `rear_notch` delivery identity. DXF/SVG/report geometry
checks passed; human review remains `not_reviewed`. See
`docs/verification/phase_priority_wheel_20260927.json`. These checks do not
establish clean-machine installation or real-site qualification.

## Parking-module side isolation

The ladder module builder grouped every four interleaved left/right bays and
named the module after its first bay's side. A road or module conflict on one
side could therefore reject unrelated bays on the opposite side. Module
revision `ladder-modules-2` forms four-bay strips separately on each side.
Greedy and CP-SAT retain the historical stall output order when the selected
geometry is unchanged, preserving road-traversal layout identities.

The [catalog audit](verification/module_side_split_catalog_20260927.json)
compares 160 candidate/backend combinations across twelve used synthetic
fixtures against the frozen previous source. All selected stall objects and
their order match; the old catalogs contain 1514 mixed-side modules and the
new catalogs none. A constructed one-side road conflict test verifies that
the opposite side remains independently selectable. The
[search comparison](verification/module_side_split_search_20260927.json)
records eight matching positive outcomes and two matching negative rejections
in one 120-second default-corpus run. `offset_right` and `fresh_taper113`
fell back to 23 and 28 stalls when repair hit the time budget, compared with
48 and 60 in the earlier run. Sequential old/new rechecks on the same host
both recovered 48 and 60 complete journeys and matching official identities.
The initial time-budget regressions remain observed; one recheck cannot prove
timing stability or a general capacity improvement.

An exploratory 1.5-radius junction-clearance prefilter produced 24 fully
checked stalls versus 23 on `rear_notch`, but reduced `tapered` from 56 to
26 under the same four-evaluation, 180-second search as denser candidates
exhausted repair time. The production two-radius prefilter remains unchanged.
These synthetic probes do not establish real-site quality or a code-compliant
clearance rule.

The current module-side source passed
[738 full-suite tests](verification/module_side_split_full_regression_20260927.json)
with 84.48% combined line/branch coverage; 222 frozen inputs stayed unchanged.
The [local installed wheel](verification/module_side_split_wheel_20260927.json)
matches 61 package files and four schemas and reproduces the source's
23-stall, 23-complete-journey `rear_notch` identity with consistent DXF,
SVG and report geometry. Human review remains `not_reviewed`.

## Local parking-connection search

Profiling a 48-stall checked candidate showed pose-graph construction dominated
road traversal time, especially connections between parking poses and distant
road poses. The validator now attempts those connections within 12 m for
ladder layouts with at least 20 stalls. It accepts that graph only after every
stall passes its complete journey; otherwise it retries the original 22 m
graph under the same deadline. The report records which graph supplied the
result. This leaves motion, swept-body and site feasibility checks intact.

The [source-frozen synthetic comparison](verification/road_local_search_20260927.json)
keeps the ten positive official capacities and identities and rejects both
negative controls. Two-repeat, same-budget ABBA checks on previously unstable
sites found `offset_right` at 48/48 in both old and current runs; current runs
took about 75–77 seconds versus about 100–107 seconds old. On
`fresh_taper113`, old runs accepted 28 and 60 stalls; current runs accepted
60 and 60, all with complete road coverage. These shared-host timings and two
repeats support a local stability/performance observation, not a general speed
claim. The fixtures remain synthetic and previously used; no surveyed site or
human CAD comparison has been completed.

The [frozen full regression](verification/road_local_full_regression_20260927.json)
passed 739 tests with 84.40% combined line/branch coverage; all 223 frozen
inputs matched after the run. The [local wheel audit](verification/road_local_wheel_20260927.json)
matched 61 package files and four schemas, then reproduced the current
source's 23-stall `rear_notch` identity from an isolated installation. DXF,
SVG and report geometry checks passed; human review remains `not_reviewed`.

## Swept-obstacle broad phase

Profiling a 48-stall road-validation candidate counted about 166,000 geometry
buffer calls overall, with repeated obstacle checks a major contributor. A
conservative axis-aligned bounds screen now excludes an obstacle only when its bounds,
expanded by the numeric tolerance, cannot meet the swept envelope. Geometry
validity checks and the original exact buffered intersection remain in place.
The [source-frozen comparison](verification/swept_bounds_search_20260927.json)
keeps all twelve synthetic outcomes, positive capacities, complete-road
coverage and official identities unchanged. Two-repeat ABBA validation of the
same 48-stall candidate also kept the pose graph and every journey's
transition IDs equal; old direct runs took about 27–29 seconds, current runs
about 22–24 seconds. This is a local shared-host performance observation,
not a general guarantee or independent real-site evidence.

The [frozen full regression](verification/swept_bounds_full_regression_20260927.json)
passed 746 tests with 84.49% combined line/branch coverage and all 224 inputs
unchanged. The [local wheel audit](verification/swept_bounds_wheel_20260927.json)
matched 61 package files and four schemas, imported from an isolated target,
and reproduced the source's 23-stall, 23-complete-journey `rear_notch` identity.
DXF, SVG and report geometry checks passed; human review remains `not_reviewed`.

## Default phase candidates for enabled spacing search

Previously, a caller enabling spacing search without `stall_start_phases`
searched only the zero-phase stall grid. The default now also proposes half-
and three-quarter-width longitudinal offsets. These alternatives compete
within the existing `max_variants`, four-full-evaluation and time limits;
an explicit `[0]` retains zero-phase-only behavior. Candidate reports list
effective phases, ordering, incomplete work and omitted proposals. Every
promoted layout still passes occupied-stall repair and all final gates.

The [source-frozen synthetic comparison](verification/phase_default_search_20260927.json)
shows six capacity gains of 2–6 fully checked stalls, four ties and no
regressions across ten previously used positive fixtures; both negative
controls remain rejected. Direct explicit-phase runs from the prior source
match the current default capacities and official identities. Explicit `[0]`
restores the prior 18-stall `rear_notch` identity. Two repeated
current runs each for `rear_notch` and `fresh_taper113` kept 23/23 and 60/60
with matching identities; the latter is close to its 120-second budget.
These are synthetic results, without surveyed sites or human CAD references.

The [default-phase full regression](verification/phase_default_full_regression_20260927.json)
completed on 2026-09-28: 748 tests passed with 84.56% combined line/branch
coverage against the 80% gate, and all 224 frozen inputs matched after the run.
An initial interrupted run exposed an old assertion requiring the zero-only
schedule even for default nonzero phases. The corrected regression checks both
modes and preserves the first-three cross-skeleton coverage requirement; the
algorithm itself was unchanged after the corpus and wheel qualification.
The [local installed wheel](verification/phase_default_wheel_20260927.json)
matches 61 package files and four schemas and reproduces the 23-stall,
23-complete-journey rear-notch identity with consistent DXF/SVG/report geometry.
All fourteen corpus/wheel artifact hashes and 64 runtime inputs were rechecked.
The wheel reuses development dependencies; human review remains `not_reviewed`.

## New shape coverage and side-wing route limitation (2026-09-28)

Eight new synthetic inputs and their hashes were frozen before this iteration's
measurements. `tools/benchmark_generation_quality.py --manifest` now supports
additional corpora while archiving the custom manifest and referenced inputs;
worker-time manifest/input drift is rejected. Twenty-four targeted checks pass.

The [v3 receipt](verification/generation_shapes_v3_20260928.json) records five
accepted cases (12, 12, 22, 36 and 50 stalls, each with complete road coverage),
one unaccepted deep rear courtyard and two rejected negative controls.
The courtyard and rotated taper each reproduced their outcome/identity once.
The courtyard uses under one second because its assessed catalogs are empty,
so increasing the time allowance alone does not address this failure.

Six wider-pitch, longer-side-wing diagnostic layouts all passed individual
parking motion at 22–24 raw bays but failed complete entry/exit traversal with
zero retained-stall road coverage. None was promoted or integrated. This
narrows the next algorithm target to turnaround space and supported directed
connections for side-wing roads; raw bay gains alone are insufficient.
All 64 runtime inputs match the previous full-regression snapshot. The benchmark
and new fixtures have targeted qualification, not a newly rerun full suite.
The mirrored cases are correlated and all cases reuse existing vehicle/settings;
there is no real-site, human-CAD or global-optimum evidence.

## Automatic paired side-wing circulation (2026-09-28)

A manually constructed loop candidate passed with 15 stalls and complete journeys.
The integrated proposal derives outside parking-road locations and inner return
lanes from the usable boundary and the vehicle's rear-axle radius. It preserves
configured road width and rejects hard-geometry failures. The fallback runs only
when retained shortened catalogs are empty and at least two parking aisles are
permitted. The existing skeleton/evaluation caps still apply. Spacing rebuilds
the entire topology, and candidate reports disclose `paired-side-wing-loops-1`.

The [final-source twenty-case comparison](verification/side_wing_loop_search_20260928.json)
recovers the courtyard to 17 fully checked stalls under the same four-evaluation,
120-second budget. Fifteen previously accepted identities and all four negative
rejections are preserved. Thirty-one targeted regressions passed after enforcing
the one-aisle limit; a separate 23-degree rotated courtyard passed full vehicle
and road checks.
This is a bounded ladder-search improvement on used synthetic inputs, not a
site-global optimum, human approval or real-site product qualification.

The [full regression](verification/side_wing_loop_full_regression_20260928.json)
passed 767 tests at 84.47% combined line/branch coverage; all 235 frozen inputs
matched after the run. The [local installed wheel](verification/side_wing_loop_wheel_20260928.json)
matches all 61 package files and four schemas and reproduces the 17-stall,
17-complete-journey source identity. DXF/SVG/report/review geometry checks pass;
human review remains `not_reviewed`. The before/after polygon illustration is
`output/side-wing-loop-20260928/side-wing-comparison.png`. These are local Windows
checks using development dependencies, not a published release or field proof.

## Independent wing endpoints and parking returns (2026-09-28)

The next iteration derives separate terminal stations for unequal wings and
optionally uses a wider return lane for parking within the actual aisle cap.
`paired-side-wing-loops-2` is a bounded proposal family; all existing feasibility
checks and the four-evaluation/120-second budget remain in force. It preserves
the first nonempty incumbent and tries configured stall clearance and phase on
unchanged road centers before costly dense-grid repair. Reports disclose both
wing endpoints, return offsets and the return roads that serve parking.

The unchanged twenty-case synthetic corpus now records two stepped mirrors
improving from 12 to 40 fully checked stalls and rear notch from 23 to 24.
Thirteen accepted layout identities remain unchanged, and all four negative
controls remain rejected. Seventeen new targeted regressions passed. An early
40-stall moving-road proposal remained incomplete at the repair deadline and
was rejected; the final scheduling change never waives this gate.

User confirmation remains that no real CAD or human reference is available.
These used synthetic cases are development evidence, not a field qualification
or a site-global capacity proof. The product-quality goal remains active.

The [full regression](verification/asymmetric_wing_full_regression_20260928.json)
passed 784 tests at 84.65% combined line/branch coverage, with all 236 frozen
inputs unchanged. Its new complete-journey functional test has 300/180-second
search/repair headroom for coverage tracing; product corpus and installed
delivery checks retain their 120/60-second limits. Existing exact phase and
terminal assertions now distinguish the verified uniform-loop improvement;
the complete-journey, width, movement and rotation gates remain enforced.
The [local installed wheel](verification/asymmetric_wing_wheel_20260928.json)
matches all 61 package files and four schemas and reproduces 40 stalls with
40 complete journeys and the same source identity. DXF/SVG/report/review
geometry checks pass, including 48 DXF objects and 40 trajectories.
Human review is still `not_reviewed`; this is not a published release.

The completed characterization uses eight further frozen synthetic geometries in
`output/wing-generalization-v2-20260928/manifest.json`. Their input schema/model
checks passed, and the preceding verified source was materialized with identical
inputs for before/after comparison. No real-site or human reference was added.
The [paired audit](verification/wing_generalization_20260928.json) records five
accepted cases improving (8→28, 24→56, 30→42, 12→41, 12→40), one recovering
from unaccepted to 22 fully checked stalls, and two unchanged official
identities (31 and 12). No regression or execution error was observed. Original
source bytes and all eight inputs remained frozen; successful runs use the
same import-isolation harness in both checkpoints after a guarded wrong-import
failure. Both versions retain four evaluations / 120-second search /
60-second repair budgets.

The product-quality goal remains active. Further priorities are compute cost
near the deadline and the skinny deep wing that remains at 12 stalls. All eight
current runs hit the evaluation-count cap; two approach 120 seconds. An
incomplete 66-stall candidate is explicitly rejected, with the verified 42-stall
incumbent preserved. These authored, correlated, single-run synthetic results
do not prove field performance, global capacity or human layout quality.

## Invocation-local obstacle growth reuse (2026-09-28, full regression passed)

A cProfile diagnostic of the frozen preceding implementation's deeper-76
case records 7,152 motion checks and about 326,000 repeated obstacle-buffer
operations costing about 18.6 cumulative seconds under instrumentation.
The profile is at
`output/wing-generalization-v2-20260928/deeper-baseline.prof`; its accepted
outcome and timings are diagnostic only.

The current implementation reuses exact obstacle growth within one occupancy
instance. Cache entries hold immutable geometry references and distinguish
every sagitta radius. Each motion receives an ordered snapshot of its excluded
stall set; replacing a geometry selects a new entry. Plain obstacle sequences
retain the original uncached path. Collision checks, geometry tolerances,
sampling and complete-journey gates are unchanged.

The preliminary targeted suite passes 56 tests, including 20 new cases for
cached/uncached evidence parity at rotated and translated coordinates, collision
index ordering, excluded stalls, radius changes, geometry replacement and
separate occupancy instances. Ruff passes after a lint-only test formatting
correction. The 237-input final snapshot is frozen in
`output/motion-obstacle-reuse-20260928/full-source.zip`. Eight used synthetic
cases completed at unchanged product budgets. The
[frozen comparison audit](verification/motion_obstacle_reuse_search_20260928.json)
records deeper-76 improving from 42 to 65 fully checked stalls and seven
unchanged official identities, with no observed regression or execution error.
Every formal layout has complete road coverage for every retained stall.
The deeper-76 run takes 63.14 seconds versus 118.75 previously; timings of other
cases vary in both directions, so these single-run shared-host observations do
not establish a general product speedup. The
[audited ABBA comparison](verification/motion_obstacle_reuse_followups_20260928.json)
retains the same 65-stall identity in all four runs. Uncached repeats take
84.35/81.14 seconds and cached repeats 63.12/62.13 seconds: descriptive means
82.74→62.62 seconds, about 24.3% lower in this case. This is two repeats per
source on one used synthetic geometry, not a population or latency guarantee.
The uncached repeats also reach 65, so the initial 42→65 count difference cannot
be attributed wholly to caching; deadline sensitivity remains relevant.

The actual corpus process exited before the full regression started. The
[full regression](verification/motion_obstacle_reuse_full_regression_20260928.json)
passes all 804 tests without failures, errors or skips at 84.53% combined
line/branch coverage. All 237 frozen inputs match; elapsed suite time is 24
minutes, a functional run with coverage tracing rather than a product timing
claim. A geometry-only skinny-wing probe also identifies an excluded loop
proposal with 21 raw stalls versus the retained full-depth seed's 31 raw stalls
(which previously retained 10 after complete checks). The current generator
protects any full-depth shortlist from loop proposals. Neither raw count proves
usable capacity; complete candidate validation is required before changing
admission rules. Probe records are in
`output/motion-obstacle-reuse-20260928/skinny-geometry-probe.json`.

Two manual excluded-loop candidates completed on the frozen source at unchanged
120/60-second budgets. The
[manual feasibility audit](verification/skinny_wing_manual_feasibility_20260928.json)
records the .65 m gap/.75 phase candidate retaining all 17 stalls, with 17
complete journeys. The dense 21-stall proposal retains 10 fully checked stalls.
Both preserve geometry and pass engineering and both road legs per retained
stall. The formal product still retains 12: these are excluded manual proposals,
not an integrated gain or a capacity bound. The deeper-76 ABBA comparison (two
repeats per source) followed these probes serially and has completed its audit.

The current source also builds an isolated local wheel successfully. Its
[packaging byte audit](verification/motion_obstacle_reuse_wheel_bytes_20260928.json)
matches all 61 package modules/assets and four schemas to both source and an
isolated `--no-deps` target installation, and confirms the installed import
location. The 237 frozen source/test inputs still match. This receipt qualifies
package bytes only. The completed
[installed-wheel audit](verification/motion_obstacle_reuse_wheel_20260928.json)
also verifies deeper-76 solving with 65 stalls and 65 complete journeys,
matching the source identity. Delivery geometry includes 73 DXF formal objects,
65 trajectory stalls and 65 SVG stalls; report, review and manifest agree.
Human review is `not_reviewed`. The development dependencies
are reused and no release has been published.

Installed deeper-76 solving/export ran after the actual serial follow-up
process exited. Its runner audited the follow-ups and rechecked package bytes
before solving, then verified report/review/manifest/DXF/SVG geometry and
source identity. Each dependency succeeded before the next step executed.
The full verifier also requires
all 804 cases (784 preceding plus 20 new) without skips, failures or errors,
at least 80% coverage, and unchanged frozen inputs. These are acceptance
conditions. The full suite, repeated comparison and installed delivery now
meet their respective checks; none establishes field or human qualification.

## Unequal-wing admission prototype (2026-09-28, isolated experiment)

An archived-source prototype now permits a nonempty unequal-wing loop to use
the second configured seed slot even when the first seed reaches full depth.
The first incumbent and seed/parking-road caps remain enforced. Uniform-loop
admission retains its prior shortened-shortlist/raw-count condition. The edit
is isolated in `output/motion-obstacle-reuse-20260928/admission-prototype.patch`;
the main generator and all 237 frozen inputs remain unchanged.

The [geometry audit](verification/unequal_wing_admission_geometry_20260928.json)
checks all 28 used synthetic cases: 22 candidate lists are unchanged and six
change (`gate_inboard_16`, `skinny_deep_wing_24`, `clipped_corner`,
`interior_obstacle`, `two_obstacles`, `offset_neck`). All first incumbents and
previously empty geometry controls are preserved; the skeleton validator and
actual aisle caps pass. These are generation checks only. Preserving the first
seed does not establish preservation of a better former second seed.

The completed [28-case feasibility audit](verification/unequal_wing_admission_search_20260928.json)
records three improvements (gate-inboard 31→41, skinny wing 12→17, two obstacles
39→42), 21 unchanged identities, four still-rejected controls and no regressions.
All retained stalls pass the complete selected-layout gates and both road legs.
These are already-used synthetic cases at the same four-evaluation/120-second
search and 60-second/three-round repair budgets; they are not independent field
qualification or capacity bounds. The 28 supplemental contracts also pass.

## Integrated unequal-wing admission (2026-09-29, qualification pending)

The audited rule is now in the main generator. It admits a nonempty unequal-wing
loop within the configured seed cap even when raw capacity is lower than the
incumbent. Uniform loops retain their previous admission condition, and the first
incumbent remains preserved. Full validation decides the official layout.
Portable tests use the original six synthetic inputs, rotating boundaries,
declared obstacles and entrances together at a distant coordinate origin, and
checking single-seed and actual parking-road caps. The two new repository
fixtures are byte-identical copies of the original experiment inputs.

The 28 portable contracts pass and repository lint passes. A test migration
initially placed the offset-neck fixture in the wrong folder; correcting its
path restored the original input without changing the algorithm or checks.
The previous 804-test/wheel receipts qualify the earlier cache checkpoint,
not the newly integrated generator. New qualification is now running serially in
`output/unequal-wing-admission-20260929`: all 832 tests with combined coverage,
frozen inputs, and installed solving/export for all three improved cases.
No passing full-suite or installed result for the integrated source is claimed
until the corresponding checks finish. The goal remains active.

The canonical full suite began at 19:05 on 2026-09-29 after the initial
targeted process exited. Its 240 frozen source/test/tool inputs and archive
match the current tree; the moved synthetic fixtures match their original
bytes. The initial targeted run had 71 passes and four old-path failures,
while the corrected 28-case contract run passes separately. These checks do
not replace the pending 832-case full suite or installed deliveries.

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
