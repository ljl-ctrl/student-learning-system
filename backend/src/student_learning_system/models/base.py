"""Shared SQLAlchemy declarative base and model helpers."""

import re

from sqlalchemy import Text
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    __abstract__ = True
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_bin",
    }


LONG_TEXT = Text().with_variant(LONGTEXT(), "mysql")


def normalized_phone(phone):
    digits = re.sub(r"[\s()??-]", "", phone or "")
    if digits.startswith("+86"):
        return digits[3:]
    return digits[2:] if digits.startswith("86") and len(digits) == 13 else digits
