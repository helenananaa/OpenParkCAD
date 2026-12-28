"""Strict optimization.road_network parsing. Booleans are not integers; NaN is not a budget."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

ALLOWED_FAMILIES = frozenset({"legacy", "parallel_ladder", "road_graph"})
ALLOWED_POLICIES = frozenset({"entry_end", "both_ends"})
KNOWN_KEYS = frozenset(
    {
        "enabled",
        "families",
        "graph_feedback",
        "max_skeletons",
        "dominant_axis_count",
        "max_parallel_aisles",
        "max_full_evaluations",
        "refinement_budget_seconds",
        "cross_aisle_policy",
        "allow_one_way_loop",
        "repair",
        "spacing_search",
    }
)
DEFAULT_MAX_SKELETONS = 16
DEFAULT_DOMINANT_AXIS_COUNT = 2
DEFAULT_MAX_PARALLEL_AISLES = 6
DEFAULT_MAX_FULL_EVALUATIONS = 8
DEFAULT_REFINEMENT_BUDGET_SECONDS = 20.0
DEFAULT_FAMILIES = ("road_graph",)
DEFAULT_POLICY = "entry_end"


@dataclass(frozen=True)
class RepairConfig:
    enabled: bool = False
    max_rounds: int = 3
    time_budget_seconds: float = 30.0
    min_retained_stalls: int = 1


@dataclass(frozen=True)
class SpacingSearchConfig:
    enabled: bool = False
    inter_aisle_gaps_m: tuple[float, ...] | None = None
    stall_gaps_m: tuple[float, ...] | None = None
    stall_start_phases: tuple[float, ...] = (0.0, 0.5, 0.75)
    max_variants: int = 4
    stop_after_improvement: bool = True


@dataclass(frozen=True)
class RoadNetworkConfig:
    enabled: bool = False
    families: tuple[str, ...] = DEFAULT_FAMILIES
    max_skeletons: int = DEFAULT_MAX_SKELETONS
    dominant_axis_count: int = DEFAULT_DOMINANT_AXIS_COUNT
    max_parallel_aisles: int = DEFAULT_MAX_PARALLEL_AISLES
    max_full_evaluations: int = DEFAULT_MAX_FULL_EVALUATIONS
    refinement_budget_seconds: float | None = None
    cross_aisle_policy: str = DEFAULT_POLICY
    allow_one_way_loop: bool = False
    repair: RepairConfig = RepairConfig()
    spacing_search: SpacingSearchConfig = SpacingSearchConfig()
    graph_feedback: bool = True


def parse_road_network_mapping(raw: Any) -> RoadNetworkConfig:
    if raw is None:
        return RoadNetworkConfig()
    if not isinstance(raw, dict):
        raise ValueError("optimization.road_network must be an object")
    unknown = sorted(set(raw) - KNOWN_KEYS)
    if unknown:
        raise ValueError(f"optimization.road_network has unknown keys: {', '.join(unknown)}")

    enabled = _optional_bool(raw, "enabled", False)
    families = _optional_families(raw)
    if "road_graph" in families and len(families) != 1:
        raise ValueError("road_graph cannot be mixed with other road_network families")
    if "graph_feedback" in raw and "road_graph" not in families:
        raise ValueError("optimization.road_network.graph_feedback requires road_graph")
    policy = _optional_policy(raw)
    allow_loop = _optional_bool(raw, "allow_one_way_loop", False)
    if allow_loop or policy == "one_way_loop":
        raise ValueError("allow_one_way_loop is unsupported")
    return RoadNetworkConfig(
        enabled=enabled,
        families=families,
        graph_feedback=_optional_bool(raw, "graph_feedback", True),
        max_skeletons=_optional_positive_int(raw, "max_skeletons", DEFAULT_MAX_SKELETONS),
        dominant_axis_count=_optional_positive_int(raw, "dominant_axis_count", DEFAULT_DOMINANT_AXIS_COUNT),
        max_parallel_aisles=_optional_positive_int(raw, "max_parallel_aisles", DEFAULT_MAX_PARALLEL_AISLES),
        max_full_evaluations=_optional_positive_int(raw, "max_full_evaluations", DEFAULT_MAX_FULL_EVALUATIONS),
        refinement_budget_seconds=_optional_positive_finite(raw, "refinement_budget_seconds"),
        cross_aisle_policy=policy,
        allow_one_way_loop=False,
        repair=parse_repair_mapping(raw["repair"]) if "repair" in raw else RepairConfig(),
        spacing_search=parse_spacing_mapping(raw["spacing_search"]) if "spacing_search" in raw else SpacingSearchConfig(),
    )


def parse_spacing_mapping(raw: Any) -> SpacingSearchConfig:
    prefix = "optimization.road_network.spacing_search"
    if not isinstance(raw, dict):
        raise ValueError(f"{prefix} must be an object")
    keys = {"enabled", "inter_aisle_gaps_m", "stall_gaps_m", "stall_start_phases",
            "max_variants", "stop_after_improvement"}
    if set(raw) - keys:
        raise ValueError(f"{prefix} has unknown keys")
    def gaps(key):
        if key not in raw:
            return None
        values = raw[key]
        if not isinstance(values, list) or not 1 <= len(values) <= 8:
            raise ValueError(f"{prefix}.{key} must be an array with 1 to 8 gaps")
        if any(isinstance(x, bool) or not isinstance(x, int | float) or not math.isfinite(x) or x < 0 for x in values):
            raise ValueError(f"{prefix}.{key} must contain finite nonnegative numbers")
        return tuple(sorted({0.0, *(float(x) for x in values)}))
    def phases():
        if "stall_start_phases" not in raw:
            return SpacingSearchConfig().stall_start_phases
        values = raw["stall_start_phases"]
        if not isinstance(values, list) or not 1 <= len(values) <= 8:
            raise ValueError(f"{prefix}.stall_start_phases must be an array with 1 to 8 phases")
        if any(isinstance(x, bool) or not isinstance(x, int | float)
               or not math.isfinite(x) or not 0 <= x < 1 for x in values):
            raise ValueError(f"{prefix}.stall_start_phases must contain finite fractions in [0, 1)")
        return tuple(sorted({0.0, *(float(x) for x in values)}))
    try:
        return SpacingSearchConfig(
            enabled=_optional_bool(raw, "enabled", False), inter_aisle_gaps_m=gaps("inter_aisle_gaps_m"),
            stall_gaps_m=gaps("stall_gaps_m"), stall_start_phases=phases(),
            max_variants=_optional_positive_int(raw, "max_variants", 4),
            stop_after_improvement=_optional_bool(raw, "stop_after_improvement", True),
        )
    except ValueError as exc:
        message = str(exc)
        if prefix not in message:
            message = message.replace("optimization.road_network.", f"{prefix}.")
        raise ValueError(message) from exc


def parse_repair_mapping(raw: Any) -> RepairConfig:
    prefix = "optimization.road_network.repair"
    if not isinstance(raw, dict):
        raise ValueError(f"{prefix} must be an object")
    unknown = sorted(set(raw) - {"enabled", "max_rounds", "time_budget_seconds", "min_retained_stalls"})
    if unknown:
        raise ValueError(f"{prefix} has unknown keys: {', '.join(unknown)}")
    try:
        return RepairConfig(
            enabled=_optional_bool(raw, "enabled", False),
            max_rounds=_optional_positive_int(raw, "max_rounds", 3),
            time_budget_seconds=positive_finite_number(raw.get("time_budget_seconds", 30.0), field=f"{prefix}.time_budget_seconds"),
            min_retained_stalls=_optional_positive_int(raw, "min_retained_stalls", 1),
        )
    except ValueError as exc:
        message = str(exc)
        if prefix not in message:
            message = message.replace("optimization.road_network.", f"{prefix}.")
        raise ValueError(message) from exc


def _optional_bool(raw: dict[str, Any], key: str, default: bool) -> bool:
    if key not in raw:
        return default
    value = raw[key]
    if not isinstance(value, bool):
        raise ValueError(f"optimization.road_network.{key} must be a boolean")
    return value


def _optional_positive_int(raw: dict[str, Any], key: str, default: int) -> int:
    if key not in raw:
        return default
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"optimization.road_network.{key} must be a positive integer")
    if value < 1:
        raise ValueError(f"optimization.road_network.{key} must be a positive integer")
    return value


def positive_finite_number(value: Any, *, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{field} must be a positive finite number")
    parsed = float(value)
    if not math.isfinite(parsed) or parsed <= 0.0:
        raise ValueError(f"{field} must be a positive finite number")
    return parsed


def _optional_positive_finite(raw: dict[str, Any], key: str) -> float | None:
    if key not in raw:
        return None
    return positive_finite_number(raw[key], field=f"optimization.road_network.{key}")


def _optional_families(raw: dict[str, Any]) -> tuple[str, ...]:
    if "families" not in raw:
        return DEFAULT_FAMILIES
    families = raw["families"]
    if not isinstance(families, list) or not families or any(not isinstance(item, str) for item in families):
        raise ValueError("optimization.road_network.families must be an array of strings")
    illegal = [item for item in families if item not in ALLOWED_FAMILIES]
    if illegal:
        raise ValueError(f"unknown road_network family: {illegal[0]}")
    return tuple(families)


def _optional_policy(raw: dict[str, Any]) -> str:
    if "cross_aisle_policy" not in raw:
        return DEFAULT_POLICY
    policy = raw["cross_aisle_policy"]
    if policy == "one_way_loop":
        raise ValueError("allow_one_way_loop is unsupported")
    if not isinstance(policy, str) or policy not in ALLOWED_POLICIES:
        raise ValueError("cross_aisle_policy must be entry_end or both_ends")
    return policy
