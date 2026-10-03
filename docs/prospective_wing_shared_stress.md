# Prospective derived wing/shared-gate stress

`output/prospective-wing-shared-20260930/manifest.json` freezes six unsolved
inputs against the unchanged 250-input baseline and 258-input prototype.
All six pass the input schema and SiteSpec parser. Vehicle, stall dimensions,
constraints and optimization remain identical to the preceding synthetic
wing fixture: 120-second refinement, 60-second repair, four full evaluations
and two base skeletons.

The four configurations use two changed L-shaped boundaries: a narrow deep
wing with a low or middle side gate, and a wider wing with two shared gates
and either a shared or entry-only primary. Two rotated/translated copies are
coordinate-frame controls. These are deliberately derived from an existing
synthetic regression; they are not independent surveyed sites or six
independent geometries. No layout, candidate generation or capacity outcome
was observed before freezing the input bytes.

The question is whether optional shared-gate admission under the same seed
cap displaces an original unequal-wing alternative that materially improves
accepted capacity. Retaining one original seed is not a proof that an added
connection preserves the best bounded baseline result on unfamiliar geometry.
This cohort records accepted capacity, complete gates, identities, candidate
IDs and budget reasons, including unsuccessful outcomes. Its transform
controls also compare accepted counts within each source lane. No capacity
floor or optimum oracle is imposed before the first solve.

The serial runner is queued after the current 25-pair batch and the separate
saved-report component contracts. If preceding algorithm admission fails,
the six inputs remain unrun for investigation or a new source-matched lane.
If it passes, the same complete worker and original budgets evaluate all
twelve source/case combinations. The integration guard now also requires
this cohort's audited receipt without capacity regressions or transform-count
differences. Product regression, CLI and installed delivery remain separate
subsequent gates.

The cohort has completed and failed admission. The
[audited comparison](verification/prospective_wing_shared_comparison_20260930.json)
retains five capacity regressions: both narrow-wing gate positions and their
29-degree control drop from 13 to 9 stalls; the wider shared-primary case
and its 134-degree control drop from 42 to 33. The entry-only primary case
improves from no accepted layout to 12. Transform counts match within both
source lanes. All twelve workers terminate normally, and the positive results
pass complete acceptance gates. Integration remains blocked.

These losses are not deadline artefacts. For the unrotated narrow and wide
shared-primary cases, every attempted validation completes within 120 seconds;
the narrow prototype even finishes without exhausting its evaluation cap.
The preceding baseline includes `paired-side-wing-loops-2` candidates that
produce 13 or 42 stalls. The prototype spends the two-base cap on the first
original seed and its connected counterpart, omitting the useful unequal-wing
seed. Retaining one original seed is insufficient. The next isolated design
must preserve geometric seed diversity while exploring bounded connection
choices, including the demonstrated entry-only rescue, under unchanged
physical checks and budgets. The rejected 258-input source/archive and all
cohort artefacts remain immutable.
