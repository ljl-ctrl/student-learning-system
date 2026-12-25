"""Current student stages and the historical label kept for compatible reads."""

from datetime import date, datetime, timedelta
from typing import Literal, get_args

StageTarget = Literal[
    "consulting", "assessed", "trial", "enrolled", "studying", "completed", "lost"
]
Stage = StageTarget | Literal["planned"]
STAGES = get_args(StageTarget)
ACTIVE = ("enrolled", "studying")
OPEN = ("consulting", "assessed", "trial")


def resolve_stage(profile, registration, has_package):
    """Read legacy data without writing inferred stages back into the source."""
    if profile["status"] == "planned":
        return "studying", None
    if profile["status"] in STAGES:
        return profile["status"], None
    raw = profile.get("stage") or (
        profile["status"] if profile["status"] in ("analyzed", "renewing") else None
    )
    if raw in STAGES:
        return raw, None
    if raw == "planned":
        return "studying", None
    if raw == "analyzed":
        return "assessed", None
    if raw and raw != "renewing":
        return None, f"历史阶段 {raw} 未识别"
    if has_package and profile["status"] == "active" and registration == "paused":
        return "enrolled", None
    if registration == "paused":
        return None, "历史记录为暂停跟进，请核对报名和课包"
    if registration in ("consulting", "trialed"):
        if raw or has_package or profile["status"] == "active":
            return None, "谈单状态与报名或课包信息冲突"
        return ("trial" if registration == "trialed" else "consulting"), None
    if registration == "enrolled" or has_package:
        return "enrolled", None
    if raw == "renewing":
        return None, "历史续费期缺少报名或课包凭据"
    if profile["status"] == "pending_assessment" and not profile["has_baseline"]:
        return "consulting", None
    return None, "仅有学籍或测评记录，无法确认是否成交"


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def with_stage(profile, registration, has_package, today):
    stage, reason = resolve_stage(profile, registration, has_package)
    since = profile.get("stage_at") or profile.get("stageAt")
    if not since and stage == "consulting" and not profile.get("stage"):
        since = profile.get("created_at")
    entered = _day(since)
    due = _day(profile.get("next_followup_date", profile.get("next")))
    return dict(
        profile,
        stage=stage,
        status=stage,
        stage_review=reason,
        stage_at=since if entered else None,
        stage_days=max(0, (today - entered).days) if entered else None,
        next_followup_date=due.isoformat() if due else None,
        overdue_days=max(0, (today - due).days) if due and stage in OPEN else 0,
    )


def transition(profile, target, timestamp):
    due = profile.get("next_followup_date")
    manual = due and due != profile.get("auto_followup_date")
    today = datetime.fromisoformat(timestamp).date()
    if target in ("enrolled", "studying", "completed", "lost"):
        due = None
    elif not manual or (_day(due) is not None and _day(due) < today):
        due = (today + timedelta(days=1)).isoformat()
        manual = False
    return dict(
        stage_at=timestamp,
        next_followup_date=due,
        auto_followup_date=None if manual else due,
    )
