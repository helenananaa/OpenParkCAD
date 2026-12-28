# Road network selection

Both [the main input schema](../schema/openparkcad-input.schema.json) and the
[standalone fragment](../schema/road-network.schema.json) describe
`optimization.road_network`. Omit the object or disable it to retain the
ordinary input-driven solver. The following is sufficient to request the new
graph planner on an otherwise complete input.

```json
{
  "optimization": {
    "road_network": {
      "enabled": true
    }
  }
}
```

The [entry court](../examples/road_graph/entry_court.json) is a complete
example. Explicitly naming `"families": ["road_graph"]` has the same effect.
The graph family is exclusive. A failed graph search cannot publish a layout
from a different generator. Both command-line graph modes override a family's
selection on a copy of the site and leave the input file unchanged.

| Control | Effective graph default | Meaning |
| --- | --- | --- |
| `enabled` | `false` | Opt in with `true` or a CLI graph flag |
| `families` | `["road_graph"]` | Applies when network generation is enabled |
| `graph_feedback` | `true` | After a verified solution, try edits to the road graph and curb assignments. Set to `false` for the seed-only control |
| `max_skeletons` | 4 | Number of distinct seed networks admitted to parking placement. Later edits use the shared full-evaluation budget |
| `max_parallel_aisles` | Derived from parcel size | Cap on concurrent parking runs per orientation. Connecting roads can carry traffic without parking |
| `max_full_evaluations` | 8 | Maximum number of attempted full evaluations, including failed and unfinished attempts |
| `refinement_budget_seconds` | 120 | One cooperative clock for graph generation, placement, edits, repair and verification |
| `repair` | Enabled, 3 rounds, 60 s, minimum 1 bay | Subset repair, constrained by remaining global time |
| `spacing_search` | Enabled, 4 variants | Optional inter-aisle gaps, stall gaps and start phases. First-improvement stopping is disabled |
| `constraints.road_traversal` | Enabled, 60 s | Every published stall needs a complete site-interior journey |

The size-derived cap is the parcel bounding-box diagonal divided by lane width,
rounded up. A user-supplied positive cap takes priority. Graph runs compete
only where their longitudinal intervals overlap. Half-open intervals allow a
straight continuation at the same station. Parking activation is rechecked
at publication. The sampling grid, allowed connections and gate headings are
derived from geometry. Legacy `cross_aisle_policy` and `dominant_axis_count`
settings do not prescribe a graph.

## CLI and API

| Request | Behavior |
| --- | --- |
| `solve site.json --joint-search` | Graph generation and feedback-guided edits |
| `solve site.json --maximize-parking` | Graph generation and seed evaluation only |
| `generate_layout(site, locks=...)` | Honors the input object and family |
| `generate_capacity_layout(site, locks=..., joint_search=True)` | Explicit graph search with feedback |
| `generate_capacity_layout(site)` | Seed-only graph control |

Both flags together select feedback. An explicit `graph_feedback` is valid only
when the selected or default family is `road_graph`. Explicit numeric limits,
vehicle dimensions, declared obstacles, quotas and locks remain in force.
Integers reject booleans and floats. Unknown keys, unsupported families,
invalid values and one-way loop requests raise an input error.

## Compatibility

To keep the earlier ladder generator, specify
`"families": ["legacy", "parallel_ladder"]` or `["parallel_ladder"]`. Its
historical defaults include 16 skeletons and 6 parking aisles. It uses
`dominant_axis_count`, `cross_aisle_policy`, its own optional spacing and
repair controls, and the separate promotion switch. `["legacy"]` retains the
legacy result. Older inputs with an enabled network and **no** explicit
family now select graph search. Name the desired legacy family to retain the
older behavior. The [planner notes](verified_capacity.md) cover validation,
report fields and limits.
