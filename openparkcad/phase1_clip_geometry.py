"""Reuse fixed branch extents within one candidate enumeration."""

from collections.abc import Callable
import math

from shapely.geometry import GeometryCollection, MultiPolygon, Polygon

from openparkcad.models import EntranceSpec, SiteSpec, StallSpec


def _plain_geometry_input(value):
    """Keep numeric types and signed zero; custom/stateful values bypass reuse."""
    if type(value) is float:
        return ("float", value.hex()) if math.isfinite(value) else None
    if type(value) is int:
        return ("int", value)
    if type(value) is str:
        return ("str", value)
    if type(value) in (list, tuple):
        parts = tuple(_plain_geometry_input(item) for item in value)
        if any(item is None for item in parts):
            return None
        return (type(value).__name__, parts)
    return None


def _native_number(value):
    return ((type(value) is float and math.isfinite(value))
            or (type(value) is int and value.bit_length() < 1024))


def _native_point(value):
    return type(value) in (list, tuple) and len(value) == 2 and all(_native_number(item) for item in value)


def _native_boundary(value):
    return type(value) in (list, tuple) and len(value) >= 3 and all(_native_point(point) for point in value)


class _BranchClipGeometryCache:
    """Store only immutable-input maximum extents, never layout decisions."""

    def __init__(self):
        self._maximums: dict[tuple, float] = {}
        self._boundaries: dict[tuple, object] = {}
        self._boundary_inputs: dict[tuple, tuple] = {}
        self._geometry_inputs: dict[bytes, bytes] = {}

    def _boundary_key(self, boundary):
        key = _plain_geometry_input(boundary)
        return self._boundary_inputs.setdefault(key, key)

    def maximum(
        self, site: SiteSpec, available, entrance: EntranceSpec, heading: float,
        branch_u: float, side: str, *, scope: str, compute_pitch: Callable[[], float],
        compute: Callable[[], float],
    ) -> float:
        # A cold cache must preserve the original constructor/pitch/provider
        # order, including failures, before inspecting inputs for reuse.
        if not self._maximums:
            result = compute()
            key = self._key(site, available, entrance, heading, branch_u, side, scope, compute_pitch)
        else:
            key = self._key(site, available, entrance, heading, branch_u, side, scope, compute_pitch)
            if key is not None and key in self._maximums:
                return self._maximums[key]
            result = compute()
        if key is not None and _native_number(result):
            self._maximums[key] = result
        return result

    def _key(self, site, available, entrance, heading, branch_u, side, scope, compute_pitch):
        if type(site) is not SiteSpec or type(entrance) is not EntranceSpec:
            return None
        if (type(site.stall) is not StallSpec
                or (site.main_stall is not None and type(site.main_stall) is not StallSpec)
                or (site.branch_stall is not None and type(site.branch_stall) is not StallSpec)):
            return None
        main = site.main_stall or site.stall
        branch = site.branch_stall or main
        if (type(available) not in (Polygon, MultiPolygon, GeometryCollection)
                or not _native_boundary(site.boundary) or not _native_point(entrance.center)
                or not all(_native_number(value) for value in (site.aisle_width, heading, branch_u))
                or type(side) is not str or type(scope) is not str):
            return None
        for spec in (main, branch):
            if (type(spec.family) is not str
                    or not all(_native_number(value) for value in (spec.width, spec.length))
                    or type(spec.allowed_angles) not in (list, tuple)
                    or not all(_native_number(value) for value in spec.allowed_angles)):
                return None
        # Only default providers reach this cache, and every value the pitch
        # helper reads is now a native scalar, so it cannot trigger callbacks.
        pitch = compute_pitch()
        if not _native_number(pitch):
            return None
        inputs = _plain_geometry_input((site.aisle_width,
            (main.family, main.width, main.length), (branch.family, branch.width, branch.length),
            pitch, entrance.center, heading, branch_u, side))
        geometry_key = available.wkb
        geometry_key = self._geometry_inputs.setdefault(geometry_key, geometry_key)
        return (scope, self._boundary_key(site.boundary), inputs, geometry_key)

    def boundary(self, site: SiteSpec, compute: Callable[[], object]):
        if type(site) is not SiteSpec or not _native_boundary(site.boundary):
            return compute()
        key = self._boundary_key(site.boundary)
        if key not in self._boundaries:
            self._boundaries[key] = compute()
        return self._boundaries[key]
