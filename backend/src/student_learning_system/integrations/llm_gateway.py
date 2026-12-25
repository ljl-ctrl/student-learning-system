"""Backward-compatible module alias for student_learning_system.agents._core.llm_gateway."""

import importlib as _importlib
import sys as _sys

_implementation = _importlib.import_module("student_learning_system.agents._core.llm_gateway")
_sys.modules[__name__] = _implementation
