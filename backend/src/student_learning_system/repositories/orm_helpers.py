"""Compatibility re-export for the modular repository implementation."""

from . import base_repo as _impl
from ._compat import install_reexports

install_reexports(globals(), [_impl], ['as_dict', 'select_one', 'is_duplicate', 'insert_once', 'lock_or_create', 'add', 'add_many'])
