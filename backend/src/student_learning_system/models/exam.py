"""SQLAlchemy ORM mappings for the domain."""

from sqlalchemy import (
    CheckConstraint,
    Double,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
)
from sqlalchemy.dialects.mysql import LONGBLOB
from sqlalchemy.orm import Mapped, mapped_column

from student_learning_system.models.base import LONG_TEXT, Base


class KnowledgePoint(Base):
    __tablename__ = "knowledge_catalog"
    code: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(128), nullable=False)
    grade: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    module: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    label: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    description: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)

class KnowledgeHistory(Base):
    __tablename__ = "student_kp_history"
    id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    kp_code: Mapped[str] = mapped_column(String(128), nullable=False)
    occurred_at: Mapped[str] = mapped_column(String(40), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    source_id: Mapped[str] = mapped_column(String(128), nullable=False)
    taught: Mapped[int | None] = mapped_column(Integer, nullable=True)
    self_report: Mapped[str] = mapped_column(String(40), nullable=False)
    teacher_judgment: Mapped[str] = mapped_column(String(40), nullable=False)
    check_correct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    check_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    note: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    __table_args__ = (
        CheckConstraint("source_kind IN ('feedback', 'assessment', 'exam', 'practice')"),
        CheckConstraint("taught IN (0, 1)"),
        CheckConstraint(
            "self_report IN ('understood', 'not_understood', 'unexpressed', 'no_record')"
        ),
        CheckConstraint(
            "teacher_judgment IN ('mastered', 'partial', 'weak', 'unrated', 'no_record')"
        ),
        CheckConstraint(
            "(check_correct IS NULL AND check_total IS NULL) OR\n           (check_correct IS NOT NULL AND check_total IS NOT NULL AND\n            check_total > 0 AND check_correct BETWEEN 0 AND check_total)"
        ),
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        ForeignKeyConstraint(["kp_code"], ["knowledge_catalog.code"]),
        Index("mastery_history_student", "student_id", "kp_code", "occurred_at"),
        Base.__table_args__,
    )

class Exam(Base):
    __tablename__ = "exam_calendar"
    id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    title: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    exam_type: Mapped[str] = mapped_column(String(40), nullable=False)
    exam_date: Mapped[str] = mapped_column(String(40), nullable=False)
    academic_year: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    region: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    school: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    grade: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    subjects_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "exam_type IN ('midterm_1', 'final_1', 'midterm_2', 'final_2', 'monthly', 'mock', 'zhongkao', 'gaokao', 'unit')",
            name="phase_b_exam_type",
        ),
        CheckConstraint("status IN ('upcoming', 'ongoing', 'completed')"),
        Base.__table_args__,
    )

class ExamPaper(Base):
    __tablename__ = "exam_papers"
    exam_id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    score: Mapped[float | None] = mapped_column(Double, nullable=True)
    full_score: Mapped[float] = mapped_column(Double, nullable=False)
    ocr_mode: Mapped[str] = mapped_column(String(40), nullable=False)
    source_name: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    questions_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    parent_report_approved: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    approved_by: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    approved_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        CheckConstraint("full_score > 0"),
        CheckConstraint("ocr_mode IN ('mock_fallback', 'llm', 'manual')"),
        CheckConstraint("parent_report_approved IN (0, 1)"),
        CheckConstraint("score IS NULL OR score BETWEEN 0 AND full_score"),
        ForeignKeyConstraint(["exam_id"], ["exam_calendar.id"]),
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Base.__table_args__,
    )

class Remediation(Base):
    __tablename__ = "error_remediations"
    id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    exam_id: Mapped[str] = mapped_column(String(128), nullable=False)
    subject: Mapped[str] = mapped_column(String(128), nullable=False)
    q_no: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    kp_code: Mapped[str] = mapped_column(String(128), nullable=False)
    kp_label: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    error_reason: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    assigned_teacher: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    schedule_days_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    retest_todos_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    variation_note: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 're_taught', 'retesting_d3', 'retesting_d7',\n                                          'retesting_d14', 'mastered')"
        ),
        ForeignKeyConstraint(
            ["exam_id", "student_id", "subject"],
            ["exam_papers.exam_id", "exam_papers.student_id", "exam_papers.subject"],
        ),
        Index("remediation_paper", "exam_id", "student_id", "subject"),
        Base.__table_args__,
    )

class ReviewEvidence(Base):
    __tablename__ = "exam_review_evidence"
    id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    kp_code: Mapped[str] = mapped_column(String(128), nullable=False)
    occurred_at: Mapped[str] = mapped_column(String(40), nullable=False)
    evidence_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        ForeignKeyConstraint(["kp_code"], ["knowledge_catalog.code"]),
        Index("review_evidence_student", "student_id", "occurred_at"),
        Base.__table_args__,
    )

class ReminderRule(Base):
    __tablename__ = "exam_reminder_rules"
    id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    code: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    label: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    offset_days: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[int] = mapped_column(Integer, nullable=False)
    __table_args__ = (
        CheckConstraint("enabled IN (0, 1)"),
        Base.__table_args__,
    )

class ExamSubmission(Base):
    __tablename__ = "exam_submissions"
    exam_id: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(128), primary_key=True, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    score: Mapped[float | None] = mapped_column(Double, nullable=True)
    full_score: Mapped[float | None] = mapped_column(Double, nullable=True)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    __table_args__ = (
        CheckConstraint(
            "status IN ('missing', 'uploaded', 'analyzed', 'communicated', 'not_taken')",
            name="phase_b_submission_status",
        ),
        ForeignKeyConstraint(["exam_id"], ["exam_calendar.id"]),
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Base.__table_args__,
    )

class PaperAnalysisReport(Base):
    __tablename__ = "paper_analysis_reports"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    exam_id: Mapped[str | None] = mapped_column(String(128))
    subject: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(40), nullable=False)
    source_name: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    score: Mapped[float | None] = mapped_column(Double)
    full_score: Mapped[float | None] = mapped_column(Double)
    paper_text: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    wrong_notes: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    report_markdown: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    historical_comparison: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    archived_data: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    stage: Mapped[str | None] = mapped_column(String(20), default="ongoing")
    status: Mapped[str | None] = mapped_column(String(20), default="draft")
    analysis_json: Mapped[str | None] = mapped_column(LONG_TEXT)
    report_json: Mapped[str | None] = mapped_column(LONG_TEXT)
    pdf_path: Mapped[str | None] = mapped_column(String(512))
    preview_images: Mapped[str | None] = mapped_column(LONG_TEXT)
    got_score: Mapped[float | None] = mapped_column(Double)
    total_score: Mapped[float | None] = mapped_column(Double)
    lost_score: Mapped[float | None] = mapped_column(Double)
    confirmed_at: Mapped[str | None] = mapped_column(String(40))
    confirmed_by: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        ForeignKeyConstraint(["exam_id"], ["exam_calendar.id"]),
        Index("paper_analysis_history", "student_id", "exam_id", "subject", "created_at"),
        Base.__table_args__,
    )

class PaperComparison(Base):
    __tablename__ = "paper_comparisons"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    subject: Mapped[str] = mapped_column(String(128), nullable=False)
    analysis_ids_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    feedback_source_ids_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    result_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    mode: Mapped[str] = mapped_column(String(40), nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    confirmed_by: Mapped[str | None] = mapped_column(String(64))
    confirmed_at: Mapped[str | None] = mapped_column(String(40))
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Index("paper_comparison_history", "student_id", "subject", "created_at"),
        Base.__table_args__,
    )

class ExamAlignmentReport(Base):
    __tablename__ = "exam_alignment_reports"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    paper_analysis_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    exam_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    subject: Mapped[str] = mapped_column(String(128), nullable=False)
    exam_date: Mapped[str] = mapped_column(String(40), nullable=False)
    score_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    result_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    report_html: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    pdf_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    preview_images: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    materials_snapshot: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    advisor_note: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    parent_report_text: Mapped[str | None] = mapped_column(LONG_TEXT, nullable=True)
    verified_ok: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    mode: Mapped[str] = mapped_column(String(40), nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["student_id"], ["students.id"]),
        Index("exam_alignment_history", "student_id", "subject", "created_at"),
        Base.__table_args__,
    )

class ExamAlignmentUpload(Base):
    """A paper uploaded only for one student's exam-alignment workflow."""
    __tablename__ = "exam_alignment_uploads"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary().with_variant(LONGBLOB(), "mysql"), nullable=False)
    extracted_text: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    questions_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (ForeignKeyConstraint(["student_id"], ["students.id"]), Base.__table_args__)
