"""Bounded pure constraint shapes shared only by one generation invocation."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar

import shapely
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon

from openparkcad.geometry_reuse import _native_geometry_input_key


class _ConstraintGeometryMemo:
    def __init__(self, max_entries=256):
        if type(max_entries) is not int or max_entries < 1:
            raise ValueError("Constraint shape capacity must be a positive integer")
        self.max_entries = max_entries
        self.entries = OrderedDict()
        self.hits = self.misses = self.evictions = 0

    def _resolve(self, key, build, original=None):
        entry = self.entries.get(key)
        if entry is not None and (type(entry[1]) is Polygon or type(entry[1]) is MultiPolygon or type(entry[1]) is GeometryCollection):
            self.hits += 1
            self.entries.move_to_end(key)
            return entry[1]
        self.misses += 1
        geometry = build()
        # Oversized, custom and unsuccessful shapes retain the original path.
        if ((type(geometry) is not Polygon and type(geometry) is not MultiPolygon and type(geometry) is not GeometryCollection)
                or geometry.is_empty or not geometry.is_valid
                or shapely.get_num_coordinates(geometry) > 512):
            return geometry
        self.entries[key] = (original if original is not None else geometry, geometry)
        if len(self.entries) > self.max_entries:
            self.entries.popitem(last=False)
            self.evictions += 1
        return geometry

    def shape(self, stage, raw, label, build):
        if type(label) is not str:
            return build()
        key = _native_geometry_input_key(raw, _max_nodes=2048)
        return build() if key is None else self._resolve((stage, key), build)

    def buffer(self, geometry, distance, options, build):
        if ((type(geometry) is not Polygon and type(geometry) is not MultiPolygon and type(geometry) is not GeometryCollection)
                or shapely.get_num_coordinates(geometry) > 512):
            return build()
        key = _native_geometry_input_key((distance, options), _max_nodes=128)
        if key is None:
            return build()
        # Keep the original alive; its object ID cannot be reused while cached.
        return self._resolve(("buffer", id(geometry), key), build, geometry)


_constraint_geometry_memo = ContextVar("openparkcad_constraint_geometry_memo", default=None)


@contextmanager
def _constraint_geometry_scope():
    """Nested generation reuses shapes, never any constraint acceptance."""
    current = _constraint_geometry_memo.get()
    if current is not None:
        yield current
        return
    memo = _ConstraintGeometryMemo()
    token = _constraint_geometry_memo.set(memo)
    try:
        yield memo
    finally:
        _constraint_geometry_memo.reset(token)
