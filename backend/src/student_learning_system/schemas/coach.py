"""Pydantic models for the Jonny AI coach API."""

from typing import Literal

from pydantic import BaseModel, Field

CoachMode = Literal["consult", "record", "train"]
CoachStyle = Literal["guide", "explain", "brief"]
TargetMode = Literal["real", "virtual"]
ViewState = Literal["train", "coach"]
LearnTrack = Literal["consultant", "manager"]
RecordKind = Literal["outbound", "meeting"]
ChatAction = Literal["chat", "summon", "resume"]
SaveTargetType = Literal["followup", "renewal"]


class CoachCaseData(BaseModel):
    cs_stuName: str = ""  # noqa: N815
    cs_grade: str = ""
    cs_role: str = ""
    cs_parName: str = ""  # noqa: N815
    cs_parJob: str = ""  # noqa: N815
    cs_budget: str = ""
    cs_situation: str = ""
    cs_concern: str = ""
    cs_extra: str = ""


class CoachCaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    case: CoachCaseData


class CoachCaseView(BaseModel):
    id: str
    owner_id: str
    campus: str
    name: str
    case: dict
    created_at: str
    updated_at: str


class CoachSessionCreate(BaseModel):
    title: str = Field(default="新对话", max_length=200)
    mode: CoachMode = "consult"
    style: CoachStyle = "guide"
    target_mode: TargetMode = "virtual"
    student_id: str | None = None
    case: dict = Field(default_factory=dict)
    use_kb: bool = True


class CoachSessionPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    mode: CoachMode | None = None
    style: CoachStyle | None = None
    target_mode: TargetMode | None = None
    student_id: str | None = None
    case: dict | None = None
    view_state: ViewState | None = None
    pinned: bool | None = None
    use_kb: bool | None = None


class CoachSessionView(BaseModel):
    id: str
    owner_id: str
    campus: str
    title: str
    mode: CoachMode
    style: CoachStyle
    target_mode: TargetMode
    student_id: str | None = None
    student_name: str = ""
    case: dict = Field(default_factory=dict)
    view_state: ViewState = "train"
    pinned: bool = False
    use_kb: bool = True
    messages: list[dict] = Field(default_factory=list)
    created_at: str
    updated_at: str


class CoachChatStreamRequest(BaseModel):
    content: str = Field(default="", max_length=20000)
    action: ChatAction = "chat"
    use_kb: bool | None = None


class CoachRecordStreamRequest(BaseModel):
    transcript: str = Field(min_length=10)
    kind: RecordKind = "meeting"
    use_kb: bool | None = None


class CoachReviewStreamRequest(BaseModel):
    use_kb: bool | None = None


class CoachSaveFollowupRequest(BaseModel):
    target_type: SaveTargetType = "followup"
    content: str = Field(min_length=1, max_length=4000)
    record_date: str | None = None
    channel: str = "AI 谈单教练"
    stage: str = "续课沟通"
    outcome: str = "跟进中"
    next_followup_date: str | None = None
