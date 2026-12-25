"""SQLAlchemy ORM mappings for the domain."""

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from student_learning_system.models.base import LONG_TEXT, Base


class Meeting(Base):
    __tablename__ = "meetings"
    id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    meeting_date: Mapped[str] = mapped_column(String(40), nullable=False)
    date_from: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    date_to: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    briefing_json: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    transcript: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    extracted_json: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    mode: Mapped[str] = mapped_column(String(40), nullable=False)
    created_by: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Index("meetings_student", "student_id", "meeting_date"),
        Base.__table_args__,
    )

class ParentMeetingReport(Base):
    __tablename__ = "parent_meeting_reports"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    meeting_date: Mapped[str] = mapped_column(String(20), nullable=False)
    subject: Mapped[str] = mapped_column(String(128), nullable=False)
    plan_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    meeting_goal: Mapped[str] = mapped_column(String(40), nullable=False)
    wechat_sync_draft: Mapped[str] = mapped_column(LONG_TEXT, nullable=False, default="")
    request_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    source_summary_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    parent_report_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    teacher_brief_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    parent_sentiment: Mapped[str | None] = mapped_column(String(20), nullable=True)
    parent_feedback: Mapped[str] = mapped_column(LONG_TEXT, nullable=False, default="")
    agreed_actions: Mapped[str] = mapped_column(LONG_TEXT, nullable=False, default="")
    next_follow_up_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    wechat_sync_text: Mapped[str] = mapped_column(LONG_TEXT, nullable=False, default="")
    minutes_updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        CheckConstraint("meeting_goal IN ('routine_care', 'post_exam_recovery', 'renewal_prep')"),
        CheckConstraint("parent_sentiment IS NULL OR parent_sentiment IN ('positive', 'neutral', 'anxious', 'risk')"),
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        UniqueConstraint("student_id", "meeting_date", name="uq_parent_meeting_student_date"),
        Index("parent_meeting_report_order", "student_id", "created_at", "id"),
        Base.__table_args__,
    )

class Promise(Base):
    __tablename__ = "promises"
    id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    meeting_id: Mapped[str] = mapped_column(String(128), nullable=False)
    content: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    owner: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    due_on: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        CheckConstraint("status IN ('open', 'in_progress', 'done')"),
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        ForeignKeyConstraint(["meeting_id"], ["meetings.id"]),
        Index("promises_student", "student_id"),
        Base.__table_args__,
    )

class MonthlyReport(Base):
    __tablename__ = "monthly_reports"
    student_id: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False)
    month: Mapped[str] = mapped_column(String(40), primary_key=True, nullable=False)
    report_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    mode: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Base.__table_args__,
    )
