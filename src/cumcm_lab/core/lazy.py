"""PEP 562 lazy attribute loading helper for fast package startup."""

from __future__ import annotations

import importlib
from typing import Any, Callable, Mapping


def make_lazy_getattr(
    package: str, exports: Mapping[str, tuple[str, str]], module_globals: dict[str, Any]
) -> Callable[[str], Any]:
    def _lazy_getattr(name: str) -> Any:
        target = exports.get(name)
        if target is None:
            raise AttributeError(f"module {package!r} has no attribute {name!r}")
        module = importlib.import_module(f".{target[0]}", package)
        value = getattr(module, target[1])
        module_globals[name] = value
        return value

    return _lazy_getattr
