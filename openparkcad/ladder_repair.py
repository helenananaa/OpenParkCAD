"""Compatibility adapter for older fixed-ladder callers and their validation hooks."""
import time

from openparkcad.layout_locks import locks_satisfied, lock_site_conflicts
from openparkcad.network_repair import RepairChecks, VERSION, repair_fixed_network
from openparkcad.parking_motion_adapter import parking_motion_for_stall
from openparkcad.parking_selection import select_stalls as _select_stalls
from openparkcad.road_traversal_models import parse_traversal_policy

__all__ = ["VERSION", "repair_ladder_layout", "_select_stalls"]


def repair_ladder_layout(layout, config, *, backend="greedy", deadline=None, prune_blocked_stalls=False):
    checks = RepairChecks(time.perf_counter, parse_traversal_policy, parking_motion_for_stall,
                          locks_satisfied, lock_site_conflicts)
    return repair_fixed_network(layout, config, backend=backend, deadline=deadline,
                                prune_blocked_stalls=prune_blocked_stalls, checks=checks)
