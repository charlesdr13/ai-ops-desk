import importlib
import pkgutil

import opsdesk.modules


def load_modules() -> list[tuple[str, object]]:
    """Import every package under opsdesk/modules (reads the package __path__ at call time)."""
    return [
        (m.name, importlib.import_module(f"opsdesk.modules.{m.name}"))
        for m in sorted(pkgutil.iter_modules(opsdesk.modules.__path__), key=lambda m: m.name)
        if m.ispkg
    ]
