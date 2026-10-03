# Straight sweep union prototype

The ongoing rotation/fallback corpus retains a 17/17 validated obstacle pair
but still loses two previously observed capacities to repair deadlines. Clipped
corner returns 72 instead of 80; left-deeper step returns 60 instead of 86.
The first four evaluated candidate identities match the preceding successful
262-input runs in both cases. These failures remain admission failures; equal
candidate order does not prove timing stability or excuse capacity losses.

A separate 266-input descendant is prepared in
`output/straight-sweep-union-20260930/prototype-source`. Only swept-envelope
construction changes relative to the frozen 265-input ancestor, plus one new
test file. Simulation, all sampled footprints, vehicle dimensions, obstacle
checks and boundary checks remain present.

For validated motions whose kinematic segment audits all resolve to straight
movement, the code takes one convex hull of all sampled footprint polygons.
Fixed-heading translations along a continuous line, including reversals, have
a convex adjacent-footprint hull union. Retaining all samples covers intermediate
extrema and numerical translation drift; an endpoint-only construction could
miss an intermediate reversal. Taking the hull is conservative: it cannot remove
parts of the sampled footprint hulls. Numerical differences still require
differential geometry and collision checks before admission. Curved paths retain
the existing pairwise hull union, and the public helper keeps its original
default behavior.

Sixty-one new parametrized checks are prepared across six headings, zero/forward/
reverse motion, two margins, transformed boundaries and obstacles, holes, collision
and boundary failures, and verification that curved paths keep union construction.
They have not run. Syntax parses. A follow-on process verifies the preceding
corpus manager by PID, creation ticks and exact command line; after authoritative
terminal completion it runs the independent corpus audit, then the isolated
contract suite. A failed corpus admission is preserved, not turned into a passing
result. Observation errors do not restart a solver. No source edits or concurrent
heavy tests occur during the frozen timed corpus.

The first unexecuted draft contains an arc-test API mistake. It remains frozen;
the separate `straight-sweep-contract-review-20260930` snapshot corrects only that
test call and retains identical production code. Following a process interruption,
216 source-isolated targeted tests pass. The straight-validation ABBA microbenchmark
reduces mean time 72.43% on six fixed headings; this is a component measurement.
Four unchanged-budget physical probes retain 80/86/17/17 complete stalls and their
independent raw-outcome audit passes. Total site times remain near the configured
limits for the two larger cases, so general latency stability remains unproven.
See the [current evidence snapshot](verification/generation_quality_status_20261001.md).
Broader admission, full regression, installed delivery and integration remain
pending. No commit or release is claimed.
