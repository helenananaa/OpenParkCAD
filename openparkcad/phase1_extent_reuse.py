"""Invocation-local reuse of native Phase 1 scalar geometry searches."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from functools import _lru_cache_wrapper
import math
from types import BuiltinFunctionType, CodeType, FunctionType, ModuleType

try:
    from numpy._core._multiarray_umath import _ArrayFunctionDispatcher
except ImportError:
    try:
        from numpy.core._multiarray_umath import _ArrayFunctionDispatcher
    except ImportError:
        # Older NumPy uses ordinary Python wrappers, already tracked below.
        _ArrayFunctionDispatcher = None

from openparkcad.geometry_reuse import _native_geometry_input_key, _native_provider_defaults, _native_provider_defaults_unchanged
from openparkcad.models import StallSpec


# Admission adds no calls through newly introduced names in generator's
# namespace. These native operations cannot invoke custom container methods.
_ADMISSION_TYPE = type
_ADMISSION_LIST = list
_ADMISSION_TUPLE = tuple
_ADMISSION_LEN = len
_ADMISSION_STALL_SPEC = StallSpec


class _ExtentProviderSnapshot:
    """Watch the actual function globals and transparent wrapper closures."""

    def __init__(self, functions, namespaces, classes=()):
        bindings, states, closures = {}, {}, {}
        wrappers = {}
        warning_states = {}
        modules = {}
        self.native_modules = True
        self.native_closures = True
        pending = list(functions)
        class_names = {}
        self.class_paths = tuple((kind, kind.__mro__) for kind, _ in classes)
        for kind, names in classes:
            for base in kind.__mro__:
                class_names.setdefault(base, set()).update(names)
        namespaces = (*namespaces, *((base.__dict__, names) for base, names in class_names.items()))

        def watch(value):
            if type(value) is property:
                pending.append(value.fget)
            elif type(value) is staticmethod or type(value) is classmethod:
                pending.append(value.__func__)
            elif type(value) is FunctionType:
                pending.append(value)
            elif ((type(value) is _lru_cache_wrapper or type(value) is _ArrayFunctionDispatcher)
                  and value not in wrappers):
                # Exact native stdlib/NumPy wrappers expose their original
                # Python function; unknown callables are never read.
                wrapped = value.__wrapped__
                wrappers[value] = wrapped
                if type(wrapped) is FunctionType:
                    pending.append(wrapped)

        def bind(namespace, name):
            value = namespace.get(name)
            bindings[(id(namespace), name)] = (namespace, name, name in namespace, value)
            watch(value)

        for namespace, names in namespaces:
            for name in names:
                bind(namespace, name)
        while pending:
            function = pending.pop()
            if type(function) is not FunctionType or function in states:
                continue
            complete_state = _native_provider_defaults(function)
            # The shared snapshot still enforces its complete-chain refusal
            # rules. Each underlying function is registered independently, so
            # checking this function's first record avoids repeated tail work.
            states[function] = None if complete_state is None else complete_state[:1]
            if complete_state is not None:
                pending.extend(original for original, *_ in complete_state[1:])
            if states[function] is None and getattr(function, "__wrapped__", None) is None:
                # Native geometry constructors enter warnings.simplefilter;
                # its fixed builtin Warning default is immutable. Extend only
                # that native constant, keeping arbitrary class defaults closed.
                def fixed_default(value):
                    kind = type(value)
                    return (value is Warning or kind is type(None) or kind is bool or kind is int
                            or kind is float or kind is str
                            or (kind is tuple and all(fixed_default(item) for item in value)))

                defaults = function.__defaults__
                keyword = function.__kwdefaults__
                key = None if keyword is None else _native_geometry_input_key(keyword, _max_nodes=128)
                if (type(defaults) is tuple and any(value is Warning for value in defaults)
                        and fixed_default(defaults) and (keyword is None or key is not None)):
                    warning_states[function] = (function.__code__, defaults, key)
            cells = []
            for cell in function.__closure__ or ():
                try:
                    value = cell.cell_contents
                except ValueError:
                    value = _EMPTY_CELL
                key = None
                if type(value) is list or type(value) is tuple or type(value) is dict:
                    key = _native_geometry_input_key(value, _max_nodes=128)
                    if key is None:
                        self.native_closures = False
                cells.append((cell, value, key))
                watch(value)
            closures[function] = tuple(cells)
            wrapped = getattr(function, "__wrapped__", None)
            if type(wrapped) is FunctionType:
                pending.append(wrapped)
            # Project helpers and Shapely wrappers expose their dependency
            # bindings directly. Other library Python callables are checked
            # themselves, without traversing unrelated implementation trees.
            module_name = function.__module__
            if type(module_name) is not str:
                # Function metadata can be replaced independently of its
                # implementation. Unknown module names keep the original
                # computation without calling metadata methods at import.
                self.native_modules = False
                continue
            if not module_name.startswith(("openparkcad.", "shapely.")):
                continue
            namespace = function.__globals__
            codes, names = [function.__code__], set()
            while codes:
                code = codes.pop()
                names.update(code.co_names)
                codes.extend(value for value in code.co_consts if type(value) is CodeType)
            for name in names:
                bind(namespace, name)
                if name not in namespace:
                    builtins = namespace.get("__builtins__")
                    if type(builtins) is ModuleType:
                        builtins = builtins.__dict__
                    if type(builtins) is dict and name in builtins:
                        bind(builtins, name)
                    continue
                value = namespace[name]
                if type(value) is ModuleType:
                    modules[id(value)] = value
                    for attribute in names:
                        if attribute in value.__dict__:
                            bind(value.__dict__, attribute)
                elif issubclass(type(value), ModuleType):
                    # The target is the fixed builtin ModuleType. Inspecting
                    # the actual type avoids a user's __class__/__mro__ getter.
                    self.native_modules = False
        self.bindings = tuple(bindings.values())
        # Reuse one native mappingproxy/get method per actual class namespace,
        # merging repeated function/global references to the same binding.
        groups = {}
        for namespace, name, present, value in self.bindings:
            group = groups.setdefault(id(namespace), (namespace, []))
            group[1].append((name, value if present else _MISSING_BINDING))
        self.binding_groups = tuple((namespace, tuple(items)) for namespace, items in groups.values())
        self.states = tuple((function, state) for function, state in states.items() if function not in warning_states)
        self.warning_states = tuple(warning_states.items())
        self.closures = tuple(closures.values())
        self.wrappers = tuple(wrappers.items())
        self.modules = tuple(modules.values())

    def unchanged(self):
        if not self.native_modules or any(type(module) is not ModuleType for module in self.modules):
            return False
        if any(type(wrapper) is not _lru_cache_wrapper and type(wrapper) is not _ArrayFunctionDispatcher
               for wrapper, _ in self.wrappers):
            return False
        if not self.native_closures:
            return False
        if any(kind.__mro__ is not original for kind, original in self.class_paths):
            return False
        for namespace, items in self.binding_groups:
            current = namespace.get
            if any(current(name, _MISSING_BINDING) is not original for name, original in items):
                return False
        if any(not _native_provider_defaults_unchanged(function, state) for function, state in self.states):
            return False
        for function, (code, defaults, key) in self.warning_states:
            keyword = function.__kwdefaults__
            current = None if keyword is None else _native_geometry_input_key(keyword, _max_nodes=128)
            if (function.__code__ is not code or function.__defaults__ is not defaults
                    or getattr(function, "__wrapped__", None) is not None or current != key
                    or (keyword is not None and current is None)):
                return False
        if any((type(original) is not FunctionType and type(original) is not BuiltinFunctionType)
               or wrapper.__wrapped__ is not original
               for wrapper, original in self.wrappers):
            return False
        for cells in self.closures:
            for cell, original, key in cells:
                try:
                    current = cell.cell_contents
                except ValueError:
                    current = _EMPTY_CELL
                if (current is not original
                        or (key is not None and _native_geometry_input_key(current, _max_nodes=128) != key)):
                    return False
        return True


_EMPTY_CELL = object()
_MISSING_BINDING = object()


def _finite_native_extent_wkb(data):
    """Inspect bounded native WKB coordinates without another GEOS operation."""
    if type(data) is not bytes or len(data) > 65536:
        return False
    position, nodes, coordinates = 0, 0, 0

    def unsigned(size, order):
        nonlocal position
        if position + size > len(data):
            return None
        result = int.from_bytes(data[position:position + size], order)
        position += size
        return result

    def points(count, dimensions, order):
        nonlocal coordinates
        if count is None or count > 512 or coordinates + count > 512:
            return False
        coordinates += count
        for _ in range(count * dimensions):
            bits = unsigned(8, order)
            if bits is None or bits & 0x7FF0000000000000 == 0x7FF0000000000000:
                return False
        return True

    def geometry(depth):
        nonlocal nodes
        nodes += 1
        if depth > 32 or nodes > 2048:
            return False
        endian = unsigned(1, "little")
        if endian != 0 and endian != 1:
            return False
        order = "little" if endian else "big"
        encoded = unsigned(4, order)
        if encoded is None:
            return False
        dimensions = 2 + bool(encoded & 0x80000000) + bool(encoded & 0x40000000)
        kind = encoded & 0x1FFFFFFF
        if encoded & 0x20000000 and unsigned(4, order) is None:
            return False
        # Both native extended WKB and ISO dimension offsets are explicit.
        if kind >= 1000:
            offset, kind = divmod(kind, 1000)
            if dimensions != 2 or offset not in (1, 2, 3):
                return False
            dimensions = 4 if offset == 3 else 3
        if kind == 1:
            return points(1, dimensions, order)
        if kind == 2:
            return points(unsigned(4, order), dimensions, order)
        count = unsigned(4, order)
        if count is None or count > 2048:
            return False
        if kind == 3:
            return all(points(unsigned(4, order), dimensions, order) for _ in range(count))
        if kind in (4, 5, 6, 7):
            return all(geometry(depth + 1) for _ in range(count))
        return False

    return geometry(0) and position == len(data)


class _Phase1ExtentMemo:
    """Cache successful scalar results, retaining at most 128 bounded keys."""

    def __init__(self, max_entries=128, *, enabled=True):
        if type(max_entries) is not int or max_entries < 1:
            raise ValueError("Phase 1 extent capacity must be a positive integer")
        self.max_entries = max_entries
        self.enabled = enabled
        self.entries = OrderedDict()
        self.hits = self.misses = self.evictions = 0

    def resolve(self, key_factory, providers_unchanged, compute):
        if not self.enabled:
            return compute()
        # Overrides and custom values keep the old calls and first exception.
        if not providers_unchanged():
            return compute()
        key = key_factory()
        if key is None:
            return compute()
        if key in self.entries:
            self.hits += 1
            self.entries.move_to_end(key)
            return self.entries[key]
        self.misses += 1
        result = compute()
        if (type(result) is float and math.isfinite(result)
                and providers_unchanged() and key == key_factory()):
            self.entries[key] = result
            if len(self.entries) > self.max_entries:
                self.entries.popitem(last=False)
                self.evictions += 1
        return result


_phase1_extent_memo = ContextVar("openparkcad_phase1_extent_memo", default=None)


def _configure_phase1_extent_candidates(candidates):
    """Admit native catalogs only after the original candidate lookup."""
    memo = _phase1_extent_memo.get()
    if memo is None:
        return
    memo.enabled = False
    kind = _ADMISSION_TYPE(candidates)
    if ((kind is not _ADMISSION_LIST and kind is not _ADMISSION_TUPLE)
            or _ADMISSION_LEN(candidates) < 4):
        return
    for stall in candidates:
        if _ADMISSION_TYPE(stall) is not _ADMISSION_STALL_SPEC:
            return
    memo.enabled = True


@contextmanager
def _phase1_extent_scope(*, enabled=True):
    """Each public invocation owns its searches; nested invocations isolate."""
    memo = _Phase1ExtentMemo(enabled=enabled)
    token = _phase1_extent_memo.set(memo)
    try:
        yield memo
    finally:
        _phase1_extent_memo.reset(token)
