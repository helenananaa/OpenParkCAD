"""Snapshots preserve native scalar bits without calling custom inputs."""
import math
from functools import wraps
import inspect

import pytest
import shapely

from openparkcad.geometry_reuse import (
    _native_geometry_input_key as key, _native_provider_defaults, _native_provider_defaults_unchanged,
)


@pytest.mark.parametrize("left,right", [(0.0, -0.0), (1, 1.0), (True, 1),
    ([1, 2], (1, 2)), ({"a": 1, "b": 2}, {"b": 2, "a": 1}),
    (1.0, math.nextafter(1.0, 2.0))])
def test_native_representation_differences_are_preserved(left, right):
    assert key(left) != key(right)


def test_mutating_nested_coordinates_changes_key_and_preserves_old_snapshot():
    raw = {"points": [[0.0, 1], [2, 3]]}
    before = key(raw)
    raw["points"][0][0] = -0.0
    assert before == key({"points": [[0.0, 1], [2, 3]]})
    assert key(raw) != before


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"),
    1 << 4097, "x" * 4097, {1: "numeric-key"}, {"x" * 4097: 1}])
def test_unsupported_native_values_are_not_cached(value):
    assert key(value) is None


def test_cycles_depth_and_size_are_bounded():
    cycle = []
    cycle.append(cycle)
    assert key(cycle) is None
    deep = []
    for _ in range(66):
        deep = [deep]
    assert key(deep) is None
    assert key([1, 2, 3], _max_nodes=3) is None
    assert key([1, 2, 3], _max_nodes=4) is not None


def test_shared_acyclic_objects_are_supported():
    points = [0, 1]
    assert key([points, points]) == key([[0, 1], [0, 1]])


def test_custom_values_are_refused_without_running_user_methods():
    class Custom:
        def __float__(self):
            raise AssertionError("coerced custom input")

        def __eq__(self, other):
            raise AssertionError("compared custom input")

    class CustomDict(dict):
        def items(self):
            raise AssertionError("traversed custom mapping")

    class CustomList(list):
        def __iter__(self):
            raise AssertionError("traversed custom sequence")

    for value in (Custom(), CustomDict(a=1), CustomList([1])):
        assert key(value) is None


def test_inner_decorated_provider_default_and_keyword_mutations_are_detected():
    def original(value=1, *, enabled=False):
        return value, enabled

    @wraps(original)
    def wrapped(*args, **kwargs):
        return original(*args, **kwargs)

    state = _native_provider_defaults(wrapped)
    assert _native_provider_defaults_unchanged(wrapped, state)
    original.__kwdefaults__["enabled"] = True
    assert not _native_provider_defaults_unchanged(wrapped, state)
    original.__kwdefaults__["enabled"] = False
    original.__defaults__ = (2,)
    assert not _native_provider_defaults_unchanged(wrapped, state)


def test_mutable_positional_defaults_and_wrapper_cycles_disable_reuse():
    def mutable(value=[]):
        return value

    assert _native_provider_defaults(mutable) is None
    assert not _native_provider_defaults_unchanged(mutable, None)
    mutable.__wrapped__ = mutable
    assert _native_provider_defaults(mutable) is None


def test_library_enum_keyword_defaults_are_supported_and_replacements_detected(monkeypatch):
    provider = shapely.linestrings
    state = _native_provider_defaults(provider)
    assert state is not None and _native_provider_defaults_unchanged(provider, state)
    inner = inspect.unwrap(provider)
    if "handle_nan" in (inner.__kwdefaults__ or {}):
        original = inner.__kwdefaults__["handle_nan"]
        monkeypatch.setitem(inner.__kwdefaults__, "handle_nan", int(original))
        assert not _native_provider_defaults_unchanged(provider, state)


def test_custom_metaclass_equality_is_never_called_by_native_type_checks():
    class Meta(type):
        def __eq__(self, other):
            raise AssertionError("called custom type equality")

    class Custom(metaclass=Meta):
        pass

    def provider(*, options=None):
        return options

    state = _native_provider_defaults(provider)
    provider.__kwdefaults__["options"] = Custom()
    assert key(Custom()) is None
    assert not _native_provider_defaults_unchanged(provider, state)
    assert _native_provider_defaults(provider) is None


def test_unknown_wrapped_callables_are_refused_without_reading_user_attributes():
    class Custom:
        def __getattribute__(self, name):
            raise AssertionError("read custom provider attributes")

    def provider():
        return None

    provider.__wrapped__ = Custom()
    assert _native_provider_defaults(Custom()) is None
    assert _native_provider_defaults(provider) is None
