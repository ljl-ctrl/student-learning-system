"""Backward-compatible module alias for student_learning_system.agents._core.stream_protocol."""

import importlib as _importlib
import sys as _sys

_implementation = _importlib.import_module("student_learning_system.agents._core.stream_protocol")
_sys.modules[__name__] = _implementation
