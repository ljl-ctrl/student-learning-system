"""Process-local SQLAlchemy pools and one transaction per unit of work."""

import os
from contextlib import contextmanager
from threading import RLock

from sqlalchemy import URL, create_engine, event
from sqlalchemy.orm import Session

from student_learning_system import config as config

_engines = {}
_engine_lock = RLock()


def database_name():
    if not os.getenv("MYSQL_USER") or not os.getenv("MYSQL_DATABASE"):
        raise RuntimeError("请在后端 .env 配置 MYSQL_USER 和 MYSQL_DATABASE")
    return os.environ["MYSQL_DATABASE"]


def get_engine(database=None, *, admin=False):
    configured = database_name()
    url = URL.create(
        "mysql+pymysql",
        username=os.environ["MYSQL_USER"],
        password=os.getenv("MYSQL_PASSWORD", ""),
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        database=None if admin else database or configured,
        query={"charset": "utf8mb4"},
    )
    settings = (
        int(os.getenv("MYSQL_POOL_SIZE", "5")),
        int(os.getenv("MYSQL_MAX_OVERFLOW", "10")),
        int(os.getenv("MYSQL_POOL_TIMEOUT", "30")),
        int(os.getenv("MYSQL_POOL_RECYCLE", "1800")),
    )
    key = (url, settings)
    with _engine_lock:
        if key not in _engines:
            _engines[key] = create_engine(
                url,
                pool_size=settings[0],
                max_overflow=settings[1],
                pool_timeout=settings[2],
                pool_recycle=settings[3],
                pool_pre_ping=True,
                pool_use_lifo=True,
                pool_reset_on_return="rollback",
                isolation_level="READ COMMITTED",
                connect_args={"connect_timeout": 5, "read_timeout": 30, "write_timeout": 30},
            )
        return _engines[key]


def dispose_engines(database=None):
    """Call after requests finish, on shutdown and before dropping a test database."""
    with _engine_lock:
        for key, engine in list(_engines.items()):
            if database is None or engine.url.database == database:
                engine.dispose()
                del _engines[key]


class DatabaseSession(Session):
    """Owned by one request/thread; never shared between workers."""


@event.listens_for(DatabaseSession, "before_flush")
def prevent_read_scope_writes(session, flush_context, instances):
    if not session.info.get("write") and (session.new or session.dirty or session.deleted):
        raise RuntimeError("A read scope cannot persist changes; use write=True")


@event.listens_for(DatabaseSession, "do_orm_execute")
def prevent_read_scope_dml(state):
    if not state.session.info.get("write") and (
        state.is_insert or state.is_update or state.is_delete
    ):
        raise RuntimeError("A read scope cannot execute DML; use write=True")


@contextmanager
def connect(database, *, write=False):
    """Commit writes atomically; rollback on failure before returning to the pool.

    Reads close with rollback. Row locks are transaction-scoped and released by
    commit/rollback. No connection-scoped advisory locks are used.
    """
    with DatabaseSession(
        get_engine(database), expire_on_commit=False, info={"write": write}
    ) as session:
        try:
            yield session
            if write:
                session.commit()
            else:
                session.rollback()
        except BaseException:
            session.rollback()
            raise


def create_schema(database):
    from student_learning_system.repositories.schema import initialize_schema

    initialize_schema(get_engine(database))
