# Road traversal contract (road-traversal-2)

This contract is implemented by `openparkcad.road_traversal` and related
modules. It is the runtime source of truth for requested interior journeys.
Unrequested solves keep the previous validity, geometry, scoring, default
legacy/greedy, and promotion behaviour.

## Coordinate frame

- Site coordinates are metres.
- Pose reference is the rear-axle centre (`VehiclePose`).
- Headings use `heading_degrees`, increasing counter-clockwise, 0 along +X.

## Scope and vehicle

- First-edition scope is `site_interior` only: entrance-inner anchor → supported
  forward road templates → parking/exit motion → exit-inner anchor.
- The report always records this scope. Off-site public-road access is not
  claimed.
- Supported design vehicle: rigid passenger-car parameters that already audit
  through `vehicle_kinematics` / `swept_path`. Articulated/trailer vehicles are
  `unsupported`.
- Road templates are forward-only. Parking templates may reverse using the
  existing stall families. Required multi-point road reversing is
  `unsupported`, not silently enabled.

## Anchors and occupancy

- An entrance-inner (or exit-inner) pose places the **entire body**, including
  swept-path margin, inside the declared interior drivable area. Placing only
  the rear axle on the boundary is not sufficient.
- Entrance throat width is checked against vehicle width plus margin.
- Missing off-site pavement required to turn in from outside is `unsupported`.
- Ordinary road travel may not occupy any stall face.
- A stall’s parking motion may use its serving aisle, allowed junction area,
  and the target stall. Other stall faces are occupied exclusions.
- Road and parking motion use the shared hard `swept_path` exclusion geometry,
  including obstacle clearances, reserved areas, site features and protected
  routes. Advisory declarations remain non-blocking; stall-only scopes on
  reserved areas/features/routes do not prohibit vehicle motion. Hard physical
  obstacles remain no-go areas under the existing site-constraint contract.
- Each retained stall needs at least one allowed entrance / parking / exit /
  exit-entrance combination. Stalls may use different gates. The first edition
  does not delete unreachable stalls to obtain a pass.

As of the scoped-exclusions revision (2026-09-26), requested journey identities
include the normalized effective swept-path exclusions. Changing an active
exclusion or its clearance invalidates the previous journey identity. Reports
from earlier template revisions must be revalidated before current publication;
an old passed record is not current evidence for the revised checks.

## Input

```json
{
  "constraints": {
    "road_traversal": {
      "enabled": true,
      "scope": "site_interior",
      "time_budget_seconds": 10.0
    }
  }
}
```

| Configuration | Meaning |
| --- | --- |
| missing `road_traversal` or `enabled=false` | `not_requested`; existing decisions unchanged |
| `enabled=true` | every retained stall needs a complete interior journey |
| `scope` | only `site_interior`; any other value is an input error |
| `time_budget_seconds` | positive finite number (booleans rejected); default 10 s; cooperative budget for one layout validation |

Unknown keys inside `road_traversal` are input errors. Source maneuvering
requests are preserved; the road check records an effective policy instead of
rewriting the input. A shorter remaining outer search budget wins and is
recorded.

## Status

Official publication requires `status=passed` **and** `valid=true` together.
Excluding only `valid=false` is not sufficient.

| status | executed | valid | Meaning after a request |
| --- | --- | --- | --- |
| `not_requested` | false | null | not a hard road gate |
| `passed` | true | true | every retained stall has a complete valid journey |
| `failed` | true | false | a concrete motion failed, or supported templates are exhausted |
| `unsupported` | recorded | null | vehicle/motion/boundary outside this edition; not a pass |
| `incomplete` | recorded | null | budget, cancel, or required evidence unfinished; not a pass |

Input structure/value errors use the existing input-error channel. Internal
exceptions keep their exception class and fail the test/benchmark; they are
not rewritten as `failed` or “site unsolvable”. Exhausting the finite template
set is `no_supported_route_found`, not a proof that no continuous path exists.

## Pose joining

- Position tolerance: `1e-3` m.
- Heading tolerance: `0.05` deg after wrapping to (-180, 180].
- Tolerances absorb floating-point error only. Geometry is never translated to
  close a gap.
- A forward/reverse change is allowed only at a stop with the same position and
  heading. Reversing travel direction is not a heading flip.

## Envelope

Road checks reuse `simulate_bicycle_path`, `vehicle_footprint`, and
`validate_swept_path`. Between-sample coverage uses the conservative convex
hull plus a derived heading-step sagitta buffer of the farthest body corner.
Numeric join tolerances, sample step/heading, and `swept_path_margin` are
reported separately. Enlarging numeric join tolerance is not used to hide a
collision.

Before buffering an obstacle for the exact swept-envelope intersection, the
validator compares their axis-aligned bounds expanded by the same numeric
tolerance. It skips only obstacles whose expanded bounds cannot meet the
envelope. Input obstacle geometry is still validated first; a possible contact
still uses the original buffered intersection and reports the same obstacle
index. This is a broad-phase performance screen, not a clearance reduction.

## Identity

Evidence is bound to the exact aisle/stall geometry, entrance headings,
vehicle parameters, occupancy assumptions, policy, algorithm version
`road-traversal-2` and template revision
`orthogonal-tangents-scoped-exclusions-6`. A candidate id or stall count is not an identity. Official
rebuilds re-run the check on the rebuilt object.

For each constant-curvature sample interval the endpoint-footprint convex hull
is expanded by `rho * delta_heading_radians**2 / 8`, where `rho` is the largest
expanded body-corner radius about the instantaneous centre of rotation. This
linear interpolation error bound encloses the continuous safety-margin body,
including the outward corner arcs missed by an endpoint-only convex hull.
The same envelope protects obstacle and allowed-area checks. It replaces the
old obstacle-only sagitta expansion; old identities require revalidation.

Executed checks include `pose_graph`, a summary of directed reachability among
the sampled vehicle poses and validated transition templates. In particular,
`entry_to_exit_reachable: false` means no stall has both required road legs for
a complete entrance-to-exit journey in that checked graph, even if the coarse
traffic graph is connected.
The validator rejects each stall without repeating shortest-path searches in
that case; it still keeps unsupported and incomplete statuses distinct. A true
value is only a necessary condition: every stall still needs its own parking,
continuity, swept-body and full-journey checks. This summary describes the
supported sampled vehicle model, not every physically possible path.

For each stall, the inbound and outbound road searches exclude the parking
motions of every stall. The target stall's validated parking motion is joined
between those two road legs exactly once. `pose_graph.entry_to_exit_reachable`
means at least one stall has both a road approach from an entrance and a road
departure to an exit; `stall_count_with_both_road_legs` records how many.
`entry_reachable_exit_count` counts direct road-only gate paths and may be zero
even when a complete stall journey exists. These are necessary graph checks,
not substitutes for swept-body and continuity validation.
The reachability report also lists the stall IDs with an entrance approach,
an exit departure and both road legs. A stall missing either road leg is
rejected without a redundant shortest-path search. Eligible stalls still
undergo their complete journey checks.

Within one validation invocation, final road-piece checks may reuse results for
an exactly equal rear-axle pose and motion-segment tuple. The invocation binds
the vehicle, policy and road occupancy; no cache survives to another layout or
validation call. Transition IDs and rounded coordinates are not cache keys.
Parking pieces remain stall-specific and are checked separately. Every journey
still checks each pose join and includes every sampled trajectory point, even
when its road-piece result was reused. This changes computation cost, not the
acceptance tolerances, vehicle margins, sampling policy or evidence schema.

For `parallel_ladder` layouts with at least 20 stalls, the pose-graph builder
first considers parking-start and parking-exit connections within 12 m of road
poses. It still checks every stall's complete entrance–parking–exit journey.
Only when every journey passes may this smaller graph be accepted. Otherwise,
the validator rebuilds the original 22 m parking-connection graph and checks
the complete journeys again, using the same absolute deadline. Other layout
types and smaller ladders use the 22 m graph directly; junction and road
connection limits are unchanged. `connection_search` reports the chosen graph
and whether the local attempt failed or ran out of time. The shorter search
radius is a performance heuristic, not a new parking clearance or a relaxed
feasibility gate. A full fallback can use the remaining time budget.

## Supported template families

Delivered families have pass and reject pairs. Families listed unsupported are
reported as `unsupported`, never skipped-as-pass.

Supported road families: `straight_forward`, `entrance_throat_to_main`,
`main_to_exit_throat`, `main_branch_left_turn`, `main_branch_right_turn`,
`dogleg_single_jog`, `dogleg_double_jog`, `turnaround_u_turn`, `u_connector`,
`exit_turn`.

Supported parking families: `perpendicular` (90° reverse-in), `angled`,
`parallel`, `t_end`, using the current stall templates.

Unsupported in this edition: `reverse_road_travel`, `offsite_approach`,
`articulated_vehicle`, `arbitrary_junction_angle`.
