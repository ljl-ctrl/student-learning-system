"""AI coach session and case persistence."""

import json
from uuid import uuid4

from sqlalchemy import delete, select

from student_learning_system.models import entities as db
from student_learning_system.repositories.base_repo import as_dict

from ._repo_registry import register as _register


def _json(value, default):
    if value is None:
        return default
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return default
        return parsed if isinstance(parsed, type(default)) else default
    return value

def session_view(row):
    if row is None:
        return None
    data = as_dict(row)
    data["case"] = _json(data.pop("case_json", "{}"), {})
    data["messages"] = _json(data.pop("messages_json", "[]"), [])
    data["pinned"] = bool(data["pinned"])
    data["use_kb"] = bool(data["use_kb"])
    return data

def case_view(row):
    if row is None:
        return None
    data = as_dict(row)
    data["case"] = _json(data.pop("case_json", "{}"), {})
    return data

def list_sessions(session, owner_id, campus=""):
    statement = select(db.AICoachSession).where(db.AICoachSession.owner_id == owner_id)
    if campus:
        statement = statement.where(db.AICoachSession.campus == campus)
    statement = statement.order_by(db.AICoachSession.pinned.desc(), db.AICoachSession.updated_at.desc())
    return [session_view(row) for row in session.scalars(statement)]

def get_session(session, session_id, owner_id):
    row = session.scalar(select(db.AICoachSession).where(
        db.AICoachSession.id == session_id, db.AICoachSession.owner_id == owner_id
    ))
    return session_view(row)

def create_session(session, *, owner_id, campus, values):
    stamp = values.get("created_at")
    row = db.AICoachSession(
        id=values.get("id") or "cs_" + uuid4().hex,
        owner_id=owner_id,
        campus=campus,
        title=values.get("title") or "新对话",
        mode=values.get("mode", "consult"),
        style=values.get("style", "guide"),
        target_mode=values.get("target_mode", "virtual"),
        student_id=values.get("student_id"),
        student_name=values.get("student_name", ""),
        case_json=json.dumps(values.get("case", {}), ensure_ascii=False),
        view_state=values.get("view_state", "train"),
        pinned=int(bool(values.get("pinned", False))),
        use_kb=int(values.get("use_kb", True)),
        messages_json=json.dumps(values.get("messages", []), ensure_ascii=False),
        created_at=stamp,
        updated_at=stamp,
    )
    session.add(row)
    session.flush()
    return session_view(row)

def update_session(session, row_id, owner_id, changes):
    row = session.scalar(select(db.AICoachSession).where(
        db.AICoachSession.id == row_id, db.AICoachSession.owner_id == owner_id
    ).with_for_update())
    if row is None:
        return None
    for key, value in changes.items():
        if key == "case":
            setattr(row, "case_json", json.dumps(value or {}, ensure_ascii=False))
        elif key == "messages":
            setattr(row, "messages_json", json.dumps(value or [], ensure_ascii=False))
        elif key in {"pinned", "use_kb"}:
            setattr(row, key, int(bool(value)))
        elif hasattr(row, key):
            setattr(row, key, value)
    session.flush()
    return session_view(row)

def delete_session(session, row_id, owner_id):
    result = session.execute(delete(db.AICoachSession).where(
        db.AICoachSession.id == row_id, db.AICoachSession.owner_id == owner_id
    ))
    return result.rowcount > 0

def list_cases(session, owner_id, campus=""):
    statement = select(db.AICoachCase).where(db.AICoachCase.owner_id == owner_id)
    if campus:
        statement = statement.where(db.AICoachCase.campus == campus)
    statement = statement.order_by(db.AICoachCase.updated_at.desc())
    return [case_view(row) for row in session.scalars(statement)]

def create_case(session, *, owner_id, campus, name, case, stamp):
    row = db.AICoachCase(
        id="cc_" + uuid4().hex, owner_id=owner_id, campus=campus, name=name,
        case_json=json.dumps(case or {}, ensure_ascii=False), created_at=stamp, updated_at=stamp,
    )
    session.add(row)
    session.flush()
    return case_view(row)

def delete_case(session, row_id, owner_id):
    result = session.execute(delete(db.AICoachCase).where(
        db.AICoachCase.id == row_id, db.AICoachCase.owner_id == owner_id
    ))
    return result.rowcount > 0

__repo_exports__ = ['_json', 'session_view', 'case_view', 'list_sessions', 'get_session', 'create_session', 'update_session', 'delete_session', 'list_cases', 'create_case', 'delete_case']
_register(globals(), __repo_exports__)
