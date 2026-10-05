"""Exact snapshots for invocation-local reuse of native geometry inputs."""
from __future__ import annotations

import math
from types import FunctionType

import shapely

_NATIVE_DEFAULT_ENUMS = tuple(
    provider for namespace in (shapely, getattr(shapely, "creation", None))
    for name in ("HandleNaN", "BufferCapStyle", "BufferJoinStyle")
    if (provider := getattr(namespace, name, None)) is not None
)


class _UncacheableGeometryInput(Exception):
    pass


def _provider_keyword_key(defaults):
    if type(defaults) is not dict or len(defaults) > 128:
        return None
    result = []
    for name, value in defaults.items():
        if type(name) is not str or len(name) > 4096:
            return None
        if any(type(value) is native for native in _NATIVE_DEFAULT_ENUMS):
            # Fixed Shapely enum members are singletons. Keep their identity;
            # do not coerce arbitrary user scalar subclasses into native keys.
            result.append((name, "library_enum", type(value), id(value)))
        else:
            key = _native_geometry_input_key(value, _max_nodes=128)
            if key is None:
                return None
            result.append((name, "native", key))
    return tuple(result)


def _native_provider_defaults(provider):
    """Snapshot defaults through transparent Python decorator wrappers."""
    if type(provider) is property:
        provider = provider.fget

    def immutable(value, depth=0):
        kind = type(value)
        return (kind is type(None) or kind is bool or kind is int or kind is float or kind is str) or (
            kind is tuple and depth < 64 and all(immutable(child, depth + 1) for child in value)
        )

    records, seen = [], set()
    while provider is not None:
        if type(provider) is not FunctionType or id(provider) in seen or len(records) >= 8:
            return None
        seen.add(id(provider))
        defaults = getattr(provider, "__defaults__", None)
        keyword_defaults = getattr(provider, "__kwdefaults__", None)
        key = None if keyword_defaults is None else _provider_keyword_key(keyword_defaults)
        if not immutable(defaults) or (keyword_defaults is not None and key is None):
            return None
        wrapped = getattr(provider, "__wrapped__", None)
        records.append((provider, getattr(provider, "__code__", None), defaults, key, wrapped))
        provider = wrapped
    return tuple(records)


def _native_provider_defaults_unchanged(provider, state):
    if type(provider) is property:
        provider = provider.fget
    if state is None:
        return False
    for original, code, defaults, key, wrapped in state:
        if (provider is not original or getattr(provider, "__code__", None) is not code
                or getattr(provider, "__defaults__", None) is not defaults
                or getattr(provider, "__wrapped__", None) is not wrapped):
            return False
        current = getattr(provider, "__kwdefaults__", None)
        if current is None:
            if key is not None:
                return False
        elif key is None or _provider_keyword_key(current) != key:
            return False
        provider = wrapped
    return True


def _native_geometry_input_key(value, *, _max_nodes=100_000):
    """Keep scalar bits and container order; refuse custom or cyclic inputs.

    This reads only plain built-in containers and values. Unsupported inputs
    remain on their original computation path, without coercing user objects.
    """
    if _max_nodes < 1:
        return None
    kind = type(value)
    if kind is type(None) or kind is bool or kind is int or kind is str:
        if (kind is int and value.bit_length() > 4096) or (kind is str and len(value) > 4096):
            return None
        return kind, value
    if kind is float:
        return (float, value.hex()) if math.isfinite(value) else None
    remaining = _max_nodes
    active = set()

    def snapshot(item, depth):
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or depth > 64:
            raise _UncacheableGeometryInput
        kind = type(item)
        if kind is int and item.bit_length() > 4096:
            raise _UncacheableGeometryInput
        if kind is str and len(item) > 4096:
            raise _UncacheableGeometryInput
        if kind is type(None) or kind is bool or kind is int or kind is str:
            return kind, item
        if kind is float:
            if not math.isfinite(item):
                raise _UncacheableGeometryInput
            return float, item.hex()
        if (kind is not list and kind is not tuple and kind is not dict) or id(item) in active:
            raise _UncacheableGeometryInput
        active.add(id(item))
        try:
            if kind is dict:
                entries = []
                for key, child in item.items():
                    if type(key) is not str or len(key) > 4096:
                        raise _UncacheableGeometryInput
                    entries.append((key, snapshot(child, depth + 1)))
                return dict, tuple(entries)
            return kind, tuple(snapshot(child, depth + 1) for child in item)
        finally:
            active.remove(id(item))

    try:
        return snapshot(value, 0)
    except (_UncacheableGeometryInput, RecursionError, RuntimeError):
        return None
