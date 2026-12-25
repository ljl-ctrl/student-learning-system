"""SQLAlchemy ORM mappings for the domain."""

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Computed,
    Double,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import LONGBLOB
from sqlalchemy.orm import Mapped, mapped_column

from student_learning_system.models.base import LONG_TEXT, Base


class LearningPlan(Base):
    __tablename__ = "learning_plans"
    id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    subject: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    stages_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    created_from: Mapped[str] = mapped_column(String(40), nullable=False)
    adjustment_reason: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    created_by: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    confirmed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    confirmed_by: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    active_status: Mapped[str | None] = mapped_column(
        String(40), Computed("CASE WHEN status IN ('draft', 'confirmed') THEN status END")
    )
    __table_args__ = (
        CheckConstraint("version >= 1"),
        CheckConstraint("status IN ('draft', 'confirmed', 'superseded')"),
        CheckConstraint("created_from IN ('manual', 'assessment', 'ai_draft')"),
        UniqueConstraint("student_id", "version"),
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        UniqueConstraint("student_id", "active_status", name="one_current_plan"),
        Base.__table_args__,
    )

class TeachingPlanSource(Base):
    __tablename__ = "teaching_plan_sources"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    content: Mapped[bytes] = mapped_column(LargeBinary().with_variant(LONGBLOB(), "mysql"))

class TeachingPlanGroup(Base):
    __tablename__ = "teaching_plan_groups"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64))
    plan_status: Mapped[str] = mapped_column(String(16), default="active")
    terminated_reason: Mapped[str | None] = mapped_column(LONG_TEXT)
    terminated_at: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40))
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Index("teaching_plan_group_student", "student_id", "created_at"),
        CheckConstraint("plan_status IN ('active','completed','terminated')"),
        Base.__table_args__,
    )

class TeachingPlan(Base):
    __tablename__ = "teaching_plans"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64))
    plan_group_id: Mapped[str] = mapped_column(String(32))
    subject: Mapped[str] = mapped_column(String(128))
    version: Mapped[int]
    is_active: Mapped[bool]
    current_group: Mapped[str | None] = mapped_column(
        String(32), Computed("CASE WHEN is_active THEN plan_group_id END")
    )
    source_id: Mapped[str | None] = mapped_column(String(32))
    change_token: Mapped[str | None] = mapped_column(String(32))
    # Historical revisions are immutable. Progress is written into the current revision.
    snapshot: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        ForeignKeyConstraint(["plan_group_id"], ["teaching_plan_groups.id"], name="teaching_plan_group_fk"),
        ForeignKeyConstraint(["source_id"], ["teaching_plan_sources.id"]),
        Index("teaching_plan_student_subject", "student_id", "subject"),
        UniqueConstraint("plan_group_id", "version", name="teaching_plan_group_version"),
        UniqueConstraint("current_group", name="teaching_plan_current_group"),
        Base.__table_args__,
    )

class TeachingPlanItem(Base):
    """Stable identity across revisions. Editable fields live in each snapshot."""

    __tablename__ = "teaching_plan_items"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    first_plan_id: Mapped[str] = mapped_column(String(32))
    __table_args__ = (
        ForeignKeyConstraint(["first_plan_id"], ["teaching_plans.id"]),
        Base.__table_args__,
    )

class TeachingPlanAdjustment(Base):
    __tablename__ = "teaching_plan_adjustments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(32))
    from_version: Mapped[int]
    to_version: Mapped[int]
    adjusted_at: Mapped[str] = mapped_column(String(40))
    operator: Mapped[str] = mapped_column(String(128))
    reason: Mapped[str] = mapped_column(LONG_TEXT)
    diff_summary: Mapped[str] = mapped_column(LONG_TEXT)
    __table_args__ = (
        ForeignKeyConstraint(["plan_id"], ["teaching_plans.id"]),
        Base.__table_args__,
    )

class TeachingPlanSummaryLink(Base):
    __tablename__ = "teaching_plan_summary_links"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    plan_id: Mapped[str] = mapped_column(String(32))
    plan_item_id: Mapped[str] = mapped_column(String(32))
    lesson_summary_id: Mapped[str] = mapped_column(String(128), index=True)
    relation_type: Mapped[str] = mapped_column(String(32))
    actual_hours: Mapped[float | None] = mapped_column(Double)
    confirmed_by: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[str] = mapped_column(String(40))
    __table_args__ = (
        ForeignKeyConstraint(["plan_id"], ["teaching_plans.id"]),
        ForeignKeyConstraint(["plan_item_id"], ["teaching_plan_items.id"]),
        ForeignKeyConstraint(["lesson_summary_id"], ["student_events.source_id"]),
        UniqueConstraint("plan_item_id", "lesson_summary_id"),
        CheckConstraint("actual_hours IS NULL OR actual_hours > 0"),
        CheckConstraint(
            "relation_type IN ('new_lesson','review_consolidate','drill_practice','manual_link')"
        ),
        Base.__table_args__,
    )
