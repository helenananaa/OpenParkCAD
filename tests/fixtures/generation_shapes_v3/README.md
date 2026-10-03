# Synthetic shape corpus v3

Eight new hand-authored synthetic inputs were frozen on 2026-09-28 before
tuning the generator against their measured results. The vehicle, stall sizes,
clearances, search limits and final gates reuse the earlier quality corpus.
These cases expand shape coverage; they do not provide surveyed parcels,
human CAD references, an optimal-capacity oracle or independent field evidence.
The left/right step cases are mirrors and therefore correlated.

Run from the checkout root:

```powershell
.venv/Scripts/python.exe tools/benchmark_generation_quality.py --manifest tests/fixtures/generation_shapes_v3/manifest.json --out output/shapes-v3-run --timeout 240
```

The manifest fixes input hashes and split labels. Four cases are for development,
two for reserved shape characterization, and two are negative controls.
`characterize` does not assert that a layout is feasible; an unaccepted result
is a useful limitation, not a passing capacity claim. Once used for diagnosis
or tuning, a reserved case must not be described as untouched holdout evidence.
The tool archives the manifest, referenced inputs, code and schemas; it rejects
input or source drift during workers. Its elapsed time covers ladder search
from an empty incumbent, rather than full CLI or legacy baseline generation.
