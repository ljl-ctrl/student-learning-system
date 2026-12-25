"""Compatibility re-export for the modular repository implementation."""

from . import seed as _seed
from ._compat import install_reexports

install_reexports(globals(), [_seed], ['_seed', '_seed_catalog_exams', '_seed_exam_reviews', '_seed_meetings_renewals', '_seed_operations'])
