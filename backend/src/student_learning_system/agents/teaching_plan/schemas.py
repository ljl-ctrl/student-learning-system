from typing import Annotated, Literal

from pydantic import Field, model_validator

from student_learning_system.schemas.feedback import Model

Status = Literal["completed", "pending", "skipped"]
PlanLifecycle = Literal["active", "completed", "terminated"]
LegacyStatus = Literal["completed", "in_progress", "pending", "adjusted", "skipped"]
Relation = Literal["new_lesson", "review_consolidate", "drill_practice", "manual_link"]
Label = Annotated[str, Field(min_length=1, max_length=500)]
Hours = Annotated[float, Field(gt=0, le=100000, allow_inf_nan=False)]


class SummaryBlocks(Model):
    baseline_assessment: str | None = None
    stage_goals: str | None = None
    home_school_advice: str | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_blocks(cls, value):
        if isinstance(value, dict):
            return {
                "baseline_assessment": value.get("baseline_assessment"),
                "stage_goals": value.get("stage_goals")
                or "\n".join(item for item in (value.get("overall_strategy"), value.get("short_term_goals"), value.get("disclaimer_note")) if item)
                or None,
                "home_school_advice": value.get("home_school_advice"),
            }
        return value


class PlanWarning(Model):
    code: Literal[
        "GRADE_MISMATCH", "COMPLETED_INFERRED", "TOTAL_MISMATCH", "STAGE_AUTO_SPLIT", "OTHER"
    ]
    level: Literal["error", "warning", "info"]
    title: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=1000)
    meta: dict = Field(default_factory=dict)


class PlanParseFeedback(Model):
    actionable_warnings: list[PlanWarning] = Field(default_factory=list, max_length=4)
    parse_audit_logs: list[str] = Field(default_factory=list, max_length=100)


class PlanStage(Model):
    stage_id: str = Field(min_length=1, max_length=100)
    stage_order: int = Field(ge=1)
    name: Label
    items: list["PlanItem"] = Field(default_factory=list, max_length=500)


class PlanItem(Model):
    seq: int = 1
    phase_name: Label = "主阶段"
    topic: Label
    key_points: list[Label] = Field(default_factory=list, max_length=100)
    normalized_chapters: list[Label] = Field(default_factory=list, max_length=100)
    planned_sessions: int = Field(default=1, ge=1, le=10000)
    planned_hours: Hours | None = None
    status: Status = "pending"
    remark: str | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_status(cls, value):
        if isinstance(value, dict):
            data = dict(value)
            if data.get("status") in {"in_progress", "adjusted"}:
                data["status"] = "pending"
            return data
        return value


class TeachingPlanContent(Model):
    title: Label
    subject: str = Field(min_length=1, max_length=128)
    grade: str | None = None
    teacher_name: str | None = None
    term: str | None = Field(default=None, max_length=100)
    unit_label: Literal["课时", "节"] = "课时"
    declared_total_sessions: int | None = Field(default=None, ge=1)
    declared_total_hours: float | None = Field(default=None, gt=0, le=50000000, allow_inf_nan=False)
    summary_blocks: SummaryBlocks | None = None
    items: list[PlanItem] = Field(max_length=500)
    stages: list[PlanStage] | None = Field(default=None, max_length=100)
    extraction_warnings: list[str] = Field(default_factory=list)
    actionable_warnings: list[PlanWarning] = Field(default_factory=list, max_length=4)
    parse_audit_logs: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_payload(cls, value):
        if not isinstance(value, dict):
            return value
        data = dict(value)
        blocks = data.get("summary_blocks")
        if isinstance(blocks, dict):
            data["summary_blocks"] = {
                "baseline_assessment": blocks.get("baseline_assessment"),
                "stage_goals": blocks.get("stage_goals")
                or "\n".join(
                    item for item in (blocks.get("overall_strategy"), blocks.get("short_term_goals"), blocks.get("disclaimer_note")) if item
                )
                or None,
                "home_school_advice": blocks.get("home_school_advice"),
            }
        items = list(data.get("items") or [])
        stages = data.get("stages")
        if stages:
            flattened = []
            for index, stage in enumerate(stages, 1):
                if not isinstance(stage, dict):
                    continue
                name = stage.get("name") or stage.get("stage_name") or "课程阶段"
                stage["stage_id"] = stage.get("stage_id") or stage.get("stageId") or stage.get("id") or f"stage-{index}"
                stage["stage_order"] = stage.get("stage_order") or stage.get("stageOrder") or index
                stage["name"] = name
                stage_items = stage.get("items") or []
                for item in stage_items:
                    if isinstance(item, dict):
                        item = dict(item)
                        item["phase_name"] = name
                    flattened.append(item)
            if not items:
                items = flattened
            data["items"] = items
        return data


class TeachingPlanExtractOutput(TeachingPlanContent):
    items: list[PlanItem] = Field(min_length=1, max_length=500)


class ConfirmPlan(Model):
    plan: TeachingPlanContent
    plan_id: str | None = None
    creation_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    base_version: int = Field(default=0, ge=0)
    change_token: str | None = None
    reason: str = Field(default="", max_length=1000)
    completed_removals_acknowledged: bool = False
    warnings_acknowledged: bool = False
    source_digest: str | None = None
    # Explicitly preserve item identity on edits, even if the topic was renamed.
    previous_item_ids: list[str | None] | None = None


class SyncItem(Model):
    plan_item_id: Label
    relation_type: Relation
    actual_hours: Hours | None = None
    status: Status | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_status(cls, value):
        if isinstance(value, dict):
            data = dict(value)
            if data.get("status") in {"in_progress", "adjusted"}:
                data["status"] = "pending"
            return data
        return value


class SyncRequest(Model):
    base_version: int = Field(ge=0)
    plan_id: str | None = None
    change_token: str | None = None
    links: list[SyncItem] = Field(default_factory=list, max_length=500)
    insert_item: PlanItem | None = None
    insert_actual_hours: Hours | None = None
    reason: str = Field(default="课堂总结确认同步", min_length=1, max_length=1000)
    record_adjustment: bool = False


class PlanDraft(Model):
    plan: TeachingPlanExtractOutput
    source_digest: str | None
    mode: Literal["fast_text", "vision"]


class Candidate(Model):
    plan_id: str
    plan_title: str
    plan_item_id: str
    seq: int
    topic: str
    current_status: Status
    planned_hours: Hours
    actual_total: float
    warning: str | None


class MatchedCandidate(Candidate):
    relation_type: Relation
    suggested_status: Status | None


class PlanSuggestion(Model):
    subject: str
    lesson_summary_id: str
    base_version: int
    plan_id: str | None = None
    change_token: str | None = None
    candidates: list[MatchedCandidate]
    manual: list[Candidate]
    message: str
    raw_note: str | None = None


class SyncResult(Model):
    version: int
    warnings: list[str]


class PublishedVersion(Model):
    id: str
    plan_id: str
    version: int
    change_token: str


class PlanStatusChange(Model):
    plan_item_id: Label
    status: Status


class PlanStatusUpdate(Model):
    change_token: str | None = None
    changes: list[PlanStatusChange] = Field(min_length=1, max_length=500)


class PlanVersion(PublishedVersion):
    plan: TeachingPlanContent
    filename: str | None
    is_active: bool
    item_ids: list[str]
    plan_status: PlanLifecycle
    terminated_reason: str | None
    terminated_at: str | None
    created_at: str


class PlanLifecycleUpdate(Model):
    plan_status: Literal["active", "completed"]
    change_token: str


class TerminatePlan(Model):
    change_token: str
    remove_skipped: bool = False
    reason: str = Field(default="", max_length=1000)


class PlanDeletionImpact(Model):
    completed_items: int
    lesson_summaries: int
    exam_alignments: int
    revisions: int
    change_token: str


class Adjustment(Model):
    id: str
    plan_id: str
    plan_group_id: str
    from_version: int
    to_version: int
    operator: str
    adjusted_at: str
    reason: str
    diff_summary: str


class SummaryLink(Model):
    id: str
    plan_id: str
    plan_item_id: str
    lesson_summary_id: str
    lesson_date: str
    relation_type: Relation
    actual_hours: Hours | None
    confirmed_by: str
    created_at: str


class PlanHistory(Model):
    versions: list[PlanVersion]
    adjustments: list[Adjustment]
    links: list[SummaryLink]
