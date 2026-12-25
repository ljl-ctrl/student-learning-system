"""Compatibility re-export for the modular repository implementation."""

from . import renewal_repo as _renewal
from . import student_repo as _student
from ._compat import install_reexports

install_reexports(globals(), [_student, _renewal], ['source_stats', 'summary', 'delete_summary', 'save_summary', 'sync_diagnostic_summary', '_report', 'save_report', 'reports', 'save_record', 'records'])
