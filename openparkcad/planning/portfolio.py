"""Compatibility portfolio for explicitly selected legacy ladders only."""

from openparkcad.models import SiteSpec
from openparkcad.road_network_config import RoadNetworkConfig
from openparkcad.topology_generators.parallel_ladder import LadderGenerationResult


def prepare_portfolio(site: SiteSpec, ladder: LadderGenerationResult, config: RoadNetworkConfig,
                      deadline: float, *, maximize: bool):
    max_full = config.max_full_evaluations
    from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates
    from openparkcad.road_traversal_models import parse_traversal_policy, vehicle_support_reason

    packing = None
    if (config.spacing_search.enabled and config.repair.enabled
            and not config.spacing_search.stop_after_improvement and config.cross_aisle_policy == "both_ends"
            and parse_traversal_policy(site).requested and not vehicle_support_reason(site.vehicle)
            and site.stall.family == "perpendicular" and config.max_parallel_aisles >= 2):
        from openparkcad.topology_generators.aisle_packing import refine_placements

        ladder, packing = refine_placements(site, ladder, config, deadline)
    ladder, spacing = expand_spacing_candidates(site, ladder, config.spacing_search,
                                               deadline=deadline, evaluation_limit=max_full, outer_rows=maximize)
    candidates = list(ladder.candidates)
    if maximize or (packing and packing["retained"]):
        from openparkcad.topology_generators.aisle_packing import prioritize_clearance

        candidates = prioritize_clearance(candidates)
        if spacing is not None:
            spacing["candidate_schedule"] = "clearance_per_road_first-1"
    return ladder, candidates, spacing, packing
