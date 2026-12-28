# Rotation boundary and shortened corridor admission

The prospective eight-pair admission check reveals a real orientation-dependent
shortlist change, not a deadline artifact. Original and rotated obstacle inputs
return 12 and 17 fully validated stalls in both the frozen 250-input main and
262-input prototype. The rejected admission remains immutable.

Tracing the 262-input generation step identifies an entrance exactly on an
aisle-band membership boundary. A subnanometer coordinate error after rotation
triggers whole-pack translation and rejection of the three-aisle corridor.
On the original, that corridor instead evicts a two-aisle corridor before the
two-seed cap. Raw catalogs contain 17 and 19 stalls respectively; these counts
are ordering estimates, not validated capacities.

The new isolated 265-input fork uses a 1e-7 meter comparison tolerance for
entrance-band membership and ranks competing shortened corridors by raw catalog
counts before the existing prefilter score. Full-depth and entry-station priority
remain intact. Vehicle dimensions, collision tests, repair budgets and seed/full
evaluation caps are unchanged. Geometry validation reuse and gate architecture
are inherited from the frozen 262-input ancestor.

Twelve targeted tests pass, including rigid-transform covariance of both retained
seed pavements and entrance-boundary admission. Two serial physical probes under
the original 120/60-second budgets and four-evaluation cap both retain 17 fully
validated stalls in 34.54 and 29.25 seconds. The
[independent probe audit](verification/rotation_stable_fallback_probes_20260930.json)
verifies per-stall both-leg coverage, all acceptance gates, original budgets and
source/input byte identity. A serial 39-case regression now measures fresh
prototype capacities against frozen historical floors. Historical controls
support capacity preservation checks, not a paired timing comparison. Broader corpus
admission, full regression and installed delivery remain pending. Root's existing
250-input implementation has not been changed.

The first two corpus outcomes preserve 66 stalls on the offset rectangle but
fail the observed clipped-corner 80-stall floor, returning 72 at the 120-second
search deadline. Its candidate ordering and geometry match the preceding
262-input output. The 80-stall trial reaches its 60-second repair limit with
incomplete road validation and is correctly rejected; 80 geometrically selected
stalls do not constitute an accepted result. This retained failure blocks
integration while the remaining corpus measurements continue.

All evidence is synthetic; there is no independent human layout or capacity
optimum. The observed obstacle pair is now a development regression, not a new
holdout. No integration, commit, push or release has occurred.
