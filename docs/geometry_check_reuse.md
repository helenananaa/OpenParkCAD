# Reuse immutable obstacle geometry checks within one occupancy

The clipped-corner diagnostic found an 80-stall trial repeatedly expiring at
the unchanged 60-second repair deadline, both on main and on the isolated
geometric-seed repair. The original failures remain preserved. No integration
or release follows from a repeated passing result alone.

A frozen 261-input, product-budget cProfile run completes in 124.08 instrumented
seconds. It records 509,026 calls to `_as_polygon`, 7,706 swept-path validations,
and 534 parking-motion adaptations. Geometry conversion/validation has 21.95
cumulative seconds; repeated geometry validity checks and bounds measurements
also appear in the profile. These overlapping instrumented durations locate
work; they are not normal latency measurements or a claimed achievable gain.
The [profile/contract audit](verification/geometry_check_reuse_profile_contracts_20260930.json)
binds source bytes, the raw profile, result gates and test XML.

The isolated 262-input fork in `output/geometry-check-reuse-20260930` adds an
occupancy-local memo to existing obstacle-buffer reuse. An immutable GEOS
obstacle is checked for non-empty, valid positive area once; its exact object
and bounds are retained for subsequent motion checks in that same occupancy.
Strong references prevent object ID reuse. New geometry objects take separate
entries. Mutable point sequences and invalid geometries are always rechecked;
invalid inputs preserve their current indexed error messages. Drivable boundary
checks remain unchanged, avoiding retention of transient union geometries.

Every motion still simulates and constructs its conservative swept envelope.
Every collision still uses the original tolerance, obstacle order and exact
intersection check. Sagitta buffering, collision evidence, road graph edges,
journey rechecks, engineering checks, vehicle constraints and product budgets
are unchanged. The memo stores geometry facts, not motion acceptance results,
and is discarded with its concrete occupancy.

Nine new contracts compare exact sweep records/envelope bytes for clear,
collision, outside, empty, invalid and holed geometries; exercise replacement
objects and mutable input changes; preserve invalid-input indices; and compare
cached/ordinary collision numbering and occupancy isolation. These and 161
existing swept-envelope, obstacle, transition and parking-adapter cases pass.
All 59 algorithm contracts also pass in 104.33 seconds, for 229 complete
targeted passes across the two disjoint runs. Ruff passes on both production
changes and the new tests.

The source and archive are sealed before a serial clipped-corner ABBA compares
the frozen 261-input seed repair with this 262-input fork. All four workers use
the same input and unchanged 120-second search, 60-second repair and four-full-
evaluation limits. Capacity floors remain 80; any incomplete trial remains
ineligible. The [completed ABBA audit](verification/geometry_check_reuse_comparison_20260930.json)
records control capacities 80/72 and prototype capacities 80/80, with the same
candidate order throughout. Control elapsed times are 90.06/120.26 seconds;
prototype times are 83.41/117.76 seconds. Prototype mean time is approximately
4.4% lower on this one reused case. Both lanes' wall-clock times vary, and the
second prototype is close to the 120-second limit. Two prototype passes do not
establish general speed, deadline stability, or a repaired capacity guarantee.

A fresh measurement batch now compares main's frozen 250-input source with
the 262-input fork on 31 reused synthetic cases: twelve general cases, ten
gate checks, three side-dependent shared-gate cases, and the six previously
observed wing regressions/transform controls. All inputs and original budgets
are byte-guarded. Prior capacity floors remain admission gates, separate shared-
only journey proofs remain required, and both rigid-transform pairs are checked
for within-lane capacity equality. This is fresh measurement of an observed
development corpus, not an independent new holdout. The batch is running.
Full regression and installed delivery remain pending. Main's 250 audited
inputs are unchanged.
The [next prospective eight-case cohort](prospective_wing_obstacle_stress.md)
is already frozen without solving or setting capacity floors. It adds unseen
dimensions, hard obstacles, entrance offsets and two complete rigid-transform
controls. The [completed 31-pair comparison](verification/geometry_check_reuse_site_comparison_20260930.json)
and [independent raw-outcome audit](verification/geometry_check_reuse_site_admission_audit_20260930.json)
pass without capacity regressions, observed-floor failures or transform count
differences. Main returns accepted layouts in 23 cases; the prototype in 26.
Gains are clipped corner 72 to 80, left-deeper-step 60 to 86, both side-dependent
shared-exit cases 0 to 62, and wide entry-only wing 0 to 12. The five previously
lost optional-wing capacities retain their 13/42 floors. Both side-dependent
outputs also pass separate secondary-only both-leg journey checks.
All receipt artifact hashes were rechecked after the independent audit.

The prospective eight-pair check has now completed after this independent
admission. No capacity regressions occur, but the original/rotated hard-obstacle
case returns 12/17 stalls in both main and prototype. Its independent admission
audit fails. The frozen 262-input prototype remains unintegrated and the failure
is preserved; subsequent repair requires fresh qualification. The
nineteen-file review patch and subsequent 965-test/eleven-source/eleven-installed
qualification are prepared and have not executed.
All available site evidence remains synthetic and supplies no global capacity
oracle or real-site/human benchmark.
