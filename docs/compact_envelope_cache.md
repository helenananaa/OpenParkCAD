# Compact exact shape keys and finite repair cache

The prior 267-input cache descendant passes 252 targeted contracts but fails
both critical capacity floors twice: clipped corner 72/80 and left-deeper 60/86.
Its failed admission is retained. A separately instrumented clipped-corner
diagnostic, after all normal measurements stop, records 18,233 requests,
4,627 hits (25.377%), 13,606 misses and 9,510 evictions. Construction inside
misses takes 62.7903 diagnostic seconds. The envelope, resolve and construction
durations overlap and cannot be added. This is not a paired speedup measurement.
The [independent diagnostic audit](verification/repair_envelope_reuse_failed_diagnostic_20261001.json)
checks raw output ownership, physical gates, counters and frozen source/artifacts.
Evictions alone do not prove that every discarded geometry would be reused.

The new separately frozen 268-input descendant changes only `swept_path.py`
relative to that ancestor and adds one test file. Binary keys retain scalar
types and exact floating-point bits, including signed zero. Mixed integer keys
retain complete integer decimal representations rather than coercing to floats.
All-float pose sequences occupy 24 bytes per pose plus a one-byte type marker,
instead of retained nested tuples and hexadecimal strings. No coordinates are
rounded, transformed or approximated. Every simulation and acceptance check
still executes. The invocation-local LRU now holds at most 4096 geometries;
the count bound does not imply a constant byte footprint for variable shapes.

All **265 targeted tests pass in 41.66 seconds**, including 13 new contracts
for integer/float identity, large integers, adjacent float bits, signed zero,
body parameters, pose order/count, construction modes, compact key size and
finite invocation-local capacity. The existing physical, mutation, invalid-input,
boundary, obstacle, hole, straight/curved and repair contracts remain included.
This is not complete product regression or delivery qualification.

Six normal original-budget probes now run serially: clipped corner, left-deeper
step, original and 134-degree wide-wing sites, then clipped corner and left-deeper
again. Floors are 80/86/42/42/80/86; all physical gates remain required. This
replaces the previous probe pair with the newly observed deadline-sensitive
wide-wing pair; obstacle coverage remains required in the eventual full corpus.
No result on this new source is yet available. Key representation and capacity
change together; any site outcome cannot isolate their individual effects.
No integration, general speedup, deadline stability or release claim is made.

The first two probes now complete: clipped corner still returns 72/80 at
120.4612 seconds; left-deeper returns 86/86 at 110.3172 seconds. The latter is
one successful observation and does not establish repeat stability or a paired
speedup. The clipped failure prevents admission irrespective of later success.
The remaining four serial probes continue unchanged, and an independent raw
auditor is frozen and waiting for the exact probe process identities to stop.

A separate scoped diagnostic is queued after that auditor terminates with a
failed admission receipt. It records only scalar counters for each repair scope:
capacity, hits, misses, evictions and peak entry count, in addition to the earlier
overlapping diagnostic durations. It retains no memo or geometry objects. This
will distinguish aggregate eviction counts from pressure within a particular
repair invocation; it supplies no qualification timing or admission evidence.

Five normal probes now complete. The original and 134-degree wide-wing sites
both retain 42 stalls at 58.4331 and 62.1100 seconds. Their count pair matches,
although no general rotation-equivariance or paired speedup claim follows.
The second clipped-corner probe returns 80 stalls at 116.7231 seconds, while
the first remains the retained 72-stall failure at 120.4612 seconds. This mixed
repeat outcome is insufficient for stable admission. Left-deeper's second
probe remains running; independent terminal audit and scope diagnosis are pending.

All six normal probes now finish, and the
[independent terminal audit](verification/compact_envelope_cache_repeat_probes_20261001.json)
confirms counts **72/86/42/42/80/86**, exactly one retained-floor failure and
matching wide-wing transform counts. The second left-deeper run finishes at
94.0827 seconds; both its observations preserve 86 stalls. All referenced
artifact hashes are rechecked. Mixed clipped-corner repeats still reject
admission. The subsequent per-repair-scope diagnostic is now running, after
both normal solver and audit processes terminate. Its statistics are pending.
