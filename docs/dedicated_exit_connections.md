# Dedicated exit connections

The parallel-ladder generator can connect an entry-only gate to separate
exit-only gates. A retained layout still requires every requested physical
and operational check, including a complete entry and exit journey for each
accepted parking stall. A road proposal is not a feasibility result.

The generator uses the first gate that permits entry as its primary gate.
This keeps the road frame stable when an exit appears first in the input.
It scans additional exit-only gates that permit exit, sorted by gate ID,
until two geometric connections succeed or the gate list ends. Narrow gates
and unconnectable rays do not consume that successful-connection allowance.
Each gate must fit the configured aisle width. It casts a ray
along the gate's declared inward heading and considers intersections with
existing main, spine, cross or parking-aisle centerlines, nearest first.
The first geometric fit supplies an outward one-way road to the actual gate.
Pavement contacts with existing roads receive explicit outbound movements;
the gate receives an explicit exit movement. Spacing variants preserve these
roads and connected gate IDs.

One-way travel heading comes from the ordered centerline. Polygon ring order
and tiny edges introduced by boundary clipping cannot define travel direction.
The existing pavement containment, obstacle, maneuver and traversal checks
remain authoritative. Exit construction does not loosen vehicle dimensions,
turning radii, aisle widths, safety margins or search budgets.

The search is bounded: it does not enumerate every possible primary gate,
every secondary bidirectional gate, curved exit roads, every intersection or
every combination of gate connections. Remaining exit-only gates are not
explored after two connections succeed. An unsuccessful search therefore does not prove a site is
physically infeasible. Reports expose `connected_exit_ids` and
`exit_connection_version` for evaluated candidates; these are provenance,
not a claim that every gate was explored or that capacity is optimal.

The [exit-admission characterization](verification/exit_gate_admission_characterization_20260930.json)
found that selecting two gates before testing their width made gate IDs affect
feasibility: otherwise identical inputs produced 62 accepted stalls with the
usable exit first and none with it third. The
[audited admission prototype](verification/exit_gate_admission_initial_20260930.json)
restores 62 stalls in the latter case while retaining the former and rejecting
the obstructed exit. Marker `dedicated-exit-ray-2` identifies the new admission
rule. The source is integrated; its current full qualification has passed
within the recorded local development environment and synthetic-case scope.

The [synthetic paired comparison](verification/dedicated_exit_connection_comparison_20260930.json)
preserves ten preceding accepted layouts and adds a complete 62-stall layout
at the separate-entry/exit site. The
[five supplementary cases](verification/dedicated_exit_connection_supplemental_20260930.json)
include rigid rotations, large coordinates, reversed gate order, two exits,
an obstructed exit and an exit narrower than the configured aisle. Three
produce accepted layouts with 62, 62 and 74 stalls; the latter two are
rejected. These development cases have no real-site or human-layout capacity
reference. Current full regression and installed-delivery status is recorded
separately in the [qualification index](verification/generation_quality_status_20260929.md).
