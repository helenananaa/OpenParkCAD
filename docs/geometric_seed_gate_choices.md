# Preserve geometric seeds when choosing secondary shared connections

The active product goal continues with synthetic cases because no authorized
real-site CAD or human layout benchmark is available. Main retains the audited
250-input, 927-test qualification. This isolated repair is not integrated.

The preceding 258-input mixed portfolio passed 25 paired comparisons but lost
capacity on five of six subsequently frozen wing/shared-gate stress inputs.
Its two-seed cap retained the first incumbent and first connected skeleton,
displacing useful unequal-wing geometry. Those failures remain recorded.

The 261-input fork in `output/geometry-seed-gates-20260930` separates geometric
seed admission from optional shared connections. When the incumbent geometry
already has an exit, it retains the entire incumbent geometric lane. When a
secondary connection is required for any exit, it retains the entire connected
lane. Spacing expansions preserve the actual selected lane. Optional shared
connection refinements may replace only unprotected spacing proposals, never
the original geometric seeds or the already ordered bounded evaluation window.
Under a four-evaluation cap, optional refinements can remain unevaluated;
the search report records the scheduling limit rather than claiming exhaustion
of connection alternatives.

Seven new structural tests cover seed preservation, entry-only exit selection,
existing dedicated exits and caps of one through three. All 59 complete
targeted contracts pass. The first eight physical probes restore five wing
regressions to 13 or 42 stalls, retain the entry-only improvement of 12 stalls,
and retain two side-dependent layouts of 62 stalls. Both side-dependent
layouts also pass separate secondary-only entry/exit journey proofs.

The ninth probe fails admission: clipped corner returns 72 against the
previous observed floor of 80. Its ordered candidate IDs are unchanged from
the preceding successful run. The 80-stall third candidate hits the original
60-second repair deadline and remains incomplete, so it is correctly rejected.
The [failed-probe audit](verification/geometric_seed_gate_failed_probe_20260930.json)
checks source/archive bytes, the 59-test XML, all nine complete accepted outputs,
and the two separate shared-only proofs. The last two original probes were not
run after this failure. No full-suite or installed-product qualification has
started for this fork.

A separate serial diagnostic batch has completed under the same 120-second
search, 60-second repair and four-evaluation budgets. Main and the fork both
return 72 stalls on clipped corner in approximately 120.3 seconds, with equal
candidate order and an incomplete 80-stall third trial. This also affects main;
the historical floor failure cannot be assigned specifically to the seed fix.
The fork retains 86 stalls on left-deeper-step in 117.38 seconds and 74 stalls
on rotated dual exit in 63.43 seconds. The
[diagnostic audit](verification/geometric_seed_gate_timing_diagnostics_20260930.json)
checks all result gates, identities, byte guards and the original failure
receipt. Original failed admission remains immutable. No timing cause or
general stability guarantee is established; repeated validation work requires
measured investigation before another admission attempt.
