"""ORM helpers shared by repositories; never commit inside a repository."""

from sqlalchemy import inspect, select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.exc import IntegrityError


def as_dict(entity):
    if entity is None:
        return None
    return {
        attribute.key: getattr(entity, attribute.key)
        for attribute in inspect(type(entity)).column_attrs
        if attribute.key not in {"active_status", "student_number", "phone_digest"}
    }

def select_one(session, model, *criteria, lock=False):
    statement = select(model).where(*criteria)
    if lock:
        if not session.info.get("write"):
            raise RuntimeError("Row locks require a write transaction")
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return session.scalar(statement)

def is_duplicate(exc):
    return isinstance(exc, IntegrityError) and exc.orig.args[0] == 1062

def insert_once(session, entity):
    """Let the unique constraint arbitrate without aborting the outer transaction."""
    try:
        with session.begin_nested():
            session.add(entity)
            session.flush()
        return True
    except IntegrityError as exc:
        if not is_duplicate(exc):
            raise
        return False

def lock_or_create(session, model, key, **values):
    """Lock a coordination row, safely handling concurrent first-time creation.

    MySQL's ORM-enabled upsert takes an exclusive lock even on a duplicate. A
    failed plain INSERT instead takes shared locks; upgrading those to FOR UPDATE
    can deadlock when several callers claim the same new key simultaneously.
    """
    column = inspect(model).primary_key[0]
    row = select_one(session, model, column == key)
    if row is None:
        statement = insert(model).values(**{column.key: key}, **values)
        session.execute(statement.on_duplicate_key_update(**{column.key: key}))
    return select_one(session, model, column == key, lock=True)

def add(session, model, **values):
    entity = model(**values)
    session.add(entity)
    # Preserve parent-before-child FK ordering without implicit commits.
    session.flush()
    return entity

def add_many(session, model, fields, rows):
    session.add_all(model(**dict(zip(fields, row, strict=True))) for row in rows)
    session.flush()

__all__ = ['as_dict', 'select_one', 'is_duplicate', 'insert_once', 'lock_or_create', 'add', 'add_many']
