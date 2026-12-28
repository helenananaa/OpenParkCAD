"""Connect parking motion terminals to a *directed* reachable road pose graph."""
from __future__ import annotations

from collections import defaultdict
from math import hypot

from openparkcad.models import LayoutResult
from openparkcad.road_transitions import OccupancySet, connect_states
from openparkcad.road_traversal_models import TraversalPolicy, TraversalState, wrap_heading_delta
from openparkcad.search_budget import check_refinement_deadline


class AccessIndex:
    """Index legal contacts once per concrete occupied layout.

    Parking starts are sinks and parking exits are sources on road-only paths.
    Attaching one bay cannot unlock a route for a different bay. Thus we can
    restrict road-to-bay contacts to reachable states, and stop at the first
    verified contact per direction. This is a feasibility search, not a
    shortest-journey claim. Each full composed route is still rechecked.
    """
    def __init__(self, layout: LayoutResult, states: dict[str, TraversalState],
                 reached: set[str], can_exit: set[str],
                 occupancy: OccupancySet, policy: TraversalPolicy,
                 distance: float, deadline: float | None):
        self.occupancy = occupancy
        self.policy = policy
        self.vehicle = layout.site.vehicle
        self.distance = distance
        self.deadline = deadline
        self.attempts = 0
        self.by_aisle = defaultdict(list)
        incident = {a.id: {a.id, *a.connected_aisle_ids} for a in layout.aisles}
        ports = {a.connected_to_entrance_id: incident[a.id] for a in layout.aisles if a.connected_to_entrance_id}
        for key, state in states.items():
            if state.kind != "road":
                if state.kind in {"entrance_inner", "exit_inner"}:
                    for road in ports.get(state.entrance_id, ()):
                        self.by_aisle[road, state.kind == "entrance_inner"].append(state)
                continue
            for road in incident[state.aisle_id]:
                if key in reached:
                    self.by_aisle[road, True].append(state)
                if key in can_exit:
                    self.by_aisle[road, False].append(state)

    def contact(self, target: TraversalState, inbound: bool):
        options = []
        for state in self.by_aisle[target.aisle_id, inbound]:
            distance = hypot(state.pose.x - target.pose.x, state.pose.y - target.pose.y)
            if distance > (self.distance if state.kind == "road" else 20.0):
                continue
            turn = abs(wrap_heading_delta(state.pose.heading_degrees - target.pose.heading_degrees))
            options.append((turn, distance, state.state_id, state))
        for _, _, _, state in sorted(options):
            check_refinement_deadline(self.deadline)
            start, end = (state, target) if inbound else (target, state)
            hint = None
            if state.kind != "road":
                hint = "entrance_throat_to_main" if inbound else "main_to_exit_throat"
            self.attempts += 1
            found = connect_states(self.vehicle, start, end, occupancy=self.occupancy,
                                   policy=self.policy, family_hint=hint)
            if found and found[1].valid:
                edge = found[0]
                if all(seg.distance >= -1e-9 for seg in edge.segments):
                    return edge
        return None

    def pair(self, motion):
        return self.contact(motion.start_state, True), self.contact(motion.exit_state, False)
