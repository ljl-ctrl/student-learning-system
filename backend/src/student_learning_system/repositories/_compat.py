"""Small compatibility helpers for legacy repository module paths."""

import inspect
from functools import wraps


def install_reexports(module_globals, target_modules, names):
    from ._repo_registry import link

    link()
    targets = {}
    for module in target_modules:
        for name in names:
            if hasattr(module, name):
                targets.setdefault(name, module)
                module_globals[name] = getattr(module, name)

    wrappers = {}
    last_values = {name: module_globals[name] for name in targets}

    def sync():
        for name, target in targets.items():
            wrapper = wrappers.get(name)
            current = module_globals.get(name)
            value = target.__dict__.get(name) if current is wrapper else current
            if value is not last_values[name]:
                for module in target_modules:
                    module.__dict__[name] = value
                last_values[name] = value

    for name, target in tuple(targets.items()):
        value = target.__dict__[name]
        if inspect.isfunction(value):
            @wraps(value)
            def proxy(*args, __name=name, **kwargs):
                sync()
                return targets[__name].__dict__[__name](*args, **kwargs)

            wrappers[name] = proxy
            module_globals[name] = proxy

    module_globals["__all__"] = [name for name in targets if not name.startswith("_")]
    module_globals["_sync_legacy_symbols"] = sync
    return targets
