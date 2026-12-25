"""Backward-compatible module alias for student_learning_system.agents.student_summary.agent."""

import importlib as _importlib
import sys as _sys

_implementation = _importlib.import_module("student_learning_system.agents.student_summary.agent")
_sys.modules[__name__] = _implementation
