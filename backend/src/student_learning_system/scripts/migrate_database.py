"""Explicit upgrade command; does not seed or reset existing business data."""

from student_learning_system.repositories.mysql_store import dispose_engines, get_engine
from student_learning_system.repositories.schema import migrate_schema


def main():
    try:
        changed = migrate_schema(get_engine())
        print("数据库 ORM 迁移完成" if changed else "数据库已是当前版本，无需迁移")
    finally:
        dispose_engines()


if __name__ == "__main__":
    main()
