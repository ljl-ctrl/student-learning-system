"""Compatibility re-export for the modular repository implementation."""

from . import coach_repo as _impl
from ._compat import install_reexports

install_reexports(globals(), [_impl], ['_json', 'session_view', 'case_view', 'list_sessions', 'get_session', 'create_session', 'update_session', 'delete_session', 'list_cases', 'create_case', 'delete_case'])
