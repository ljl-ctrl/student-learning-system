"""Compatibility re-export for the modular repository implementation."""

from . import study_plan_link_repo as _link
from . import study_plan_repo as _version
from ._compat import install_reexports

install_reexports(globals(), [_version, _link], ['PlanConflictError', 'uid', 'timestamp', 'lock_student', '_current_group', '_target', '_token', '_check_base', '_published', '_content', 'current', 'original', '_normalised_snapshot', 'plan_versions', 'list_plans', 'exam_plan_materials', '_identity', 'diff_summary', 'record', 'publish', 'confirm', '_save_progress', 'update_statuses', 'change_lifecycle', '_revisions', '_item_ids', '_unlink_summaries', 'terminate', '_selected_refs', 'detach_exam_selections', '_report_references', '_deletion_details', 'deletion_impact', '_delete_unused_sources', 'delete_plan', 'delete_revision', 'summary_event', '_linked', 'suggestions', 'auto_link_lesson_summary', 'remove_other_subject_links', 'sync'])
