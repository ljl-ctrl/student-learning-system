"""Register repository implementation namespaces for legacy cross-domain references."""

_REGISTRATIONS = []


def register(namespace, names):
    _REGISTRATIONS.append((namespace, tuple(names)))


def link():
    symbols = {}
    for namespace, names in _REGISTRATIONS:
        for name in names:
            if name in namespace:
                symbols[name] = namespace[name]
    for namespace, _ in _REGISTRATIONS:
        for name, value in symbols.items():
            namespace.setdefault(name, value)
    return symbols


def set_symbol(name, value):
    for namespace, _ in _REGISTRATIONS:
        namespace[name] = value
