"""One isolated disposable MySQL schema per test, including all API requests."""

import os
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

from student_learning_system import main
from student_learning_system.repositories.mysql_store import dispose_engines, get_engine


@contextmanager
def isolated_database(*, initialize=True):
    name = "xq_test_" + uuid4().hex
    with get_engine(admin=True).connect() as admin:
        admin.exec_driver_sql(f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_bin")
        try:
            with (
                patch.object(main, "DATABASE_NAME", name),
                patch.dict(os.environ, MYSQL_DATABASE=name, LLM_API_KEY=""),
            ):
                if initialize:
                    main.domain.initialize(name)
                yield name
        finally:
            dispose_engines(name)
            admin.exec_driver_sql(f"DROP DATABASE `{name}`")
