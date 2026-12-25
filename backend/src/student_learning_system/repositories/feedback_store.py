"""Compatibility re-export for the modular repository implementation."""

from . import class_summary_repo as _impl
from ._compat import install_reexports

install_reexports(globals(), [_impl], ['FeedbackConflictError', 'all_feedback', 'student_feedback', 'archive_feedback'])
