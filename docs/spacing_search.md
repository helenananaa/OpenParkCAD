# Ladder spacing search

This opt-in step changes road centerline spacing and repacks perpendicular stalls
at their original dimensions. It then runs occupied-stall repair and all final
vehicle/road/site/engineering checks. It extends the earlier fixed-geometry
[delete-only repair](dense_repair.md); it is not arbitrary road-network design.

## Candidate construction

The original ordinary ladder is first. Alternatives add an
`inter_aisle_gap_m` to `aisle_width + 2 * stall_depth`, and a `stall_gap_m` between
adjacent stalls in a row. Road widths, stall dimensions, vehicles, margins,
quotas and locks are unchanged. Changed roads are rebuilt and revalidated;
geometry that no longer fits the site is rejected.

When all retained shortened catalogs are empty, the generator can propose a
paired side-wing circulation variant (`paired-side-wing-loops-1`). It places
outside parking roads and separate inside return lanes, linked at the far end.
The same road width and vehicle radius are used; complete occupied vehicle
journeys still decide acceptance. At least two parking aisles must be permitted.
Spacing variants preserve these return roads and add the road-gap proposal to
the wing pair's boundary-derived pitch, rather than rebuilding a conventional
ladder and silently dropping the circulation roads. Ordinary nonempty catalogs
keep their existing candidates and schedule.

For shortened catalogs, `paired-side-wing-loops-2` also permits different
boundary-derived terminal stations for the two wings. Each wing tests at most
four stations against exact usable pavement. A return road may host parking
only when its offset accommodates the proposed stall strips and the actual
parking-road count stays within `max_parallel_aisles`. Final skeleton and
occupied vehicle checks still decide feasibility. The report includes
`wing_terminal_us`, `return_lane_offsets_m` and `parking_return_ids`.

The generator preserves the first nonempty incumbent and proposes this variant
only when its greedy raw catalog has more stalls. Raw counts are ordering
heuristics, not certified capacity. With a one-skeleton cap it keeps the
nonempty incumbent. A valid uniform side-wing loop remains unchanged.
Spacing rebuilds both loops and carries both terminal limits. When configured
positive stall gaps and phases are available, the asymmetric variant first
tests the stall-grid adjustment on unchanged road centers; the report records
`asymmetric_wing_seed_schedule = configured_clearance_phase_first-1`.
The dense seed and other refinements remain bounded by the variant cap.
Explicit phase `[0]` and disabled spacing preserve their requested behavior.

The [twenty-case synthetic comparison](verification/side_wing_loop_search_20260928.json)
recovers the deep courtyard to 17 fully checked stalls, preserves 15 other
accepted identities and rejects all four negative controls under the same
four-evaluation/120-second limits. The [full regression](verification/side_wing_loop_full_regression_20260928.json)
passed 767 tests at 84.47% combined line/branch coverage with 235 frozen inputs
unchanged. The [isolated installed wheel](verification/side_wing_loop_wheel_20260928.json)
reproduces the 17-stall, 17-journey source identity and matching export geometry.
This is a bounded synthetic result; human CAD review and real-site quality are
still unverified.

The default candidate gaps are zero and `2 * swept_path_margin + 0.05` metres.
These are proposals to test, not assumed clearances or statutory rules. With the
current passenger car's 0.3 m margin, the nonzero proposal is 0.65 m. The combined
gap is tried before single-gap alternatives. Fixed custom arrays are supported.

When several base skeletons survive the geometric prefilter, the default
evaluation order gives each base its unmodified seed and first spacing variant
before cycling through the remaining variants. The report names this order in
`spacing_search.candidate_schedule`. This keeps a four-evaluation cap from
silently spending all four attempts on one base. The cap and time budget still
apply globally; omitted candidates remain unassessed, and this ordering does
not certify that the best site layout was found.
The [source-bound candidate-diversity receipt](verification/search_diversity_20260927.json)
records unchanged accepted layouts in ten positive synthetic controls, a
rejected negative control, and the extra base skeleton evaluated under the
same cap in the constructed test site.

Road skeleton IDs continue to identify road geometry. A separate spacing
candidate ID distinguishes different stall arrangements on identical roads.
Reports and review/project snapshots preserve that distinction; unchanged locked
roads retain their project-object identity even when other roads are adjusted.

`stall_start_phases` can additionally translate the stall grid along each
parking aisle, as fractions of the unchanged stall width. Zero is always tried;
values must be finite and in `[0, 1)`. Each proposed gap pair is followed by
its nonzero phases, subject to `max_variants` per base skeleton. The outer search
still evaluates its first three scheduled candidates before prioritizing the
remaining ones. With two base skeletons, those first three cover the first
base's seed and first gap variant, plus the second base's seed. Later phases
can enter the fourth evaluation when their raw module count ranks highest;
they are not guaranteed to be evaluated under a finite cap. Set
`stop_after_improvement: false` to continue after a verified improvement.
Phase candidates keep the roads and stall dimensions fixed, have
distinct candidate IDs, and pass the same complete vehicle and site checks.
When spacing search is enabled, the default phase list is `[0, 0.5, 0.75]`.
An explicit `"stall_start_phases": [0]` restores zero-phase-only search.
The existing `max_variants` cap still applies, so extra phases can replace
single-gap candidates within a base skeleton's bounded shortlist. The report
lists retained and omitted proposals; no unassessed candidate is treated as
invalid or inferior.
With nonzero phases requested, the search ranks candidates after the first
three by a fast greedy count of raw parking modules. The report records each raw count
under `spacing_search.candidate_priority` and identifies the phase schedule.
This count only chooses evaluation order: it is neither feasible capacity nor
an upper bound on the site's best score. Every candidate still needs complete
repair, vehicle journeys and final gates before promotion; the time spent
ranking is inside the refinement budget.
In five matched synthetic comparisons, the four-evaluation phase search reached
the same best layouts previously seen after five to seven evaluations, raising
verified capacities from 18 to 23, 36 to 42, 50 to 56, 42 to 48, and 48 to 53.
Two negative controls remained rejected. See the
[four-slot priority receipt](verification/phase_priority_search_20260927.json).
Six pre-registered geometry perturbations of used fixtures produced four gains,
two ties and no regressions under the same four-evaluation limit; see the
[perturbation receipt](verification/phase_priority_perturbations_20260927.json).
These are still synthetic, closely related geometries, not field qualification.

The [current default-phase comparison](verification/phase_default_search_20260927.json)
uses the original twelve synthetic inputs without an explicit phase list. Under
four full evaluations and 120 seconds, six positive cases gained 2–6 fully
checked stalls, four tied, and two negative controls remained rejected. A
same-source explicit-phase probe reproduced all ten positive capacities and
official identities. Explicit `[0]` recovered the prior 18-stall `rear_notch`
identity. `rear_notch` and budget-sensitive `fresh_taper113` each
repeated their new result once; the latter had little time margin. This
supports enabling the bounded phase candidates by default for spacing search,
but does not establish field performance or a globally best arrangement.
The default-phase source passed [748 full-suite tests](verification/phase_default_full_regression_20260927.json)
on 2026-09-28 with 84.56% combined line/branch coverage; all 224 frozen inputs
remained unchanged. The candidate-diversity regression checks both default
phases and explicit `[0]`, retaining the first-three cross-skeleton schedule.
The [default-phase local installed wheel](verification/phase_default_wheel_20260927.json)
matches 61 package files and four schemas and reproduces the 23-stall,
23-complete-journey rear-notch result with consistent DXF/SVG/report geometry.
Human review remains `not_reviewed`.

The earlier priority-search [local wheel](verification/phase_priority_wheel_20260927.json)
matches 61 package files and four schemas and reproduces the 23-stall,
23-journey rear-notch result with consistent DXF, SVG and report geometry.
The earlier priority-search [full regression](verification/phase_priority_full_regression_20260927.json)
passed 737 tests with 84.49% combined line/branch coverage against the 80%
gate; all 222 frozen inputs remained unchanged.
On five previously used synthetic sites, a source-frozen paired search with
seven full evaluations and a 180-second limit in each mode raised fully checked
capacities from 18 to 23, 36 to 42, 50 to 56, 42 to 48, and 48 to 53. Two
negative controls remained rejected. The unchanged default configuration
reproduced all twelve prior corpus outcomes and official layout identities.
See the [phase-search receipt](verification/stall_phase_search_20260927.json).
These are one-run synthetic comparisons, not surveyed-site or human CAD evidence.
The earlier seven-evaluation implementation passed [736 full-suite tests](verification/stall_phase_full_regression_20260927.json)
with 84.45% combined coverage and a [historical installed-wheel delivery](verification/stall_phase_wheel_20260927.json)
that reproduced 23/23 rear-notch journeys with consistent DXF and SVG output.

By default the search can stop after the first fully validated score improvement.
Remaining candidates are explicitly not evaluated; they are not failures or
passes. Set `stop_after_improvement` false to continue within the outer count and
time budgets. This is a best-found search, not a global-optimum certificate.

## Input

```json
{
  "constraints": {
    "road_traversal": {"enabled": true, "time_budget_seconds": 120}
  },
  "optimization": {
    "selector_backend": "cpsat",
    "promote_candidate_layout_preview": true,
    "road_network": {
      "enabled": true,
      "families": ["legacy", "parallel_ladder"],
      "max_full_evaluations": 4,
      "refinement_budget_seconds": 240,
      "repair": {"enabled": true, "time_budget_seconds": 120, "min_retained_stalls": 10},
      "spacing_search": {
        "enabled": true,
        "inter_aisle_gaps_m": [0, 0.65],
        "stall_gaps_m": [0, 0.65],
        "max_variants": 4,
        "stop_after_improvement": true
      }
    }
  }
}
```

Spacing is disabled by default. When enabled, `max_variants` defaults to four per
shortlisted base. Gap arrays accept one to eight finite, nonnegative numbers;
zero is included automatically to retain the original arrangement. Nulls,
booleans used as numbers, negative/nonfinite gaps and unknown options are rejected.
The feature does not enlarge the caller's budgets automatically. A small outer
budget may retain an earlier valid result while new candidates remain incomplete.

## Verification protocol

The source smoke result on the rectangle is 12 valid stalls for delete-only
repair and 24/24 complete journeys after spacing. All bays remain 2.5 × 5 m.
The module/source-targeted checks pass. A rotation/translation check also exposed
and repaired an existing axis-normalization bug: an explicit west-facing 180°
entrance was previously folded into east-facing 0°. The actual inward bearing is
now retained; the rotated site passes all 24 journeys.

Full regression and the paired synthetic corpus are complete; results follow.
Frozen cases are in `tests/fixtures/spacing_search/manifest.json`: rectangle,
deeper rectangle, L-shaped site, and minimum-retention rejection. Each runs
delete-only and spacing search three times. Both modes receive the same
240-second outer and 120-second road/repair budgets, with a 300-second worker
hard timeout. These are this study's resource limits; they do not replace or
claim to pass the old N9 matrix's 180-second ceiling. Host timings are descriptive
because other work may be active. No human CAD reference is available.

```powershell
.venv/Scripts/python.exe -m pytest tests/test_ladder_spacing.py -q
.venv/Scripts/python.exe -m openparkcad solve tests/fixtures/spacing_search/rectangle.json --out output/spacing/layout.dxf --preview output/spacing/layout.svg --report output/spacing/report.json --review-bundle output/spacing/review.json --delivery-manifest output/spacing/manifest.json
# Frozen clean source and a fresh output directory:
.venv/Scripts/python.exe tools/benchmark_spacing_search.py --out output/spacing-corpus
```

The old N9 matrix and earlier delete-only corpus remain attached to their own
commits and installed environments. Neither qualifies this implementation.
Alternative parking motions, arbitrary geometry optimization, traffic dynamics,
surveyed sites and human-design comparisons remain outside this step.

## 2026-09-12 qualification

Computation commit: `78ef0ce`; corpus runner: `aab9a8a`; viewer evidence-scoping
fix: `2c7a9ea`. Full regression: **592 passed in 1402.44 seconds**, combined
coverage **84.25%**, unchanged minimum **80%**. Ruff and package builds pass.
Targeted source tests covered candidate identity, locks, reopens, promotion off,
expired budgets, infeasible gaps, invalid input and complete rotated-site journeys.

| Fixed synthetic case | Delete-only repair | Spacing search | Repetition |
| --- | ---: | ---: | --- |
| Rectangle | 12/12 journeys | 24/24 journeys | 3/3 stable |
| Deeper rectangle | 20/20 journeys | 40/40 journeys | 3/3 stable |
| L-shaped site | 27/27 journeys | 56/56 journeys | 3/3 stable |
| Rectangle requiring at least 30 retained stalls | Rejected | Rejected | 3/3 |

The final run contains **24 cells, zero worker errors and zero worker timeouts**.
Each mode/case's repeated layout identity is stable. Median search times for
delete-only / spacing were 15.38 / 40.37 s, 26.00 / 73.40 s, and 49.26 / 131.32 s
for the three positive cases. This improvement costs more computation; timings
are shared-host observations, not isolated performance guarantees. All modes
used the same study budgets described above. No dimensions or vehicle margins
were reduced, and these counts are not real-site capacity claims.

The initial runner stopped after a baseline solve because optional classification
metadata was missing. The runner was fixed and all 24 cells were rerun in a new
`corpus-final` directory; the incomplete initial directory is excluded.

Browser verification exposed another issue: previews and unassessed candidates
could display the official candidate's trajectories. Trajectories and failure
details now remain with their owner, playback is disabled without corresponding
trajectory data, and switching candidates stops an active animation. Unassessed
stall counts are displayed as not evaluated rather than zero. Real browser checks
observed 24 official trajectories and zero foreign trajectories on previews or
unassessed candidates, with no console errors.

The final wheel was installed outside the repository with `pip --target`; its
Python modules match the tested computation code and its rendered viewer uses the
fixed packaged assets. The solve CLI produced a consistent 24-stall DXF/SVG/report/
review/manifest set. Core and browser verification of the installed package are
recorded in `installed-final-wheel.json` and `browser-check.json`.

Evidence directory: `output/verification/spacing-search-20260912/`.
The authoritative paired results are `corpus-final/summary.json` and its cell
records. The earlier `corpus/` and invalid exploratory probe are not acceptance
evidence. A compact checked-in receipt is
[spacing_search_20260912.json](verification/spacing_search_20260912.json).
