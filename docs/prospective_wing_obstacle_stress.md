# Prospective wing, obstacle and gate stress cohort

Eight inputs in `output/prospective-wing-obstacles-20260930` are frozen before
any solve of this cohort. Schema and SiteSpec parsing pass. Vehicle, stall,
constraint and optimization settings retain the existing synthetic regression's
120-second search, 60-second repair, four full evaluations and two base seeds.
The manifest binds both the unchanged 250-input baseline and isolated 262-input
geometry/connection/reuse prototype, the base fixture and every input byte hash.

Six new dimensional/gate configurations cover narrower and wider unequal wings,
shared and entry-only primary gates, a deep-wing hard obstacle, two hard obstacles
in separate wings, and an entrance shifted toward the shorter wing. Two rigid
copies rotate/translate an obstacle case and an entry-only case, including all
obstacle points and gate headings. These copies test representation robustness,
not independent site diversity.

No candidates, solutions, capacity floors or feasibility oracles were observed
at creation. `expected_infeasible_control: false` does not assert feasibility;
an unaccepted bounded search cannot establish physical infeasibility. These are
algorithm-informed derived synthetic cases, not independent surveyed sites,
human-layout comparisons, professional design parity or capacity optima.

The prepared serial comparison is gated on completion and independent admission
audit of the current 31-pair development corpus. A running follow-on watcher
checks both frozen process identities by PID, creation UTC ticks and command
line before waiting; observation failures do not authorize a restart. Once the
raw 31-pair receipt and independent audit pass, it runs all eight pairs
under the original budgets, preserving rejected and incomplete outcomes. Any
capacity regression or within-lane transform count difference prevents
integration. The 31-pair comparison and independent admission audit have now
passed; all sixteen outcomes have now completed. Main accepts five cases and
the prototype eight, with no pairwise capacity regression. However the obstacle
rigid-transform control fails in both lanes: the original returns 12 accepted
stalls and its rotated copy 17. All four full evaluations complete within the
original budgets. The independent admission audit therefore fails, and the
watcher exits without integration. A separate auditor
recomputes admission from all sixteen raw outcomes, unchanged input/source
bytes, original budgets, per-stall road coverage and rigid-transform comparisons.
Its independent admission receipt is required before integration. The watcher
does not integrate code or run product qualification.

The [raw comparison](verification/prospective_wing_obstacles_comparison_20260930.json)
and [failed independent admission audit](verification/prospective_wing_obstacles_admission_audit_20260930.json)
remain preserved. This cohort is now observed development evidence, not an
unseen holdout for subsequent fixes. Generation-only tracing identifies a
floating-point entrance-band boundary comparison that shifts and rejects a
three-aisle candidate after rotation. That candidate also displaces a productive
two-aisle candidate before the seed cap on the original. A subsequent isolated
265-input prototype applies a small numerical comparison tolerance and ranks
competing shortened corridors using their raw module catalogs, while retaining
full-depth priority and all physical acceptance checks. Twelve targeted tests
pass; two serial physical probes both pass their observed 17-stall floor in
34.54/29.25 seconds, with independent raw-outcome audit. A 39-case observed
synthetic corpus regression has started against frozen historical capacity
floors. This is not product integration or qualification.

The reviewed nineteen-file patch remains isolated. Integration requires both
the 31-pair admission audit and this additional prospective cohort, followed by
the separate prepared 965-test full regression, eleven source CLI exports and
eleven installed-wheel deliveries. The three additional CLI/installed cases
exercise the restored narrow/wide wing capacities and entry-only recovery.
All eleven installed cases now first require current-source CLI exports, then
exact current-source count/identity parity on the installed wheel. Historical
capacities are preservation floors; a fully verified improvement is not rejected
because its identity differs from a historical result.
Preparation and byte/syntax preflight are not execution or qualification.
