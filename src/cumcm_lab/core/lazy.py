"""PEP 562 lazy attribute loading helper for fast package startup."""

from __future__ import annotations

import importlib
from typing import Any, Callable, Mapping


def make_lazy_getattr(
    package: str,
    exports: Mapping[str, tuple[str, str]],
    module_globals: dict[str, Any],
) -> Callable[[str], Any]:
    """Return a module-level ``__getattr__`` that resolves and caches symbols on first access."""

    def _lazy_getattr(name: str) -> Any:
        target = exports.get(name)
        if target is None:
            raise AttributeError(f"module {package!r} has no attribute {name!r}")
        submod_name, attr_name = target
        module = importlib.import_module(f".{submod_name}", package)
        value = getattr(module, attr_name)
        module_globals[name] = value
        return value

    return _lazy_getattr
