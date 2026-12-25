import re
from datetime import date
from typing import Literal

from pydantic import AliasChoices, Field, model_validator

from student_learning_system.schemas.feedback import Model, RawNote
from student_learning_system.services.feedback_parser import PARENT_PRIVATE

LessonType = Literal["trial", "regular"]
FeedbackDraftLessonType = Literal["regular"]
HEADINGS = ("本节课内容", "孩子表现", "掌握情况", "下节安排")
PRIVATE = re.compile(
    PARENT_PRIVATE.pattern
    + r"|课包|续费|成交|销售|保过|保证提分|一定能上|很差|不认真|基础太差|<[^>]+>"
)
DATE_PATTERN = re.compile(r"\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?|\d{1,2}月\d{1,2}日")


class Section(Model):
    h: Literal["本节课内容", "孩子表现", "掌握情况", "下节安排"]
    t: str


class ParentCard(Model):
    subject: str
    teacher: str
    topic: str
    sections: list[Section] = Field(min_length=4, max_length=4)
    encourage: str
    plain_text: str = ""

    @model_validator(mode="after")
    def validate_card(self):
        if tuple(section.h for section in self.sections) != HEADINGS:
            raise ValueError("反馈四段标题及顺序必须固定")
        prose = "".join(
            [self.subject, self.teacher, self.topic, self.encourage]
            + [section.t for section in self.sections]
        )
        if PRIVATE.search(prose) or PRIVATE.search(self.plain_text) or DATE_PATTERN.search(prose):
            raise ValueError("家长反馈包含内部术语、承诺、HTML或日期")
        overhead = sum(len(heading) + 1 for heading in HEADINGS) + 10 + 3 + 5
        if len(prose) + overhead > 200:
            raise ValueError("家长反馈超出200字")
        return self


class StructuredTags(Model):
    covered_kps: list[str]
    mastery_level: Literal["mastered", "partial", "weak", "unrated"]
    highlights: list[str]
    stuck_points: list[str]
    homework_and_status: str
    next_lesson_focus: str


class ClassFeedbackAgentOutput(Model):
    parent_card: ParentCard
    structured_tags: StructuredTags


class FeedbackDraftInput(Model):
    subject: str = Field(min_length=1, max_length=128)
    teacher: str = Field(default="", max_length=100)
    topic: str = Field(default="", max_length=128)
    lesson_date: date = Field(default_factory=date.today)
    lesson_type: FeedbackDraftLessonType = "regular"
    raw_note: RawNote = Field(validation_alias=AliasChoices("raw_note", "raw", "raw_summary"))


class FeedbackDraftView(ClassFeedbackAgentOutput):
    lesson_type: FeedbackDraftLessonType
    lesson_date: date
    status: Literal["draft"] = "draft"
    mode: Literal["llm", "mock_fallback"]
