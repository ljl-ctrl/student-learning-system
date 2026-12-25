"""Shared repository primitives and the legacy domain namespace."""

import hashlib
import json
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import case, delete, exists, func, literal, select, union_all
from sqlalchemy.exc import SQLAlchemyError

from student_learning_system.agents.paper_analysis.schemas import COMPARISON_NOTICE
from student_learning_system.models import entities as db
from student_learning_system.models.student_stage import ACTIVE, transition, with_stage
from student_learning_system.repositories.mysql_store import connect, create_schema
from student_learning_system.repositories.mysql_store import database_name as database_name
from student_learning_system.repositories.orm_helpers import (
    add,
    as_dict,
    insert_once,
    lock_or_create,
    select_one,
)
from student_learning_system.services.assessment_service import DIMENSIONS
from student_learning_system.services.feedback_parser import SUBJECT

from ._repo_registry import register as _register

SEEDS = (
    ("S001", "小禾（演示）", ["数学", "英语"]),
    ("S002", "小川（演示）", ["数学"]),
    ("S003", "小林（演示）", ["数学"]),
    ("S004", "小安（演示）", ["数学"]),
    ("S005", "小宁（演示）", ["数学", "物理"]),
)
DEMO_DAY = os.environ.get("LEARNING_DEMO_TODAY", "2026-11-16")

class IdempotencyKeyReusedError(Exception):
    pass

def demo_now():
    local = datetime.now(timezone(timedelta(hours=8)))
    return datetime.combine(date.fromisoformat(DEMO_DAY), local.timetz()).isoformat()

def encode(data):
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )

def digest(data):
    return hashlib.sha256(encode(data).encode("utf-8")).hexdigest()

def normalize_phone(phone):
    digits = re.sub(r"[\s()（）-]", "", phone or "")
    if digits.startswith("+86"):
        return digits[3:]
    return digits[2:] if digits.startswith("86") and len(digits) == 13 else digits

def _merge(base, patch):
    return {
        **base,
        **{
            key: _merge(base.get(key, {}), value)
            if isinstance(value, dict) and isinstance(base.get(key, {}), dict)
            else value
            for key, value in patch.items()
        },
    }

def merge_dimensions(draft, provided):
    return {
        key: _merge((draft or {}).get(key, {}), provided[key])
        if key in provided
        else (draft or {}).get(key, {})
        for key in DIMENSIONS
    }

def archived_lessons(events, *, through, since=""):
    """Project historical classroom events into the same shape as current feedback."""
    for item in events:
        if (
            item["kind"] != "feedback"
            or item["occurred_at"] < since
            or item["occurred_at"][:10] > through
        ):
            continue
        yield dict(
            id=item["source_id"],
            lesson_id=item.get("lesson_id") or item["source_id"],
            attendance=item.get("attendance", "present"),
            subject=item.get("subject", SUBJECT),
            topic=item.get("topic") or item.get("summary") or item["text"],
            created_at=item["occurred_at"],
            revision=item["revision"],
            raw=item["text"],
            internal_evidence=item.get("internal_evidence") or {},
            next_action=item["next_action"],
        )

def initialize(database):
    from student_learning_system.repositories import demo_seed

    create_schema(database)
    with connect(database, write=True) as session:
        state = lock_or_create(session, db.SeedState, "initial", completed=0)
        if not state.completed:
            if session.scalar(select(db.Student.id).limit(1)) is None:
                demo_seed._seed(session)
                demo_seed._seed_exam_reviews(session)
                demo_seed._seed_meetings_renewals(session)
                demo_seed._seed_operations(session)
            state.completed = 1

def replay(session, key, request_digest):
    if session.info.get("write"):
        row = lock_or_create(session, db.IdempotencyKey, key, digest=request_digest, response=None)
    else:
        row = session.get(db.IdempotencyKey, key)
    if row is None:
        return None
    if row.digest != request_digest:
        raise IdempotencyKeyReusedError
    return json.loads(row.response) if row.response is not None else None

def remember(session, key, request_digest, response):
    row = lock_or_create(session, db.IdempotencyKey, key, digest=request_digest, response=None)
    if row.digest != request_digest:
        raise IdempotencyKeyReusedError
    row.response = encode(response)

now = demo_now

CONSULTATION_EXTRAS = ("advice_text", "advice_scenario", "advice_mode", "advice_generated_at")

__repo_exports__ = ['IdempotencyKeyReusedError', 'demo_now', 'encode', 'digest', 'normalize_phone', '_merge', 'merge_dimensions', 'archived_lessons', 'initialize', 'replay', 'remember', 'SEEDS', 'DEMO_DAY', 'now', 'CONSULTATION_EXTRAS']
_register(globals(), __repo_exports__)

__all__ = ['hashlib', 'json', 'logging', 'os', 're', 'date', 'datetime', 'timedelta', 'timezone', 'uuid4', 'case', 'delete', 'exists', 'func', 'literal', 'select', 'union_all', 'SQLAlchemyError', 'COMPARISON_NOTICE', 'db', 'ACTIVE', 'transition', 'with_stage', 'connect', 'create_schema', 'database_name', 'add', 'as_dict', 'insert_once', 'lock_or_create', 'select_one', 'DIMENSIONS', 'SUBJECT', 'IdempotencyKeyReusedError', 'demo_now', 'encode', 'digest', 'normalize_phone', '_merge', 'merge_dimensions', 'archived_lessons', 'initialize', 'replay', 'remember', 'SEEDS', 'DEMO_DAY', 'now', 'CONSULTATION_EXTRAS']
