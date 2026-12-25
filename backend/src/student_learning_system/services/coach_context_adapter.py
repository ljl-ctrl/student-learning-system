"""Backward-compatible module alias for student_learning_system.agents.coach.context_adapter."""

import importlib as _importlib
import sys as _sys

_implementation = _importlib.import_module("student_learning_system.agents.coach.context_adapter")
_sys.modules[__name__] = _implementation
