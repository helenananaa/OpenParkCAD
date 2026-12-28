# Additional road-graph inputs

These twelve fixed JSON inputs expand the development set with three rounds
of four synthetic shapes. In each group the first parcel has an L-shaped
boundary, the second a notch, the third a clipped corner or corners, and the
fourth two internal obstructions. Dimensions and gate locations vary. The
files predate the final search implementation and several were inspected
while developing it. Use them for regression, not as blind validation.

The files retain the earlier planner settings. The two public CLI flags
override family selection on a copy of the site. A file name, a site name,
coordinates of individual examples and the order of this list play no role
in the generator. Each arm shares the four-attempt and 120-second budget.
The comparison also includes twelve cases from
[the generation-quality set](../../tests/fixtures/generation_quality) and
three examples with eight-attempt caps.

Run the two current arms on exactly the archived inputs from the repository
root in a Python environment with the project and optimizer extra installed.
The output path must be new. The experiment may take several minutes.

```powershell
$records = Get-Content docs/verification/road_graph_comparison.jsonl | ForEach-Object { $_ | ConvertFrom-Json }
$sites = @($records | ForEach-Object { $_.input })
python tools/compare_planners.py @sites --out output/graph-rerun.jsonl
```

The runner alternates arm order. It calls the same API, checks input hashes
and search limits, verifies the final vehicle journeys and independently
compares placed and paved geometry. Its `capacity` field is the
`seed_only` arm in the archived comparison. The historical `previous` field
was generated separately from the previous working tree. It does not use
the corrected centerline check. Wall times are descriptive and may vary.

[Experiment and limitations](../../docs/planning_architecture.zh-CN.md) · [Records](../../docs/verification/road_graph_comparison.jsonl)
