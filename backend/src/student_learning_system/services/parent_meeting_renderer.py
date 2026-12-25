"""Backward-compatible module alias for student_learning_system.agents.meeting_report.html_renderer."""

import importlib as _importlib
import sys as _sys

_implementation = _importlib.import_module("student_learning_system.agents.meeting_report.html_renderer")
_sys.modules[__name__] = _implementation
