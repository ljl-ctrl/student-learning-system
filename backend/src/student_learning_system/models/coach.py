"""SQLAlchemy ORM mappings for the domain."""

from sqlalchemy import (
    CheckConstraint,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from student_learning_system.models.base import LONG_TEXT, Base
from student_learning_system.schemas.coach import (  # noqa: F401
    ChatAction,
    CoachCaseCreate,
    CoachCaseData,
    CoachCaseView,
    CoachChatStreamRequest,
    CoachMode,
    CoachRecordStreamRequest,
    CoachReviewStreamRequest,
    CoachSaveFollowupRequest,
    CoachSessionCreate,
    CoachSessionPatch,
    CoachSessionView,
    CoachStyle,
    LearnTrack,
    RecordKind,
    SaveTargetType,
    TargetMode,
    ViewState,
)


class AICoachSession(Base):
    __tablename__ = "ai_coach_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    campus: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="新对话")
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="consult")
    style: Mapped[str] = mapped_column(String(16), nullable=False, default="guide")
    target_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="virtual")
    student_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    student_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    case_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False, default="{}")
    view_state: Mapped[str] = mapped_column(String(16), nullable=False, default="train")
    pinned: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    use_kb: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    messages_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False, default="[]")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    __table_args__ = (
        CheckConstraint("mode IN ('consult','record','train')"),
        CheckConstraint("style IN ('guide','explain','brief')"),
        CheckConstraint("target_mode IN ('real','virtual')"),
        CheckConstraint("view_state IN ('train','coach')"),
        Base.__table_args__,
    )

class AICoachCase(Base):
    __tablename__ = "ai_coach_cases"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    campus: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    case_json: Mapped[str] = mapped_column(LONG_TEXT, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)