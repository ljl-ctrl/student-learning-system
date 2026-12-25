# ruff: noqa: F401
"""Domain seed routines."""

from .._compat import install_reexports
from . import catalog_exams as _catalog
from . import exam_reviews as _reviews
from . import meetings_renewals as _meetings
from . import operations as _operations
from . import students as _students

install_reexports(globals(), [_students, _catalog, _reviews, _meetings, _operations], ['_seed', '_seed_catalog_exams', '_seed_exam_reviews', '_seed_meetings_renewals', '_seed_operations'])
