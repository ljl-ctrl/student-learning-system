"""Compatibility re-export for the modular repository implementation."""

from . import meeting_repo as _impl
from ._compat import install_reexports

MINUTES_FIELDS = (
    "parent_sentiment",
    "parent_feedback",
    "agreed_actions",
    "next_follow_up_date",
    "wechat_sync_text",
)

install_reexports(globals(), [_impl], ['_view', 'reports', 'report', '_merge_missing_minutes', 'save_report', 'save_minutes', 'delete_report', 'MINUTES_FIELDS'])
